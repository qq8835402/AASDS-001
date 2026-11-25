"""Standalone checks: python checks/inbox_preprocessor_checks.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import inbox_preprocessor as pre


def build(text):
    lines = [pre.SourceLine("稿件.txt", number, line) for number, line in enumerate(text.split("\n"), 1)]
    return pre.build_events(pre.split_blocks(lines))


class ProseChecks(unittest.TestCase):
    def assert_prose(self, paragraph, title):
        events, sources, gaps, skipped = build(paragraph)
        self.assertEqual(len(events), 1)
        self.assertEqual(skipped, [])
        self.assertEqual(events[0]["title"], title)
        self.assertEqual(events[0]["highlight"], paragraph)
        self.assertEqual(events[0]["date_range"], pre.UNSPECIFIED)
        self.assertEqual(events[0]["district"], pre.UNSPECIFIED)
        self.assertEqual([item["field"] for item in gaps[0]["missing_fields"]], ["date_range", "district"])
        self.assertEqual(events[0]["source_ref"], sources[0]["source_id"])
        self.assertEqual(gaps[0]["source_ref"], sources[0]["source_id"])

    def test_isolated_heading_boundary(self):
        for heading in ("短标题", "一" * 15, "# 短标题"):
            with self.subTest(heading=heading):
                events, _, _, skipped = build(heading)
                self.assertEqual(events, [])
                self.assertEqual(len(skipped), 1)
        self.assert_prose("一" * 16, "一" * 16)
        self.assert_prose("一" * 19, "一" * 18)

    def test_short_punctuated_prose_and_single_character(self):
        for paragraph in ("有活动，欢迎", "好！", "。", "*", "."):
            with self.subTest(paragraph=paragraph):
                self.assert_prose(paragraph, paragraph)

    def test_sentence_boundaries_and_fallback(self):
        cases = {
            "首句。Second sentence!": "首句。",
            "她说：“你好！”接着离开。": "她说：“你好！”",
            "Value 3.14 is exact. Next sentence.": "Value 3.14 is exact.",
            "First sentence!Second sentence": "First sentence!",
            "abcdefghijklmnopqrs,继续": "abcdefghijklmnopqr",
            "第一行没有结束\n第二行结束。后续": "第一行没有结束 第二行结束。",
        }
        for paragraph, title in cases.items():
            with self.subTest(paragraph=paragraph):
                self.assert_prose(paragraph, title)

    def test_multiline_full_text_and_source_range(self):
        paragraph = "  # 原样保留  \n\t正文\u3000  包含空格，\n*\n" + "长" * 200 + "结尾。  "
        events, sources, gaps, _ = build("短标题\n\n" + paragraph)
        self.assertEqual(events[0]["highlight"], paragraph)
        self.assertEqual(sources[0]["locator"], "稿件.txt#L3-L6")
        self.assertEqual([f["field"] for f in gaps[0]["missing_fields"]], ["date_range", "district"])

    def test_structured_blocks_keep_existing_behavior(self):
        text = "# 活动名称\n时间：2026年\n地点：澳门\n亮点：  真实  亮点  \n备注：不作为亮点"
        events, sources, gaps, skipped = build(text)
        self.assertEqual(skipped, [])
        event = events[0]
        self.assertEqual((event["title"], event["date_range"], event["district"], event["highlight"]),
                         ("活动名称", "2026年", "澳门", "真实 亮点"))
        self.assertEqual(gaps[0]["missing_fields"], [])
        self.assertEqual(sources[0]["locator"], "稿件.txt#L1-L5")
        events, _, gaps, _ = build("标题：展览\n时间：2026\n地点：澳门\n备注：草稿")
        self.assertEqual(events[0]["highlight"], pre.UNSPECIFIED)
        self.assertEqual([f["field"] for f in gaps[0]["missing_fields"]], ["highlight"])
        events, _, _, skipped = build("标题：甲\n亮点：描述")
        self.assertEqual(events[0]["title"], "甲")
        self.assertEqual(skipped, [])
        events, _, _, skipped = build("时间：2026年")
        self.assertEqual(events[0]["title"], "2026年")
        self.assertEqual(skipped, [])

    def test_file_boundaries_line_endings_and_duplicate_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "a" / "稿件.txt"
            second = root / "b" / "稿件.txt"
            first.parent.mkdir()
            second.parent.mkdir()
            first.write_bytes("  第一行，  \r\n\t第二行。  ".encode("utf-8"))
            second.write_bytes("第三份稿件！".encode("utf-8"))
            blocks = pre.split_blocks(pre.collect_source_lines([first, second]))
            events, sources, gaps, _ = pre.build_events(blocks)
            self.assertEqual([e["highlight"] for e in events], ["  第一行，  \r\n\t第二行。  ", "第三份稿件！"])
            self.assertEqual([s["locator"] for s in sources], ["a/稿件.txt#L1-L2", "b/稿件.txt#L1-L1"])
            self.assertEqual([e["source_ref"] for e in events], [s["source_id"] for s in sources])
            self.assertTrue(all([f["field"] for f in g["missing_fields"]] == ["date_range", "district"] for g in gaps))

    def test_docx_prose_preserves_paragraph_text(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "稿件.docx"
            document = Document()
            document.add_paragraph("  第一行，  ")
            document.add_paragraph("\t第二行。 ")
            document.save(path)
            events, sources, _, _ = pre.build_events(pre.split_blocks(pre.collect_source_lines([path])))
            self.assertEqual(events[0]["highlight"], "  第一行，  \n\t第二行。 ")
            self.assertEqual(sources[0]["locator"], "稿件.docx#L1-L2")

    def test_cli_writes_prose_and_gap_reports(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input.txt"
            paragraph = "\t自然段第一行，  \r\n第二行继续。 "
            source.write_bytes(("章节\r\n\r\n" + paragraph).encode("utf-8"))
            out = root / "out"
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "inbox_preprocessor.py"),
                 "--input", str(source), "--out", str(out), "--skip-render"],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads((out / "preprocessed" / "publication_data.json").read_text(encoding="utf-8"))
            report = json.loads((out / "preprocessed" / "source_lock_report.json").read_text(encoding="utf-8"))
            self.assertEqual(data["events"][0]["highlight"], paragraph)
            self.assertEqual(data["sources"][0]["locator"], "input.txt#L3-L4")
            self.assertEqual([f["field"] for f in report["gaps"][0]["missing_fields"]], ["date_range", "district"])


if __name__ == "__main__":
    unittest.main()