"""Standalone unittest checks; run directly with the project Python."""
import base64
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import web_commander as web
from scripts import workspace_watcher as watcher


class WebCommanderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "workspace"
        self.server = web.Server(("127.0.0.1", 0), self.workspace)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        self.addCleanup(conn.close)
        h = dict(headers or {})
        if body is not None:
            h.setdefault("Content-Type", "application/json")
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        conn.request(method, path, body=body, headers=h)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()

    def post(self, path, data):
        return self.request("POST", path, data, {"Origin": self.server.origin, "X-CSRF-Token": self.server.token})

    @staticmethod
    def upload_file(name, kind, value):
        return {"name": name, "kind": kind, "data": base64.b64encode(value).decode()}

    def test_end_to_end_version_and_ai_provenance(self):
        script = "标题：测试展览\n时间：2026年\n地点：测试场地\n亮点：<script>alert(1)</script>\n".encode()
        files = [self.upload_file("稿件.txt", "source", script),
                 self.upload_file("01.jpg", "photo", b"real-photo"),
                 self.upload_file("02.jpg", "ai", b"ai-image")]
        status, _, _ = self.post("/api/upload", {"project": "测试项目", "files": files})
        self.assertEqual(status, 200)
        group = self.workspace / watcher.INBOX / "测试项目"
        self.assertEqual((group / "ai_visuals" / "02.jpg.aiupload").read_bytes(), b"ai-image")
        self.assertNotIn("02.jpg.aiupload", [p.name for p in watcher.files_in(group, True)])
        self.assertEqual(self.post("/api/start", {"project": "测试项目", "title": "画册标题", "subtitle": "副标题"})[0], 202)
        deadline = time.monotonic() + 30
        while self.server.workbench.state["running"] and time.monotonic() < deadline:
            time.sleep(.05)
        state = self.server.workbench.state
        self.assertFalse(state["running"])
        self.assertEqual(state["error"], "")
        report = state["report"]
        self.assertEqual(report["publication"]["subtitle"], "副标题")
        self.assertEqual(report["inputs"]["ai_visual_uploads"], ["02.jpg"])
        self.assertEqual(report["events"][0]["image"], "01.jpg")
        self.assertEqual(report["counts"]["real_photo_bound"], 1)
        output = self.workspace / watcher.OUTPUT / state["version"]
        self.assertTrue((output / "input_snapshot/ai_visuals/02.jpg.aiupload").exists())
        self.assertTrue(Path(report["artifacts"]["publication_data"]).is_file())
        self.assertTrue(Path(report["lookbook"]["artifacts"]["html_lookbook"]).is_file())
        saved = json.loads((output / "preprocess_report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, report)
        status, headers, document = self.request("GET", "/preview")
        self.assertEqual(status, 200)
        self.assertIn("sandbox allow-scripts", headers["Content-Security-Policy"])
        self.assertIn("副标题".encode(), document)
        self.assertNotIn(b"<script>alert(1)</script>", document)
        self.assertIn(b"&lt;script&gt;", document)
        self.assertEqual(self.post("/api/upload", {"project": "测试项目", "files": files})[0], 400)
        self.assertEqual((group / "稿件.txt").read_bytes(), script)

    def test_host_origin_csrf_and_type(self):
        self.assertEqual(self.request("GET", "/api/state", headers={"Host": "evil.test"})[0], 403)
        self.assertEqual(self.request("POST", "/api/start", {}, {"Origin": "http://evil.test", "X-CSRF-Token": self.server.token})[0], 403)
        self.assertEqual(self.request("POST", "/api/start", {}, {"Origin": self.server.origin, "X-CSRF-Token": "wrong"})[0], 403)
        self.assertEqual(self.request("POST", "/api/start", {}, {"Origin": self.server.origin})[0], 403)

    def test_invalid_names_and_upload_rollback(self):
        for value in ("../escape", "CON.txt", "x.", "A:B", ".hidden", "LPT1", "a\\b"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                web.safe_name(value)
        files = [self.upload_file("good.txt", "source", b"x"), self.upload_file("bad.exe", "source", b"x")]
        self.assertEqual(self.post("/api/upload", {"project": "test", "files": files})[0], 400)
        self.assertFalse((self.workspace / watcher.INBOX / "test/good.txt").exists())

    def test_upload_enforces_combined_limits_and_ai_name_collisions(self):
        upload = self.server.workbench.upload
        upload("test", [self.upload_file("picture.jpg", "ai", b"12")])
        group = self.workspace / watcher.INBOX / "test"
        with self.assertRaises(ValueError):
            upload("test", [self.upload_file("PICTURE.JPG", "photo", b"x")])
        with patch.object(web, "MAX_FILES", 1), self.assertRaises(ValueError):
            upload("test", [self.upload_file("new.txt", "source", b"x")])
        with patch.object(web, "MAX_PROJECT_BYTES", 2), self.assertRaises(ValueError):
            upload("test", [self.upload_file("new.txt", "source", b"x")])
        self.assertFalse((group / "new.txt").exists())
        self.assertEqual((group / "ai_visuals/picture.jpg.aiupload").read_bytes(), b"12")

    def test_watcher_lock_blocks_upload(self):
        _, _, logs = self.server.workbench.directories()
        with watcher.scan_lock(logs / "scan.lock"):
            status, _, _ = self.post("/api/upload", {"project": "test", "files": [self.upload_file("a.txt", "source", b"x")]})
        self.assertEqual(status, 400)

    def test_symlink_and_existing_ai_image_rejected(self):
        inbox, _, _ = self.server.workbench.directories()
        target = self.workspace / "target"
        target.mkdir()
        try:
            os.symlink(target, inbox / "linked", target_is_directory=True)
        except OSError:
            pass
        else:
            self.assertEqual(self.post("/api/upload", {"project": "linked", "files": [self.upload_file("a.txt", "source", b"x")]})[0], 400)
        group = inbox / "test"
        (group / "ai_visuals").mkdir(parents=True)
        (group / "a.txt").write_text("标题：测试\n亮点：测试内容", encoding="utf-8")
        (group / "ai_visuals/01.jpg").write_bytes(b"ai")
        self.server.workbench.worker("test", "title", "subtitle")
        self.assertIn("误认实拍", self.server.workbench.state["error"])

    def test_occupied_port_opens_browser(self):
        with patch.object(web.webbrowser, "open") as browser:
            self.assertEqual(web.main(["--port", str(self.server.server_port)]), 0)
            browser.assert_called_once_with(self.server.origin + "/")


class SubprocessChecks(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows console behavior")
    def test_pythonw_child_has_no_console_and_returns_output(self):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.is_file():
            self.skipTest("pythonw.exe unavailable")
        child = "import ctypes,json; print(json.dumps({'console': ctypes.windll.kernel32.GetConsoleWindow()}))"
        with tempfile.TemporaryDirectory() as temp:
            result_path = Path(temp) / "result.json"
            parent = ("import json,sys; from pathlib import Path; from scripts.web_commander import run_child; "
                      "Path(sys.argv[1]).write_text(json.dumps(run_child(['-c', sys.argv[2]])), encoding='utf-8')")
            proc = subprocess.run([str(pythonw), "-c", parent, str(result_path), child], cwd=ROOT, timeout=30)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(result_path.read_text(encoding="utf-8"))["console"], 0)

    def test_subprocess_launch_suppresses_windows_console(self):
        expected = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        result = subprocess.CompletedProcess([], 0, stdout='{"decision": "PASS"}', stderr="")
        with patch.object(web.subprocess, "run", return_value=result) as run:
            self.assertEqual(web.run_child(["example.py"])["decision"], "PASS")
            self.assertEqual(run.call_args.kwargs["creationflags"], expected)
            self.assertTrue(run.call_args.kwargs["capture_output"])
if __name__ == "__main__":
    unittest.main()