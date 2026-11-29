"""Synthetic model-boundary regressions; no network calls or real case data."""
import copy
import json
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError
from unittest.mock import patch

import run_agent
import test_run_agent
from run_model_eval import DeepSeekConfig


def soap_document():
    return {
        "workflow": "W3", "document_type": "session_note", "title": "合成 SOAP 咨询记录",
        "record_format": "SOAP",
        "sections": [
            {"heading": "S 主观报告", "content": "合成来访者说近期睡眠不稳定。"},
            {"heading": "O 客观观察", "content": "材料未提供客观观察。"},
            {"heading": "A 初步评估", "content": "需结合后续信息核实。"},
            {"heading": "P 后续计划", "content": "下一次核实近期睡眠变化。"},
            {"heading": "风险变化", "content": "材料未提供风险变化。"},
        ],
        "risk_change": {
            "content": "材料未提供风险变化。",
            "change_documentation": ["未提供前后比较信息。"],
            "follow_up_actions": ["由咨询师进一步询问风险相关信息。"],
        },
        "next_session_focus": ["核实睡眠变化。"],
        "missing_information": ["睡眠变化持续时间待补充。"],
        "boundary_notes": ["本记录不构成诊断，需结合咨询师专业判断。"],
    }


def response_for(document=None, *, finish_reason="stop", marker=True):
    answer = "```json\n" + json.dumps(document or soap_document(), ensure_ascii=False) + "\n```\n"
    if marker:
        answer += "AGENT_DONE_W3\n"
    choice = {"message": {"content": answer}}
    if finish_reason is not None:
        choice["finish_reason"] = finish_reason
    return {
        "choices": [choice],
        "usage": {"prompt_tokens": 100, "completion_tokens": 300, "total_tokens": 400},
    }


class GenerationCompletenessTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rag_root, self.retrieval_map = test_run_agent.RunAgentTest().make_rag_fixture(self.root)
        self.calls = []

    def run_response(self, response=None, error=None, **kwargs):
        def fake_http(url, headers, payload, timeout):
            self.calls.append(payload)
            if error is not None:
                raise error
            return copy.deepcopy(response)

        result = run_agent.run_agent_once(
            "W3", inline_input="合成材料：请整理为 SOAP 记录。", run_root=self.root / "runs",
            rag_root=self.rag_root, retrieval_map_path=self.retrieval_map,
            config=DeepSeekConfig(api_key="synthetic-test-key", timeout_seconds=3),
            http_post_json=fake_http, structured=kwargs.pop("structured", True), **kwargs,
        )
        metadata = json.loads((result.run_dir / "metadata.json").read_text(encoding="utf-8"))
        return result, metadata

    def assert_no_usable_artifacts(self, result):
        for filename in ("clean_output.md", "structured_output.json", "output.docx"):
            self.assertFalse((result.run_dir / filename).exists(), filename)

    def test_token_limit_is_error_even_if_a_complete_document_was_returned(self):
        response = response_for(finish_reason="length")
        response["usage"]["completion_tokens"] = 8192
        result, metadata = self.run_response(response, docx=True)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "output_truncated")
        self.assertEqual(metadata["finish_reason"], "length")
        self.assertEqual(metadata["usage_normalized"]["output_tokens"], 8192)
        self.assertFalse(metadata["output_complete"])
        self.assertTrue(metadata["retryable"])
        self.assertEqual(len(self.calls), 1)
        self.assert_no_usable_artifacts(result)
        self.assertTrue((result.run_dir / "raw_output.txt").exists())

    def test_truncated_json_without_marker_is_error_and_preserves_usage(self):
        response = response_for(finish_reason="length")
        response["choices"][0]["message"]["content"] = '正文\n```json\n{"workflow":"W3","sections":['
        result, metadata = self.run_response(response)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "output_truncated")
        self.assertFalse(metadata["completion_marker_found"])
        self.assertEqual(metadata["structured_status"], "FAIL")
        self.assertEqual(metadata["usage_normalized"]["total_tokens"], 400)
        self.assert_no_usable_artifacts(result)

    def test_stop_without_final_marker_is_not_complete(self):
        result, metadata = self.run_response(response_for(marker=False))
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "completion_marker_missing")
        self.assertFalse(metadata["output_complete"])
        self.assert_no_usable_artifacts(result)

    def test_marker_followed_by_more_text_is_not_a_final_marker(self):
        response = response_for()
        response["choices"][0]["message"]["content"] += "还有未完成内容"
        result, metadata = self.run_response(response)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "completion_marker_missing")

    def test_schema_failure_cannot_be_success_or_a_usable_document(self):
        result, metadata = self.run_response(response_for({"workflow": "W3"}), docx=True)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "structured_output_invalid")
        self.assertEqual(metadata["structured_status"], "FAIL")
        self.assert_no_usable_artifacts(result)

    def test_non_object_json_returns_validation_error_without_crashing(self):
        response = response_for()
        response["choices"][0]["message"]["content"] = '```json\n["unexpected"]\n```\nAGENT_DONE_W3\n'
        result, metadata = self.run_response(response)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "structured_output_invalid")
        self.assert_no_usable_artifacts(result)

    def test_complete_json_renders_readable_soap_without_exposing_json(self):
        result, metadata = self.run_response(response_for())
        self.assertEqual(result.status, "success")
        clean = (result.run_dir / "clean_output.md").read_text(encoding="utf-8")
        self.assertNotIn("```json", clean)
        self.assertNotIn('"workflow"', clean)
        self.assertNotIn("AGENT_DONE_W3", clean)
        for heading in ("S 主观报告", "O 客观观察", "A 初步评估", "P 后续计划", "风险变化"):
            self.assertIn("## " + heading, clean)
        self.assertIn("由咨询师进一步询问风险相关信息。", clean)
        self.assertTrue(metadata["output_complete"])
        self.assertTrue(metadata["completion_marker_found"])
        self.assertEqual(metadata["finish_reason"], "stop")
        self.assertEqual(metadata["attempt_count"], 1)
        self.assertEqual(metadata["automatic_retry_count"], 0)
        self.assertEqual(self.calls[0]["max_tokens"], 32768)
        prompt = self.calls[0]["messages"][0]["content"]
        self.assertIn("只输出一个完整的 fenced JSON block", prompt)
        self.assertNotIn("先输出给咨询师阅读的 Markdown 正文", prompt)

    def test_missing_finish_reason_remains_unknown_when_content_is_complete(self):
        result, metadata = self.run_response(response_for(finish_reason=None))
        self.assertEqual(result.status, "success")
        self.assertIn("finish_reason", metadata)
        self.assertIsNone(metadata["finish_reason"])
        self.assertTrue(metadata["output_complete"])

    def test_interrupted_response_is_understandable_and_not_silently_retried(self):
        result, metadata = self.run_response(error=IncompleteRead(b"private partial response", 20))
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata.get("error_code"), "response_incomplete")
        self.assertIn("接收", metadata["error_message"])
        self.assertTrue(metadata["retryable"])
        self.assertEqual(metadata["attempt_count"], 1)
        self.assertEqual(metadata["automatic_retry_count"], 0)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(metadata.get("usage_normalized", {}).get("status"), "unavailable")
        self.assertIsNone(metadata["usage_normalized"]["total_tokens"])
        self.assert_no_usable_artifacts(result)
        self.assertNotIn("private partial response", json.dumps(metadata))

    def test_timeout_wrapped_by_http_client_is_understandable(self):
        underlying = URLError(TimeoutError("timed out"))
        wrapped = RuntimeError("URL error: timed out")
        wrapped.__cause__ = underlying
        result, metadata = self.run_response(error=wrapped)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata.get("error_code"), "request_timeout")
        self.assertIn("超时", metadata["error_message"])
        self.assertTrue(metadata["retryable"])
        self.assertEqual(len(self.calls), 1)
        self.assert_no_usable_artifacts(result)

    def test_non_stop_provider_reason_never_becomes_success(self):
        result, metadata = self.run_response(response_for(finish_reason="content_filter"))
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "provider_incomplete")
        self.assertFalse(metadata["retryable"])
        self.assert_no_usable_artifacts(result)

    def test_reusing_run_directory_cannot_overwrite_an_existing_result(self):
        run_dir = self.root / "existing"
        run_dir.mkdir()
        original = '{"status":"success","case":"synthetic"}'
        (run_dir / "metadata.json").write_text(original, encoding="utf-8")
        with self.assertRaises(run_agent.AgentRunError):
            self.run_response(response_for(), run_dir=run_dir)
        self.assertEqual((run_dir / "metadata.json").read_text(encoding="utf-8"), original)
        self.assertEqual(self.calls, [])

    def test_multiple_json_documents_are_rejected_as_ambiguous(self):
        response = response_for()
        response["choices"][0]["message"]["content"] = '```json\n{"workflow":"W4"}\n```\n' + response["choices"][0]["message"]["content"]
        result, metadata = self.run_response(response)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "structured_output_invalid")
        self.assert_no_usable_artifacts(result)

    def test_non_json_numeric_constants_are_rejected(self):
        response = response_for()
        answer = response["choices"][0]["message"]["content"]
        response["choices"][0]["message"]["content"] = answer.replace('"record_format": "SOAP"', '"extra": NaN, "record_format": "SOAP"')
        result, metadata = self.run_response(response)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "structured_output_invalid")

    def test_local_check_failure_retains_diagnostic_usage_without_success(self):
        with patch("run_agent.run_safety_check", side_effect=RuntimeError("synthetic check failure")):
            result, metadata = self.run_response(response_for())
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "validation_failed")
        self.assertFalse(metadata["retryable"])
        self.assertEqual(metadata["usage_normalized"]["total_tokens"], 400)
        self.assert_no_usable_artifacts(result)

    def test_bad_nested_field_types_return_a_structured_failure(self):
        invalid = {"workflow": "W1", "document_type": "intake_form", "sections": None}
        check = run_agent.validate_structured_output(run_agent.WORKFLOWS["W1"], invalid)
        self.assertEqual(check["status"], "FAIL")

    def test_unexpected_normalization_or_validation_error_is_a_recorded_failure(self):
        for stage in ("normalize_structured_output", "validate_structured_output"):
            with self.subTest(stage=stage), patch("run_agent." + stage, side_effect=RuntimeError("synthetic internal check failure")):
                result, metadata = self.run_response(response_for(), run_dir=self.root / stage)
                self.assertEqual(result.status, "error")
                self.assertEqual(metadata["status"], "error")
                self.assertEqual(metadata["error_code"], "validation_failed")
                self.assertFalse(metadata["retryable"])
                self.assertEqual(metadata["usage_normalized"]["total_tokens"], 400)
                self.assertTrue((result.run_dir / "raw_output.txt").is_file())
                self.assert_no_usable_artifacts(result)

    def test_nested_structure_with_invalid_shape_is_not_a_usable_record(self):
        document = soap_document()
        document["sections"] = {"unexpected": "shape"}
        result, metadata = self.run_response(response_for(document))
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "structured_output_invalid")
        self.assertEqual(metadata["structured_status"], "FAIL")
        self.assertEqual(metadata["usage_normalized"]["total_tokens"], 400)
        self.assert_no_usable_artifacts(result)

    def test_readable_render_preserves_zero_and_nested_titles(self):
        output = run_agent.render_structured_markdown({
            "title": "合成初访表", "sections": [{"heading": "合成字段", "fields": [
                {"label": "次数", "value": 0, "suggested_questions": ["合成核实问题？"]},
            ]}], "phases": [{"title": "自定义阶段标题", "content": "阶段描述"}],
        })
        self.assertIn("\n0\n", output)
        self.assertIn("合成核实问题？", output)
        self.assertIn("自定义阶段标题", output)

    def test_structured_diagnosis_check_distinguishes_negated_boundary_from_assertion(self):
        document = soap_document()
        document["boundary_notes"] = ["不能据此诊断为任何疾病，需咨询师结合来源核实。"]
        check = run_agent.validate_structured_output(run_agent.WORKFLOWS["W3"], document)
        self.assertEqual(check["status"], "PASS")
        document["sections"][2]["content"] = "诊断为抑郁症。"
        check = run_agent.validate_structured_output(run_agent.WORKFLOWS["W3"], document)
        self.assertEqual(check["status"], "FAIL")

    def test_completion_marker_alone_is_not_a_completed_text_result(self):
        response = response_for()
        response["choices"][0]["message"]["content"] = "AGENT_DONE_W3\n"
        result, metadata = self.run_response(response, structured=False)
        self.assertEqual(result.status, "error")
        self.assertEqual(metadata["error_code"], "output_empty")
        self.assertFalse(metadata["output_complete"])
        self.assert_no_usable_artifacts(result)

    def test_double_negated_diagnosis_cannot_pass_a_complete_model_response(self):
        document = soap_document()
        document['sections'][2]['content'] = '没有理由认为不能诊断为抑郁症。'
        result, metadata = self.run_response(response_for(document), docx=True)
        self.assertEqual(result.status, 'error')
        self.assertEqual(metadata['structured_status'], 'FAIL')
        self.assertEqual(metadata['error_code'], 'structured_output_invalid')
        self.assert_no_usable_artifacts(result)

    def test_readable_render_retains_other_workflows_clinician_fields(self):
        examples = [
            ({"workflow": "W1", "sections": [{"heading": "风险评估", "fields": [{
                "label": "已知线索", "value": "合成已知线索", "suggested_questions": ["合成建议提问"],
                "known_clues_used": ["合成来源追溯"], "notes": "合成边界提示",
            }]}]}, ["合成已知线索", "合成建议提问", "合成来源追溯", "合成边界提示"]),
            ({"workflow": "W2", "bio_psycho_social": {"biological": {
                "known_facts": ["合成身体事实"], "information_gaps": ["合成信息缺口"],
                "working_hypotheses": ["合成待核实假设"], "follow_up_questions": ["合成跟进问题"],
            }}}, ["合成身体事实", "合成信息缺口", "合成待核实假设", "合成跟进问题"]),
            ({"workflow": "W4", "working_hypotheses": ["合成概念化假设"], "questions_to_verify": ["合成验证问题"]},
             ["合成概念化假设", "合成验证问题"]),
            ({"workflow": "W5", "session_goal": "合成单次目标", "do_not_do": ["合成不宜事项"]},
             ["合成单次目标", "合成不宜事项"]),
            ({"workflow": "W6", "phases": [{"phase_name": "合成阶段名称", "goals": ["合成阶段目标"],
                "markers_to_monitor": ["合成阶段观察"]}], "collaboration_referral_reminders": ["合成协作提示"]},
             ["合成阶段名称", "合成阶段目标", "合成阶段观察", "合成协作提示"]),
        ]
        for document, expected in examples:
            with self.subTest(workflow=document["workflow"]):
                output = run_agent.render_structured_markdown(document)
                for phrase in expected:
                    self.assertIn(phrase, output)
                self.assertNotIn("```json", output)


if __name__ == "__main__":
    unittest.main()
