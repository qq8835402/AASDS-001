import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path

REPO_ROOT = Path(r"C:\Users\qq883\Documents\ChatGPT\自动化开发\AASDS-001")
WORKTREE_BASE = Path(r"C:\Users\qq883\Documents\ChatGPT\自动化开发\AASDS-001-worktrees")
AASDS_DIR = REPO_ROOT / ".aasds"
CONTRACT_FILE = AASDS_DIR / "active_contract.json"
STATE_FILE = AASDS_DIR / "project_state.yaml"
EVIDENCE_BASE = AASDS_DIR / "evidence"


def run_cmd(argv: list[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess:
    """强制使用结构化 argv 数组执行命令，杜绝 Shell 注入 (AASDS 7.1 / CT-001)"""
    return subprocess.run(
        argv,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
    )


def get_head_sha(repo_path: Path, ref: str = "HEAD") -> str:
    res = run_cmd(["git", "rev-parse", f"{ref}^{{commit}}"], cwd=repo_path)
    if res.returncode != 0:
        raise RuntimeError(f"无法获取基线 SHA ({ref}): {res.stderr.strip()}")
    return res.stdout.strip()


def check_path_boundaries(changed_files: list[str], allowed: list[str], forbidden: list[str]) -> list[str]:
    """Patch 路径黑白名单硬拦截 (AASDS 6.3 / CT-002)"""
    violations = []
    for f in changed_files:
        norm = f.replace("\\", "/")
        if ".." in norm or norm.startswith("/") or ":" in norm:
            violations.append(f"非法路径格式: {norm}")
            continue
        if any(fnmatch(norm, pat) for pat in forbidden):
            violations.append(f"命中禁改路径 (forbidden_paths): {norm}")
            continue
        if not any(fnmatch(norm, pat) for pat in allowed):
            violations.append(f"超出允许范围 (allowed_paths): {norm}")
    return violations


def write_state(state_data: dict) -> None:
    """落盘唯一权威进度台账 (JSON 兼容 YAML 1.2，零外部依赖)"""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state_data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    if not CONTRACT_FILE.exists():
        print(f"[BLOCKED] 未找到任务合同: {CONTRACT_FILE}")
        sys.exit(1)

    contract = json.loads(CONTRACT_FILE.read_text(encoding="utf-8-sig"))
    task_id = contract["task_id"]
    base_ref = contract.get("base_ref", "main")
    base_sha = get_head_sha(REPO_ROOT, base_ref)

    canonical_contract = json.dumps(contract, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    contract_hash = "sha256:" + hashlib.sha256(canonical_contract.encode("utf-8")).hexdigest()

    worktree_dir = WORKTREE_BASE / f"TASK-{task_id[:8]}"
    branch_name = f"task/{task_id[:8]}"
    evidence_dir = EVIDENCE_BASE / task_id
    evidence_dir.mkdir(parents=True, exist_ok=True)

    state = {
        "standard_version": "AASDS-001-V1.2.1",
        "repository_root": str(REPO_ROOT),
        "worktree_base_dir": str(WORKTREE_BASE),
        "active_task": {
            "task_id": task_id,
            "contract_hash": contract_hash,
            "status": "RUNNING",
            "base_sha": base_sha,
            "worktree_path": str(worktree_dir),
            "branch": branch_name,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    }
    write_state(state)
    print(f"[1/5] 合同已锁定 ({contract_hash[:22]}...)，基线 SHA: {base_sha[:12]}")

    if not worktree_dir.exists():
        WORKTREE_BASE.mkdir(parents=True, exist_ok=True)
        res = run_cmd(["git", "worktree", "add", "-b", branch_name, str(worktree_dir), base_sha], cwd=REPO_ROOT)
        if res.returncode != 0:
            state["active_task"]["status"] = "BLOCKED"
            state["active_task"]["error"] = res.stderr.strip()
            write_state(state)
            print(f"[BLOCKED] 创建 Worktree 失败: {res.stderr}")
            sys.exit(1)
    print(f"[2/5] 隔离工作区就绪: {worktree_dir}")

    desktop_codex = Path(r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1117.4957.0_x64__2p2nqsd0c76g0\app\resources\codex.exe")
    codex_bin = str(desktop_codex) if desktop_codex.exists() else (shutil.which("codex.cmd") or shutil.which("codex"))
    if not codex_bin:
        state["active_task"]["status"] = "BLOCKED"
        state["active_task"]["error"] = "未检测到本地 codex CLI 命令"
        write_state(state)
        print("[BLOCKED] 未找到本地 codex CLI。")
        sys.exit(1)

    prompt = (
        f"严格执行任务合同 {task_id}。\n"
        f"任务目标：{contract['task_description']}\n"
        f"只允许修改：{contract['allowed_paths']}\n"
        f"严禁修改：{contract['forbidden_paths']}\n"
        f"完成后直接结束，不要修改 git 分支。"
    )
    print(f"[3/5] 正在自动调用 Codex 执行编码 ({Path(codex_bin).name})...")
    codex_res = run_cmd([codex_bin, "exec", "-s", "workspace-write", "--approve-for-me", "--trust", "--skip-git-repo-check", "-C", str(worktree_dir), prompt], cwd=worktree_dir, timeout=600)
    (evidence_dir / "codex_stdout.log").write_text(codex_res.stdout, encoding="utf-8")
    (evidence_dir / "codex_stderr.log").write_text(codex_res.stderr, encoding="utf-8")

    diff_names = run_cmd(["git", "diff", "--name-only", base_sha], cwd=worktree_dir)
    untracked = run_cmd(["git", "ls-files", "--others", "--exclude-standard"], cwd=worktree_dir)
    all_changed = [p for p in (diff_names.stdout + "\n" + untracked.stdout).splitlines() if p.strip()]

    violations = check_path_boundaries(all_changed, contract["allowed_paths"], contract["forbidden_paths"])
    if violations:
        state["active_task"]["status"] = "BLOCKED"
        state["active_task"]["violations"] = violations
        write_state(state)
        print(f"[BLOCKED] 触发安全熔断！检测到越界修改: {violations}")
        sys.exit(1)

    print("[4/5] 正在运行白名单 argv 测试...")
    all_passed = True
    for cmd_obj in contract["test_commands"]:
        t_res = run_cmd(cmd_obj["argv"], cwd=worktree_dir, timeout=cmd_obj["timeout_seconds"])
        log_file = evidence_dir / f"test_{cmd_obj['command_id']}.log"
        log_file.write_text(
            f"EXIT_CODE={t_res.returncode}\n--- STDOUT ---\n{t_res.stdout}\n--- STDERR ---\n{t_res.stderr}",
            encoding="utf-8",
        )
        if t_res.returncode != 0:
            all_passed = False

    run_cmd(["git", "add", "-A"], cwd=worktree_dir)
    diff_res = run_cmd(["git", "diff", "--cached", "--binary", base_sha], cwd=worktree_dir)
    patch_file = evidence_dir / "change.patch"
    patch_file.write_text(diff_res.stdout, encoding="utf-8")
    patch_sha = hashlib.sha256(diff_res.stdout.encode("utf-8")).hexdigest()

    final_status = "AUDIT_READY" if all_passed else "TEST_FAILED"
    state["active_task"].update({
        "status": final_status,
        "changed_files": all_changed,
        "patch_sha256": patch_sha,
        "evidence_dir": str(evidence_dir),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    write_state(state)
    print(f"[5/5] 执行完成！真实状态已写入 {STATE_FILE} -> {final_status}")
    print(f"      证据包路径（可直接交给独立审计会话读取）: {evidence_dir}")


if __name__ == "__main__":
    main()

