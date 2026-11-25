"""Poll a sync-folder inbox and render independent, versioned lookbooks."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORKSPACE = Path(r"D:\坚果云\AASDS工作台")
INBOX = "01_扔这里_自动出画册"
OUTPUT = "02_成品输出"
LOGS = "99_处理日志"
DOCUMENTS = {".txt", ".md", ".markdown", ".docx"}
PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def files_in(group: Path, recursive: bool) -> list[Path]:
    paths = group.rglob("*") if recursive else group.iterdir()
    return sorted((p for p in paths if not p.is_symlink() and p.is_file()
                   and not p.name.startswith("~$") and p.suffix.lower() in DOCUMENTS | PHOTOS),
                  key=lambda p: p.relative_to(group).as_posix())


def signature(group: Path, recursive: bool) -> tuple:
    return tuple((p.relative_to(group).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                 for p in files_in(group, recursive))


def fingerprint(group: Path, files: list[Path]) -> str:
    records = []
    for path in files:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        records.append([path.relative_to(group).as_posix(), digest.hexdigest()])
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


@contextmanager
def scan_lock(path: Path):
    """Use an OS lock rather than a stale-prone lock directory."""
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    state = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(state, dict):
        raise ValueError("指纹状态文件格式错误，不会覆盖原文件")
    return state


def save_state(path: Path, state: dict) -> None:
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def publish(group: Path, recursive: bool, files: list[Path], digest: str, output: Path, title: str) -> Path:
    # Skin resolves images by basename and source references use basenames too.
    names = [p.name.casefold() for p in files]
    if len(names) != len(set(names)):
        raise ValueError("同一任务中存在同名文件，请重命名后重试")
    with tempfile.TemporaryDirectory(prefix=".watcher-", dir=ROOT) as temp:
        stage = Path(temp)
        sources, photos, rendered = stage / "sources", stage / "photos", stage / "output"
        sources.mkdir()
        photos.mkdir()
        for path in files:
            shutil.copy2(path, (sources if path.suffix.lower() in DOCUMENTS else photos) / path.name)
        if fingerprint(group, files_in(group, recursive)) != digest:
            raise RuntimeError("输入在复制期间发生变化，稍后重试")
        child_env = os.environ.copy()
        child_env["PYTHONUTF8"] = "1"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "inbox_preprocessor.py"),
             "--input", str(sources), "--photos", str(photos), "--out", str(rendered), "--title", title],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=child_env, timeout=300,
        )
        if proc.returncode:
            raise RuntimeError(f"前置处理失败 (exit={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
        report = json.loads(proc.stdout)
        if report.get("lookbook", {}).get("decision") != "PASS":
            raise RuntimeError("画册质检未通过")
        if fingerprint(group, files_in(group, recursive)) != digest:
            raise RuntimeError("渲染期间输入发生变化，稍后重试")
        output.mkdir(parents=True, exist_ok=True)
        destination = output / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
        pending = output / (".pending-" + uuid.uuid4().hex)
        try:
            shutil.copytree(rendered, pending)
            shutil.copytree(sources, pending / "input_snapshot" / "sources")
            shutil.copytree(photos, pending / "input_snapshot" / "photos")
            report_path = pending / "preprocess_report.json"
            report_text = report_path.read_text(encoding="utf-8")
            report_text = report_text.replace(str(rendered.resolve()).replace("\\", "\\\\"),
                                              str(destination.resolve()).replace("\\", "\\\\"))
            report_path.write_text(report_text, encoding="utf-8")
            pending.rename(destination)
        finally:
            if pending.exists():
                shutil.rmtree(pending)
        return destination


def scan(workspace: Path, stable_seconds: float, logger: logging.Logger) -> int:
    inbox, output, logs = (workspace / name for name in (INBOX, OUTPUT, LOGS))
    for path in (inbox, output, logs):
        path.mkdir(parents=True, exist_ok=True)
    state_path = logs / "fingerprints.json"
    with scan_lock(logs / "scan.lock"):
        state = load_state(state_path)
        groups = [(inbox, False)] + [(p, True) for p in sorted(inbox.iterdir()) if p.is_dir() and not p.is_symlink()]
        initial = {}
        failed = False
        for group, recursive in groups:
            try:
                initial[group] = signature(group, recursive)
            except OSError:
                failed = True
                logger.exception("无法读取任务：%s", group.name)
        if any(initial.values()):
            time.sleep(stable_seconds)
        for group, recursive in groups:
            if group not in initial:
                continue
            key = "." if group == inbox else group.name
            try:
                files = files_in(group, recursive)
                if not any(p.suffix.lower() in DOCUMENTS for p in files):
                    continue
                if signature(group, recursive) != initial[group]:
                    logger.warning("任务仍在变化，跳过并等待下一次扫描：%s", key)
                    failed = True
                    continue
                digest = fingerprint(group, files)
                previous = state.get(key, {})
                previous_output = Path(previous.get("output", ""))
                artifacts = ("preprocess_report.json", "lookbook/lookbook.html", "lookbook/editorial_guide.md",
                             "lookbook/schedule_audit.csv", "lookbook/mobile_digest.txt")
                if previous.get("sha256") == digest and all((previous_output / name).is_file() for name in artifacts):
                    logger.info("内容未变，跳过：%s", key)
                    continue
                destination = publish(group, recursive, files, digest, output, "投递箱画册" if key == "." else key)
                state[key] = {"sha256": digest, "output": str(destination.resolve())}
                save_state(state_path, state)
                logger.info("处理成功：%s -> %s", key, destination)
            except Exception:
                failed = True
                logger.exception("处理失败：%s", key)
        return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AASDS 零记忆同步盘工作台")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="稳定检查后扫描一次")
    mode.add_argument("--watch", action="store_true", help="持续轮询")
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE, help="工作台根目录")
    parser.add_argument("--interval", type=float, default=5.0, help="轮询间隔（秒）")
    parser.add_argument("--stable-seconds", type=float, default=3.0, help="两次文件状态检查之间的间隔（秒）")
    args = parser.parse_args(argv)
    if args.interval <= 0 or args.stable_seconds <= 0:
        parser.error("间隔必须大于零")
    logs = args.workspace / LOGS
    logs.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("workspace_watcher")
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(logs / "workspace_watcher.log", encoding="utf-8")):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.info("工作台启动：%s", args.workspace)
    try:
        while True:
            try:
                result = scan(args.workspace, args.stable_seconds, logger)
            except Exception:
                logger.exception("扫描失败（可能有另一个扫描正在运行）")
                result = 1
            if args.once:
                return result
            time.sleep(args.interval)
    except KeyboardInterrupt:
        logger.info("监听已停止")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())