"""Synthetic regressions for model-provided intake clue shapes."""

import copy
import json
import unittest

from test_web_release_acceptance import temp_workbench


class IntakeClueSummaryTest(unittest.TestCase):
    def setUp(self):
        self.web, self.root = self.enterContext(temp_workbench())

    def summary(self, clues):
        return self.web.describe_workflow_mode({
            "workflow": "W1",
            "w1_mode": "intake_prep",
            "structured_output": {"known_clues": clues},
        })

    def test_source_tagged_clue_object_is_readable_without_mutation(self):
        clues = [{"id": "K1", "content": "合成伴侣转述线索", "source": "伴侣", "status": "未核实"}]
        before = copy.deepcopy(clues)
        notice = self.summary(clues)["workflow_mode_notice"]
        self.assertIn("合成伴侣转述线索", notice)
        self.assertIn("伴侣", notice)
        self.assertNotIn("{'", notice)
        self.assertEqual(clues, before)

    def test_existing_string_clues_remain_supported(self):
        self.assertIn("合成睡眠变化", self.summary(["合成睡眠变化"])["workflow_mode_notice"])

    def test_saved_generated_run_with_object_clues_loads_for_product(self):
        run_dir = self.root / "agent-runs" / "synthetic-clue-run"
        run_dir.mkdir(parents=True)
        (run_dir / "metadata.json").write_text(json.dumps({
            "status": "success", "workflow": "W1", "w1_mode": "intake_prep",
            "output_complete": True, "completion_marker_found": True, "finish_reason": "stop",
        }), encoding="utf-8")
        (run_dir / "clean_output.md").write_text("合成访谈准备", encoding="utf-8")
        (run_dir / "structured_output.json").write_text(json.dumps({
            "workflow": "W1", "document_type": "intake_form",
            "known_clues": [{"content": "合成线索", "source": "预约资料"}],
        }), encoding="utf-8")
        result = self.web.load_run_payload(self.web.AgentRunResult("W1", "success", run_dir))
        self.assertEqual(result["workflow_mode"], "intake_prep")
        self.assertIn("合成线索", result["workflow_mode_notice"])

    def test_empty_and_nontext_clues_do_not_break_product_summary(self):
        summary = self.summary([None, {}, 17, {"content": []}])
        self.assertEqual(summary["workflow_mode"], "intake_prep")
        self.assertEqual(summary["workflow_mode_notice"], "Using the pre-interview intake guide mode.")


if __name__ == "__main__":
    unittest.main()
