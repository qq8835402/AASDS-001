"""Local-only lookbook workbench. Uses only the Python standard library.

The existing preprocessor still needs its own installed dependencies for DOCX.
AI files are stored with an additional .aiupload suffix so the unmodified
recursive watcher cannot mistake them for real photographs.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import copy
import errno
import hashlib
import html
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import workspace_watcher as watcher

UI = ROOT / "scripts" / "web_commander_ui"
MAX_FILE = 20 * 1024 * 1024
MAX_BODY = 100 * 1024 * 1024
MAX_FILES = 100
MAX_PROJECT_BYTES = 70 * 1024 * 1024
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$", re.I)
DOCS = watcher.DOCUMENTS
PHOTOS = watcher.PHOTOS


class UserFacingError(ValueError):
    """An internally generated, static message safe to show to the user."""


def friendly_error(exc: Exception) -> str:
    # Never display arbitrary exception text: it can contain paths, input,
    # tracebacks, secrets, or even a chained subprocess traceback.
    if isinstance(exc, UserFacingError):
        return str(exc)
    if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)):
        return "处理超时，请稍后重试"
    if isinstance(exc, (json.JSONDecodeError, UnicodeError)):
        return "数据格式或编码无效，请检查后重试"
    if isinstance(exc, OSError):
        return "文件访问失败或文件正被占用，请检查权限后重试"
    return "处理失败，请检查输入后重试"


def safe_name(name: object) -> str:
    if not isinstance(name, str) or not name or len(name) > 160:
        raise UserFacingError("名称为空或过长")
    if (name in {".", ".."} or name[-1] in " ." or name[0] == "."
            or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) or RESERVED.match(name)):
        raise UserFacingError("名称不安全，请检查特殊字符及保留名称")
    return name


def reject_link(path: Path) -> None:
    # Junctions and other reparse points matter even when is_symlink() is false.
    if path.exists() or path.is_symlink():
        st = path.lstat()
        if path.is_symlink() or getattr(st, "st_file_attributes", 0) & 0x400:
            raise UserFacingError("不允许符号链接或重解析点，请移除后重试")


def ensure_dir(path: Path) -> None:
    reject_link(path)
    path.mkdir(exist_ok=True)
    reject_link(path)
    if not path.is_dir():
        raise UserFacingError("所需位置不是目录，请检查工作区")


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def python_executable() -> str:
    venv = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if venv.is_file():
        return str(venv)
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
        return str(exe.with_name("python.exe"))
    return str(exe)


def run_child(args: list[str]) -> dict:
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    try:
        process = subprocess.run([python_executable(), *args], cwd=ROOT, env=env,
                                 capture_output=True, encoding="utf-8", errors="replace", timeout=300,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (subprocess.TimeoutExpired, TimeoutError):
        raise UserFacingError("处理超时，请稍后重试") from None
    except OSError:
        raise UserFacingError("无法启动处理程序，请检查运行环境后重试") from None
    if process.returncode:
        # Child output is untrusted. Recognize only known conditions and return
        # fixed guidance; never copy stderr/stdout into a user-facing message.
        output = (process.stderr or "") + "\n" + (process.stdout or "")
        if "未从输入稿件中解析出任何可用事件" in output:
            raise UserFacingError("未从稿件中解析出可用事件，请检查稿件结构和标题")
        if "缺少 python-docx" in output:
            raise UserFacingError("缺少 Word 文档处理依赖，请安装后重试")
        if "UnicodeDecodeError" in output:
            raise UserFacingError("稿件编码无法识别，请保存为 UTF-8 后重试")
        raise UserFacingError("稿件处理或画册生成失败，请检查输入后重试")
    try:
        result = json.loads(process.stdout)
    except (json.JSONDecodeError, TypeError):
        raise UserFacingError("处理结果格式无效，请重试") from None
    if not isinstance(result, dict):
        raise UserFacingError("处理结果格式无效，请重试")
    return result


def safe_render_data(data: dict) -> dict:
    """Escape untrusted strings for the legacy skin's HTML and JS contexts.

    Season is also restricted because it is interpolated into an inline JS
    handler, where HTML entity escaping alone is insufficient.
    The unmodified, readable data remains in publication_data.json.
    """
    result = copy.deepcopy(data)
    for key in ("title", "subtitle", "edition", "brand_code"):
        if key in result["publication_meta"]:
            result["publication_meta"][key] = html.escape(str(result["publication_meta"][key]), quote=True)
    for source in result["sources"]:
        for key in ("name", "quote", "locator"):
            if key in source:
                source[key] = html.escape(str(source[key]), quote=True)
    for event in result["events"]:
        for key in ("title", "title_en", "date_range", "district", "highlight", "category", "admission"):
            if key in event:
                event[key] = html.escape(str(event[key]), quote=True)
        if "season" in event:
            event["season"] = re.sub(r"[^\w\u4e00-\u9fff]", "", str(event["season"])) or "篇章"
    return result


class Workbench:
    def __init__(self, workspace: Path):
        self.workspace = workspace.absolute()
        self.lock = threading.RLock()
        self.state = {"running": False, "phase": "就绪", "error": "", "report": None,
                      "prompts": [], "preview": False, "project": "", "version": ""}
        self.preview_path: Path | None = None

    def directories(self) -> tuple[Path, Path, Path]:
        # The workspace's parent is trusted configuration, not browser input.
        reject_link(self.workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        reject_link(self.workspace)
        paths = tuple(self.workspace / n for n in (watcher.INBOX, watcher.OUTPUT, watcher.LOGS))
        for p in paths:
            ensure_dir(p)
        reject_link(paths[2] / "scan.lock")
        return paths

    def upload(self, project: str, files: list) -> list[str]:
        project = safe_name(project)
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
            raise UserFacingError("请选择 1–100 个文件")
        decoded = []
        names = set()
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise UserFacingError("文件数据无效")
            name = safe_name(item.get("name"))
            kind = item.get("kind")
            ext = Path(name).suffix.lower()
            if kind not in ("source", "photo", "ai") or ext not in (DOCS if kind == "source" else PHOTOS):
                raise UserFacingError("文件类型不受支持，请检查所选文件")
            if name.casefold() in names:
                raise UserFacingError("本次上传存在重名文件，请重命名后重试")
            names.add(name.casefold())
            try:
                content = base64.b64decode(item.get("data", ""), validate=True)
            except (ValueError, TypeError, binascii.Error):
                raise UserFacingError("文件数据无效，请重新选择文件") from None
            total += len(content)
            if not content or len(content) > MAX_FILE or total > MAX_PROJECT_BYTES:
                raise UserFacingError("单个文件须为 1 字节至 20 MiB，单次总量不超过 70 MiB")
            decoded.append((name, kind, content))
        inbox, _, logs = self.directories()
        with watcher.scan_lock(logs / "scan.lock"):
            group = inbox / project
            ensure_dir(group)
            ai = group / "ai_visuals"
            ensure_dir(ai)
            existing_files = self.collect(group)
            if len(existing_files) + len(decoded) > MAX_FILES or sum(p.stat().st_size for p in existing_files) + total > MAX_PROJECT_BYTES:
                raise UserFacingError("项目超过 100 个文件或 70 MiB，请整理后重试")
            existing = {(p.name[:-9] if p.name.lower().endswith(".aiupload") else p.name).casefold()
                        for p in existing_files}
            targets = []
            for name, kind, content in decoded:
                stored = name + ".aiupload" if kind == "ai" else name
                target = (ai if kind == "ai" else group) / stored
                if name.casefold() in existing or target.exists() or target.is_symlink():
                    raise UserFacingError("文件已存在，不会覆盖，请重命名后重试")
                targets.append((target, content))
            created = []
            try:
                for target, content in targets:
                    with target.open("xb") as stream:
                        created.append(target)
                        stream.write(content)
            except Exception:
                for path in created:
                    path.unlink(missing_ok=True)
                raise
        return [p.name for p, _ in targets]

    def collect(self, group: Path) -> list[Path]:
        reject_link(group)
        if not group.is_dir():
            raise UserFacingError("项目不存在，请先上传文件")
        found = []
        for current, dirs, files in os.walk(group, followlinks=False):
            base = Path(current)
            for name in dirs:
                reject_link(base / name)
            for name in files:
                p = base / name
                reject_link(p)
                if p.suffix.lower() in DOCS | PHOTOS or name.lower().endswith(".aiupload"):
                    if p.stat().st_size > MAX_FILE:
                        raise UserFacingError("文件超过 20 MiB，请整理后重试")
                    found.append(p)
        if len(found) > MAX_FILES or sum(p.stat().st_size for p in found) > MAX_PROJECT_BYTES:
            raise UserFacingError("项目超过 100 个文件或 70 MiB，请整理后重试")
        return sorted(found, key=lambda p: p.relative_to(group).as_posix())

    def start(self, project: str, title: str, subtitle: str) -> None:
        project = safe_name(project)
        if not isinstance(title, str) or not isinstance(subtitle, str) or len(title) > 200 or len(subtitle) > 500:
            raise UserFacingError("标题或副标题过长")
        with self.lock:
            if self.state["running"]:
                raise UserFacingError("已有任务正在运行")
            self.state.update(running=True, phase="准备中", error="", report=None, prompts=[],
                              preview=False, project=project, version="")
            self.preview_path = None
        threading.Thread(target=self.worker, args=(project, title.strip() or project, subtitle.strip()), daemon=True).start()

    def phase(self, value: str) -> None:
        with self.lock:
            self.state["phase"] = value

    def worker(self, project: str, title: str, subtitle: str) -> None:
        try:
            inbox, output, logs = self.directories()
            with watcher.scan_lock(logs / "scan.lock"):
                group = inbox / project
                files = self.collect(group)
                # Ordinary image files under ai_visuals would be picked up by the watcher.
                if any(p.suffix.lower() in PHOTOS and "ai_visuals" in [x.casefold() for x in p.relative_to(group).parts[:-1]] for p in files):
                    raise UserFacingError("AI 视觉目录中存在普通图片；监听器会误认实拍，请移出或改用工作台上传")
                names = [p.name.casefold() for p in files if p.suffix.lower() in DOCS | PHOTOS]
                if len(names) != len(set(names)):
                    raise UserFacingError("项目内稿件或照片重名，请先重命名")
                if not any(p.suffix.lower() in DOCS for p in files):
                    raise UserFacingError("项目中没有稿件，请先上传稿件")
                self.phase("正在快照输入")
                with tempfile.TemporaryDirectory(prefix=".web-commander-", dir=ROOT) as temp:
                    stage = Path(temp)
                    sources, photos, ai, out = (stage / n for n in ("sources", "photos", "ai_visuals", "output"))
                    for d in (sources, photos, ai):
                        d.mkdir()
                    checks = []
                    for p in files:
                        target = (ai if p.name.lower().endswith(".aiupload") else sources if p.suffix.lower() in DOCS else photos) / p.name
                        if target.exists():
                            raise UserFacingError("快照文件重名，请重命名后重试")
                        before = p.stat()
                        shutil.copyfile(p, target)
                        after = p.stat()
                        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                            raise UserFacingError("输入复制时发生变化，请重试")
                        checks.append({"path": p.relative_to(group).as_posix(), "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
                    self.phase("正在解析稿件和匹配照片")
                    run_child([str(ROOT / "scripts/inbox_preprocessor.py"), "--input", str(sources), "--photos", str(photos), "--out", str(out), "--title", title, "--skip-render"])
                    data_path = out / "preprocessed/publication_data.json"
                    data = json.loads(data_path.read_text(encoding="utf-8"))
                    data["publication_meta"]["subtitle"] = subtitle
                    write_json(data_path, data)
                    render_data = stage / "render_data.json"
                    write_json(render_data, safe_render_data(data))
                    self.phase("正在生成画册与质检")
                    skin = run_child([str(ROOT / "scripts/editorial_lookbook_skin.py"), "--data", str(render_data), "--out", str(out / "lookbook"), "--media-dir", str(photos)])
                    if skin.get("decision") != "PASS":
                        raise UserFacingError("画册质检未通过，请检查稿件后重试")
                    # Check all inputs, including additions, removals and content changes.
                    current = self.collect(group)
                    now = [{"path": p.relative_to(group).as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in current]
                    if checks != now:
                        raise UserFacingError("处理期间输入发生变化，请重试")
                    self.phase("正在保存版本")
                    version = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
                    destination = output / version
                    pending = output / (".pending-" + uuid.uuid4().hex)
                    try:
                        shutil.copytree(out, pending)
                        snapshot = pending / "input_snapshot"
                        snapshot.mkdir()
                        for directory in (sources, photos, ai):
                            shutil.copytree(directory, snapshot / directory.name)
                        write_json(snapshot / "manifest.json", {"project": project, "files": checks, "ai_visuals_note": "AI 视觉仅存档，未参与绑定或画册渲染；.aiupload 用于避免监听器误标实拍。"})
                        report_path = pending / "preprocess_report.json"
                        report = json.loads(report_path.read_text(encoding="utf-8"))
                        report["publication"] = data["publication_meta"]
                        report["inputs"]["ai_visual_uploads"] = [p.name[:-9] for p in ai.iterdir()]
                        images = {event["event_id"]: event.get("image") for event in data["events"]}
                        for event in report["events"]:
                            event["image"] = images.get(event["event_id"])
                        report["lookbook"] = {**skin, "artifacts": {k: str(destination / "lookbook" / Path(v).name) for k, v in skin["artifacts"].items()}}
                        report["artifacts"] = {k: str(destination / "preprocessed" / Path(v).name) for k, v in report["artifacts"].items()}
                        report["artifacts"]["preprocess_report"] = str(destination / "preprocess_report.json")
                        report["guardrails"].append("AI 视觉上传仅存档，不作为实拍绑定或渲染；需人工复核。")
                        write_json(report_path, report)
                        pending.rename(destination)
                    finally:
                        if pending.exists():
                            shutil.rmtree(pending)
                    prompts = json.loads((destination / "preprocessed/ai_visual_prompts.json").read_text(encoding="utf-8"))["prompts"]
                    with self.lock:
                        self.preview_path = destination / "lookbook/lookbook.html"
                        self.state.update(phase="已完成", report=report, prompts=prompts, preview=True, version=version)
        except Exception as exc:
            with self.lock:
                self.state.update(phase="处理失败", error=friendly_error(exc))
        finally:
            with self.lock:
                self.state["running"] = False


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request: object, client_address: object) -> None:
        # The standard server prints a raw traceback, potentially including paths.
        pass

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address: tuple, workspace: Path):
        super().__init__(address, Handler)
        self.workbench = Workbench(workspace)
        self.token = secrets.token_urlsafe(32)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, fmt: str, *args: object) -> None:
        if sys.stderr:
            super().log_message(fmt, *args)

    def valid_host(self) -> bool:
        try:
            return (ipaddress.ip_address(self.client_address[0]).is_loopback
                    and self.headers.get("Host") == self.server.origin.removeprefix("http://"))
        except ValueError:
            return False

    def send_bytes(self, status: int, content: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status: int, data: object) -> None:
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        try:
            self.handle_get()
        except Exception as exc:
            self.send_error_json(500, exc)

    def send_error_json(self, status: int, exc: Exception) -> None:
        try:
            self.send_json(status, {"error": friendly_error(exc)})
        except Exception:
            # A disconnected client or failed response cannot receive an error.
            pass

    def handle_get(self) -> None:
        if not self.valid_host():
            self.send_json(403, {"error": "Host 不允许"})
            return
        path = urlsplit(self.path).path
        if path == "/api/state":
            with self.server.workbench.lock:
                state = copy.deepcopy(self.server.workbench.state)
            self.send_json(200, {**state, "token": self.server.token})
        elif path == "/preview":
            with self.server.workbench.lock:
                preview = self.server.workbench.preview_path
            if not preview or not preview.is_file():
                self.send_json(404, {"error": "预览尚未生成"})
                return
            self.send_bytes(200, preview.read_bytes(), "text/html; charset=utf-8", {
                "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"})
        elif path in ("/", "/app.js", "/style.css"):
            name, mime = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}[path]
            self.send_bytes(200, (UI / name).read_bytes(), mime + "; charset=utf-8", {"Content-Security-Policy": "default-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})
        else:
            self.send_json(404, {"error": "不存在"})

    def do_POST(self) -> None:
        try:
            self.handle_post()
        except (UserFacingError, json.JSONDecodeError, UnicodeError, OSError) as exc:
            self.send_error_json(400, exc)
        except Exception as exc:
            self.send_error_json(500, exc)

    def handle_post(self) -> None:
        if (not self.valid_host() or self.headers.get("Origin") != self.server.origin
                or not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), self.server.token)):
            self.send_json(403, {"error": "请求来源不允许"})
            return
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            raise UserFacingError("请求格式无效")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise UserFacingError("请求长度无效") from None
        if length <= 0 or length > MAX_BODY:
            raise UserFacingError("请求过大或为空")
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(body, dict):
            raise UserFacingError("请求格式无效")
        if self.path == "/api/upload":
            result = self.server.workbench.upload(body.get("project"), body.get("files"))
            self.send_json(200, {"files": result})
        elif self.path == "/api/start":
            self.server.workbench.start(body.get("project"), body.get("title", ""), body.get("subtitle", ""))
            self.send_json(202, {"started": True})
        else:
            self.send_json(404, {"error": "不存在"})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AASDS 本地画册工作台")
    parser.add_argument("--workspace", type=Path, default=watcher.DEFAULT_WORKSPACE)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("端口须为 1–65535")
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = Server(("127.0.0.1", args.port), args.workspace)
    except OSError as exc:
        if exc.errno not in (errno.EADDRINUSE, 10048):
            raise
        if not args.no_browser:
            webbrowser.open(url)
        if sys.stdout:
            print(f"端口已占用，已尝试打开 {url}；请确认该服务可信。")
        return 0
    if not args.no_browser:
        webbrowser.open(url)
    if sys.stdout:
        print(f"画册工作台：{url}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())