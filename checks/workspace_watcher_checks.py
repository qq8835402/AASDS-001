"""Run with the project Python; temporary test data is removed automatically."""
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import workspace_watcher

SCRIPT = ROOT / "scripts" / "workspace_watcher.py"
INBOX = "01_扔这里_自动出画册"
OUT = "02_成品输出"


class WorkspaceChecks(unittest.TestCase):
    def setUp(self):
        (ROOT / "sandbox").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="watcher-check-", dir=ROOT / "sandbox")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.inbox = self.base / INBOX
        self.inbox.mkdir()
        self.task = self.inbox / "测试任务"
        self.task.mkdir()
        self.source = self.task / "稿件.txt"
        self.source.write_text("标题：测试展览\n时间：2026年\n地点：测试场地\n亮点：这是一段用于验证画册生成的说明。\n", encoding="utf-8")

    def run_scan(self, seconds="0.05"):
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, str(SCRIPT), "--once", "--workspace", str(self.base),
                               "--stable-seconds", seconds], cwd=ROOT, env=env,
                              capture_output=True, encoding="utf-8", timeout=30)

    def versions(self):
        return sorted((self.base / OUT).iterdir())

    def test_end_to_end_dedup_and_photo_revision(self):
        run = self.run_scan()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        first, = self.versions()
        report = json.loads((first / "preprocess_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["lookbook"]["decision"], "PASS")
        self.assertEqual(report["counts"]["ai_visual_pending"], 1)
        self.assertTrue(Path(report["lookbook"]["artifacts"]["html_lookbook"]).is_file())
        self.assertTrue((first / "input_snapshot" / "sources" / "稿件.txt").is_file())
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(len(self.versions()), 1)
        Image.new("RGB", (40, 30), "red").save(self.task / "01.jpg")
        run = self.run_scan()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(len(self.versions()), 2)
        state = json.loads((self.base / "99_处理日志" / "fingerprints.json").read_text(encoding="utf-8"))
        latest = Path(state["测试任务"]["output"])
        result = json.loads((latest / "preprocess_report.json").read_text(encoding="utf-8"))
        self.assertEqual(result["counts"]["real_photo_bound"], 1)
        self.assertIn("data:image/jpeg;base64,", (latest / "lookbook" / "lookbook.html").read_text(encoding="utf-8"))
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(len(self.versions()), 2)
        (latest / "lookbook" / "lookbook.html").unlink()
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(len(self.versions()), 3)

    def test_changes_during_stability_check_are_deferred(self):
        def modify(_):
            self.source.write_text("标题：新展览\n亮点：内容变化\n", encoding="utf-8")
        with patch.object(workspace_watcher.time, "sleep", side_effect=modify):
            result = workspace_watcher.scan(self.base, 0.5, logging.getLogger("workspace-test"))
        self.assertNotEqual(result, 0)
        self.assertEqual(self.versions(), [])
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(len(self.versions()), 1)

    def test_failure_does_not_record_fingerprint_and_retry_succeeds(self):
        self.source.write_text("孤立标题\n", encoding="utf-8")
        run = self.run_scan()
        self.assertNotEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertFalse((self.base / "99_处理日志" / "fingerprints.json").exists())
        self.source.write_text("标题：修复后展览\n亮点：一段有效描述。\n", encoding="utf-8")
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(len(self.versions()), 1)

    def test_watch_processes_new_task(self):
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        process = subprocess.Popen([sys.executable, str(SCRIPT), "--watch", "--workspace", str(self.base),
                                    "--interval", "0.1", "--stable-seconds", "0.05"],
                                   cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            state = self.base / "99_处理日志" / "fingerprints.json"
            deadline = time.monotonic() + 20
            while not state.exists() and time.monotonic() < deadline and process.poll() is None:
                time.sleep(0.05)
            self.assertTrue(state.exists(), "watch did not process the task")
            self.assertEqual(len(self.versions()), 1)
            self.assertTrue(process.poll() is None)
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    unittest.main(verbosity=2)