from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable


def list_queue_cards(queue_dir: str | Path = 'queue') -> list[Path]:
    root = Path(queue_dir)
    for directory in (root, root / 'done', root / 'failed'):
        directory.mkdir(parents=True, exist_ok=True)
    return sorted((p for p in root.glob('*.md') if p.name.lower() != 'readme.md'), key=lambda p: p.name)


def process_single_card(card_path: Path, run_new_task: Callable[[str], None], read_state: Callable[[], dict[str, Any]], read_evidence: Callable[[str], tuple[str, str]], run_qa: Callable[[str, str, str], dict[str, Any]], run_accept: Callable[[], None], reset_workspace: Callable[[], None], done_dir: Path, failed_dir: Path) -> bool:
    card_path, done_dir, failed_dir = Path(card_path), Path(done_dir), Path(failed_dir)
    done_dir.mkdir(parents=True, exist_ok=True)
    failed_dir.mkdir(parents=True, exist_ok=True)
    original = card_path.read_text(encoding='utf-8')
    text = original
    try:
        for attempt in range(2):
            run_new_task(text)
            state = read_state()
            if (state.get('active_task') or {}).get('status') != 'AUDIT_READY':
                reset_workspace()
                card_path.replace(failed_dir / card_path.name)
                return False
            patch, log = read_evidence(text)
            result = run_qa(text, patch, log)
            if result.get('passed'):
                run_accept()
                card_path.replace(done_dir / card_path.name)
                return True
            if attempt == 0:
                text = original + '\n\n## 独立质检修改要求（自动回炉）\n' + '\n'.join(f'- {issue}' for issue in result.get('issues', [])) + '\n'
                reset_workspace()
        reset_workspace()
    except Exception:
        try:
            reset_workspace()
        finally:
            if card_path.exists():
                card_path.replace(failed_dir / card_path.name)
        return False
    card_path.replace(failed_dir / card_path.name)
    return False


def main() -> None:
    from scripts.auto_qa import load_gemini_api_key, run_auto_qa
    root = Path('queue')
    cards = list_queue_cards(root)
    if not cards:
        print('队列为空：无待处理任务。')
        return
    repo = Path(__file__).resolve().parent.parent
    state_file = repo / '.aasds' / 'project_state.yaml'
    env_key = load_gemini_api_key(repo / '.env')
    def command(*args: str) -> None:
        subprocess.run([sys.executable, str(repo / 'scripts' / args[0]), *args[1:]], cwd=repo, check=True)
    def state() -> dict[str, Any]:
        return json.loads(state_file.read_text(encoding='utf-8-sig'))
    def evidence(_: str) -> tuple[str, str]:
        p = subprocess.run(['git', 'diff', 'HEAD'], cwd=repo, capture_output=True, text=True, check=True)
        t = subprocess.run([sys.executable, '-m', 'pytest', '-q'], cwd=repo, capture_output=True, text=True)
        return p.stdout, t.stdout + t.stderr
    totals = {'完成': 0, '失败': 0}
    for card in cards:
        qa = lambda c, p, t: run_auto_qa(c, p, t, env_key)
        ok = process_single_card(card, lambda text: command('new_task.py', text), state, evidence, qa,
                                 lambda: command('accept_task.py'), lambda: None, root / 'done', root / 'failed')
        totals['完成' if ok else '失败'] += 1
    print(f"批量战报：共 {len(cards)} 张，完成 {totals['完成']} 张，失败 {totals['失败']} 张。")


if __name__ == '__main__':
    main()
