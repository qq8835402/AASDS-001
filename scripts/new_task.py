import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(r"C:\Users\qq883\Documents\ChatGPT\自动化开发\AASDS-001")
CONTRACT_FILE = REPO_ROOT / ".aasds" / "active_contract.json"


def generate_uuidv7() -> str:
    ms = int(time.time() * 1000)
    rand_a = uuid.uuid4().int & 0x0FFF
    rand_b = uuid.uuid4().int & 0x3FFFFFFFFFFFFFFF
    val = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0x2 << 62) | rand_b
    h = f"{val:032x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def main() -> None:
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        print('用法: python scripts\\new_task.py "用一句话描述你要开发的功能"')
        sys.exit(1)

    task_desc = sys.argv[1].strip()
    task_id = generate_uuidv7()

    contract = {
        "task_id": task_id,
        "task_version": 1,
        "contract_schema_version": "1.2.1",
        "governance_profile": "lite",
        "autonomy_profile": "supervised",
        "risk_classification": "R1",
        "base_ref": "main",
        "task_description": f"{task_desc}。同时在 tests/ 下编写对应的 pytest 单元测试（严禁依赖外网实时请求，网络调用请使用 mock 测试）。",
        "allowed_paths": ["scripts/**", "tests/**"],
        "forbidden_paths": [
            "docs/**",
            ".aasds/**",
            "governance/**",
            "scripts/orchestrator.py",
            "scripts/new_task.py"
        ],
        "test_commands": [
            {
                "command_id": "unit-test",
                "argv": ["python", "-m", "pytest", "-q"],
                "working_directory": ".",
                "timeout_seconds": 120
            }
        ]
    }

    CONTRACT_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT_FILE.write_text(json.dumps(contract, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[派单成功] 已生成新任务合同 {task_id}")
    print(f"[任务内容] {task_desc}\n")

    # 自动调起调度器发车
    res = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "orchestrator.py")], cwd=str(REPO_ROOT))
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()