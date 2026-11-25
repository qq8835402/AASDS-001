from __future__ import annotations
import json, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.editorial_lookbook_skin import publish_editorial_lookbook

def run_macao_batch_publish(
    data_path: Path = ROOT / "data/macao_2026_events.json",
    out_dir: Path = ROOT / "reports/macao_2026",
    push_feishu: bool = False,
) -> dict[str, Any]:
    return publish_editorial_lookbook(data_path, out_dir, push_feishu=push_feishu)

if __name__ == "__main__":
    print(json.dumps(run_macao_batch_publish(), ensure_ascii=False, indent=2))
