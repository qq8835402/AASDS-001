import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(r"C:\Users\qq883\Documents\ChatGPT\自动化开发\AASDS-001")
STATE_FILE = REPO_ROOT / ".aasds" / "project_state.yaml"
CONTRACT_FILE = REPO_ROOT / ".aasds" / "active_contract.json"


def run_git(args: list[str], cwd: Path = REPO_ROOT, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and res.returncode != 0:
        print(f"[ERROR] git {' '.join(args)} 失败:\n{res.stderr.strip()}")
        sys.exit(res.returncode)
    return res


def main() -> None:
    if not STATE_FILE.exists():
        print("[ERROR] 未找到状态台账 .aasds/project_state.yaml")
        sys.exit(1)

    state = json.loads(STATE_FILE.read_text(encoding="utf-8-sig"))
    active = state.get("active_task")
    if not active or active.get("status") != "AUDIT_READY":
        curr_status = active.get("status") if active else "IDLE"
        print(f"[跳过] 当前没有待验收的 AUDIT_READY 任务（当前状态: {curr_status}）。")
        sys.exit(0)

    task_id = active["task_id"]
    short_id = task_id.split("-")[0]
    branch = active["branch"]
    worktree_path = Path(active["worktree_path"])
    commit_msg = sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip() else f"feat: complete audited task {short_id}"

    # 1. 若隔离工作区仍存在，提交其中的代码并合入 main
    if worktree_path.exists():
        status_res = run_git(["status", "--porcelain"], cwd=worktree_path)
        if status_res.stdout.strip():
            run_git(["add", "-A"], cwd=worktree_path)
            run_git(["commit", "-m", f"{commit_msg} (task {short_id})"], cwd=worktree_path)
        run_git(["merge", "--no-ff", branch, "-m", f"merge: accept audited task {short_id} into main"])
        run_git(["worktree", "remove", str(worktree_path)])
        run_git(["branch", "-d", branch], check=False)

    # 2. 归档已完成任务，并将唯一状态台账复位为 IDLE
    active["status"] = "MERGED"
    active["merged_at"] = datetime.now(timezone.utc).isoformat()
    state["last_completed_task"] = active
    state["active_task"] = {"status": "IDLE", "updated_at": datetime.now(timezone.utc).isoformat()}
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3. 提交状态台账更新，保持主仓库工作区完全干净
    files_to_stage = [str(STATE_FILE.relative_to(REPO_ROOT))]
    if CONTRACT_FILE.exists():
        files_to_stage.append(str(CONTRACT_FILE.relative_to(REPO_ROOT)))
    run_git(["add", *files_to_stage])
    diff_check = run_git(["diff", "--cached", "--quiet"], check=False)
    if diff_check.returncode != 0:
        run_git(["commit", "-m", f"chore(state): archive task {short_id} and reset state to IDLE"])

    print(f"[验收完成] 任务 {task_id} 已合入 main，工作区已清理，台账已复位为 IDLE。")


if __name__ == "__main__":
    main()