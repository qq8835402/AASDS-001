from pathlib import Path
from scripts.macao_2026_batch_publisher import run_macao_batch_publish


def test_macao_2026_multi_artifact_publish(tmp_path: Path):
    res = run_macao_batch_publish(out_dir=tmp_path, push_feishu=False)
    assert res["decision"] == "PASS"
    assert res["events_count"] == 6
    for key in ("html_lookbook", "markdown_guide", "csv_audit", "mobile_digest"):
        p = Path(res["artifacts"][key])
        assert p.exists() and p.stat().st_size > 100
