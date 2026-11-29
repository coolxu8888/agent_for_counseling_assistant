"""Synthetic regressions for intake display metadata across both Word paths."""

import json
import tempfile
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree

from run_agent import render_structured_markdown
from workbench_documents import new_document, render_current_document, save_current_document


LABELS = ("必填", "敏感信息", "风险相关")
BODY = ("具体风险线索保留", "敏感经历备注保留", "优先追问一？", "优先追问二？")


def text_block(text, *, heading=False, level=3, marks=None):
    block = {"type": "heading" if heading else "paragraph", "runs": [{"text": text, "marks": marks or []}]}
    if heading:
        block["level"] = level
    return block


def legacy_metadata_blocks():
    blocks = []
    for label, value in zip(LABELS, ("是", "否", "是")):
        blocks.extend([text_block(label, heading=True), text_block(value)])
    return blocks


def word_text(path):
    with zipfile.ZipFile(path) as package:
        root = ElementTree.fromstring(package.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    return ["".join(paragraph.itertext()) for paragraph in root.findall(".//w:p", ns)]


class IntakeExportMarkersTest(unittest.TestCase):
    def test_new_w1_markdown_omits_only_boolean_field_metadata(self):
        data = {
            "workflow": "W1", "document_type": "intake_form", "title": "Synthetic intake",
            "sections": [{"heading": "风险线索与追问", "fields": [{
                "label": "安全情况", "required": True, "sensitive": False, "risk_signal": True,
                "value": BODY[0], "notes": BODY[1], "suggested_questions": list(BODY[2:]),
                "known_clues_used": ["synthetic-clue-1"],
            }]}],
        }
        original = deepcopy(data)

        markdown = render_structured_markdown(data)

        for label in LABELS:
            self.assertNotIn("### " + label + "\n", markdown)
        for content in (*BODY, "synthetic-clue-1"):
            self.assertIn(content, markdown)
        self.assertEqual(data, original)

    def test_markdown_preserves_other_workflows_and_non_field_values(self):
        data = {
            "workflow": "W1", "document_type": "intake_form", "required": True,
            "sections": [{"heading": "Synthetic", "sensitive": True, "fields": [{
                "label": "Synthetic field", "required": "需要时必填", "sensitive": "敏感内容备注",
                "risk_signal": "风险相关正文", "notes": {"required": True},
            }]}],
        }
        markdown = render_structured_markdown(data)
        for content in ("## 必填\n", "### 敏感信息\n", "需要时必填", "敏感内容备注", "风险相关正文", "是"):
            self.assertIn(content, markdown)
        data["workflow"] = "W3"
        data["document_type"] = "session_note"
        data["sections"][0]["fields"][0].update(required=True, sensitive=False, risk_signal=True)
        for label in LABELS:
            self.assertIn("### " + label + "\n", render_structured_markdown(data))

    def render_legacy(self, blocks, source):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            if source is not None:
                (run_dir / "structured_output.json").write_text(source, encoding="utf-8")
            document = new_document("synthetic-intake", blocks)
            saved = save_current_document(run_dir, document)
            before = (run_dir / "current_document.json").read_bytes()

            result = render_current_document(run_dir)

            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["revision"], saved["revision"])
            self.assertEqual((run_dir / "current_document.json").read_bytes(), before)
            return word_text(run_dir / "output.docx")

    def test_old_w1_reexport_omits_exact_metadata_group_without_editing_current_document(self):
        blocks = [text_block("风险线索与优先追问", heading=True), *legacy_metadata_blocks()]
        blocks.extend(text_block(content, marks=["bold"]) for content in BODY)
        blocks.extend(legacy_metadata_blocks())
        blocks.append({"type": "list", "ordered": True, "items": [[{"text": "逐条追问保留", "marks": ["italic"]}]]})
        blocks.append({"type": "table", "rows": [[[ {"text": "敏感经历表格保留", "marks": []} ]]]})

        paragraphs = self.render_legacy(blocks, json.dumps({"workflow": "W1", "document_type": "intake_form"}))

        for label in LABELS:
            self.assertNotIn(label, paragraphs)
        for content in (*BODY, "1. 逐条追问保留", "敏感经历表格保留"):
            self.assertIn(content, paragraphs)

    def test_reexport_preserves_metadata_without_explicit_valid_w1_source(self):
        for source in (None, "{malformed", "[]", "{}", '{"workflow":"W3","document_type":"intake_form"}',
                       '{"workflow":"W1","document_type":"session_note"}'):
            with self.subTest(source=source):
                paragraphs = self.render_legacy(legacy_metadata_blocks(), source)
                for label in LABELS:
                    self.assertIn(label, paragraphs)

    def test_reexport_preserves_partial_changed_and_marked_metadata_groups(self):
        source = json.dumps({"workflow": "W1", "document_type": "intake_form"})
        changed = legacy_metadata_blocks()
        changed[1]["runs"][0]["text"] = "是，优先确认"
        different_level = legacy_metadata_blocks()
        different_level[2]["level"] = 2
        marked = legacy_metadata_blocks()
        marked[0]["runs"][0]["marks"] = ["bold"]
        for blocks in (legacy_metadata_blocks()[:4], changed, different_level, marked):
            with self.subTest(blocks=blocks):
                paragraphs = self.render_legacy(blocks, source)
                self.assertIn("必填", paragraphs)
                self.assertIn("敏感信息", paragraphs)


if __name__ == "__main__":
    unittest.main()
