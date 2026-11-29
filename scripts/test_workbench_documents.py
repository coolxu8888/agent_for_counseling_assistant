import json
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from unittest import mock

from workbench_documents import (
    DocumentRevisionConflict,
    delete_current_document,
    load_current_document,
    new_document,
    normalize_document,
    render_current_document,
    save_current_document,
)


def sample_document(document_id="run-synthetic"):
    return new_document(
        document_id,
        [
            {
                "type": "heading",
                "level": 1,
                "runs": [{"text": "咨询记录", "marks": ["bold"]}],
            },
            {
                "type": "paragraph",
                "runs": [
                    {"text": "中文内容 ", "marks": []},
                    {"text": "重点", "marks": ["bold", "italic"]},
                ],
            },
            {
                "type": "list",
                "ordered": False,
                "items": [
                    [{"text": "第一项", "marks": []}],
                    [{"text": "第二项", "marks": ["italic"]}],
                ],
            },
            {
                "type": "table",
                "rows": [
                    [[{"text": "字段", "marks": ["bold"]}]],
                    [[{"text": "值", "marks": []}]],
                ],
            },
        ],
    )


class WorkbenchDocumentsTest(unittest.TestCase):
    def test_normalize_rejects_unknown_inline_mark(self):
        document = sample_document()
        document["blocks"][0]["runs"][0]["marks"] = ["underline"]

        with self.assertRaises(ValueError):
            normalize_document(document)

    def test_save_load_increments_revision_and_round_trips_chinese_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            saved = save_current_document(run_dir, sample_document())
            loaded = load_current_document(run_dir)

            self.assertEqual(saved["revision"], 1)
            self.assertEqual(loaded["revision"], 1)
            self.assertEqual(loaded["blocks"][1]["runs"][1]["text"], "重点")
            updated = dict(loaded)
            updated["blocks"] = loaded["blocks"] + [
                {"type": "paragraph", "runs": [{"text": "新增", "marks": []}]}
            ]
            saved_again = save_current_document(run_dir, updated, expected_revision=1)

        self.assertEqual(saved_again["revision"], 2)

    def test_stale_revision_conflict_does_not_overwrite_current_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            current = save_current_document(run_dir, sample_document())
            path = run_dir / "current_document.json"
            before = path.read_bytes()
            attempted = dict(current)
            attempted["blocks"] = [{"type": "paragraph", "runs": [{"text": "过期", "marks": []}]}]

            with self.assertRaises(DocumentRevisionConflict) as caught:
                save_current_document(run_dir, attempted, expected_revision=0)

            self.assertEqual(caught.exception.current["revision"], 1)
            self.assertEqual(path.read_bytes(), before)

    def test_concurrent_expected_revision_allows_only_one_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            current = save_current_document(run_dir, sample_document())
            original_load = load_current_document
            both_loaded = Barrier(2)

            def synchronized_load(target_run_dir):
                loaded = original_load(target_run_dir)
                try:
                    both_loaded.wait(timeout=1)
                except BrokenBarrierError:
                    pass
                return loaded

            def save_text(text):
                attempted = deepcopy(current)
                attempted["blocks"] = [
                    {"type": "paragraph", "runs": [{"text": text, "marks": []}]}
                ]
                try:
                    return "saved", save_current_document(
                        run_dir,
                        attempted,
                        expected_revision=1,
                    )
                except DocumentRevisionConflict as error:
                    return "conflict", error.current

            with mock.patch("workbench_documents.load_current_document", side_effect=synchronized_load):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(save_text, ["线程一", "线程二"]))

            statuses = sorted(status for status, _document in results)
            final = load_current_document(run_dir)

            self.assertEqual(statuses, ["conflict", "saved"])
            self.assertEqual(final["revision"], 2)
            self.assertIn(final["blocks"][0]["runs"][0]["text"], {"线程一", "线程二"})

    def test_render_current_document_writes_word_with_marks_lists_tables_and_template_fixture(self):
        template = Path(__file__).resolve().parents[1] / "docs" / "w3-soap-session-note-template.docx"
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            save_current_document(run_dir, sample_document())
            result = render_current_document(run_dir, template_path=template)
            output = run_dir / "output.docx"

            with zipfile.ZipFile(output) as package:
                xml = package.read("word/document.xml").decode("utf-8")
                rendered_styles = package.read("word/styles.xml")
            with zipfile.ZipFile(template) as package:
                template_styles = package.read("word/styles.xml")

        self.assertEqual(result["status"], "PASS")
        self.assertIn("咨询记录", xml)
        self.assertIn("第一项", xml)
        self.assertIn("字段", xml)
        self.assertEqual(xml.count("<w:cantSplit/>"), 2)
        self.assertIn("<w:b/>", xml)
        self.assertIn("<w:i/>", xml)
        self.assertIn('w:pgSz w:w="12240" w:h="15840"', xml)
        self.assertEqual(rendered_styles, template_styles)

    def test_render_failure_keeps_current_text_and_previous_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            save_current_document(run_dir, sample_document())
            first = render_current_document(run_dir)
            output = run_dir / "output.docx"
            before_output = output.read_bytes()
            before_document = (run_dir / "current_document.json").read_bytes()

            with mock.patch("workbench_documents.render_document_model", side_effect=RuntimeError("synthetic render failure")):
                failed = render_current_document(run_dir)

            self.assertEqual(failed["status"], "FAIL")
            self.assertEqual(failed["revision"], first["revision"])
            self.assertEqual(output.read_bytes(), before_output)
            self.assertEqual((run_dir / "current_document.json").read_bytes(), before_document)

    def test_delete_current_document_removes_only_current_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            save_current_document(run_dir, sample_document())
            (run_dir / "other-artifact.txt").write_text("keep", encoding="utf-8")

            delete_current_document(run_dir)

            self.assertIsNone(load_current_document(run_dir))
            self.assertEqual((run_dir / "other-artifact.txt").read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
