import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import model_attribution
import run_agent
from run_model_eval import DeepSeekConfig, load_deepseek_config


class ModelAttributionTest(unittest.TestCase):
    def test_formats_aliases_without_guessing_a_version(self):
        for model_id in ("deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"):
            with self.subTest(model_id=model_id):
                self.assertEqual(model_attribution.model_attribution(model_id), {
                    "model_id": model_id, "display_name": "DeepSeek Flash", "source": "configured",
                })

    def test_preserves_explicit_versions_suffixes_and_other_provider_names(self):
        for model_id, expected in (
            ("deepseek-v4-pro", "DeepSeek V4 Pro"),
            ("deepseek-v4.1-flash", "DeepSeek V4.1 Flash"),
            ("deepseek-v4.1-flash-20261102", "DeepSeek V4.1 Flash 20261102"),
            ("deepseek-chat", "DeepSeek Chat"),
            ("other-provider/model-2.7", "other-provider/model-2.7"),
        ):
            with self.subTest(model_id=model_id):
                self.assertEqual(model_attribution.model_attribution(model_id)["display_name"], expected)

    def test_rejects_secrets_urls_html_and_invalid_ids(self):
        for value in (None, {}, "", "x" * 129, "https://host/model", "//host/model",
                      "<b>model</b>", "model name", "sk-not-a-model", "api_key-sensitive",
                      "bearer-sensitive", "secret-model", "model?token=value", "../model"):
            with self.subTest(value=value):
                self.assertIsNone(model_attribution.model_attribution(value))
        self.assertIsNone(model_attribution.model_attribution("deepseek-chat", source="arbitrary"))

    def test_uses_shared_configuration_and_reflects_model_switch(self):
        file_values = {"DEEPSEEK_API_KEY": "test-credential", "DEEPSEEK_MODEL": "deepseek-v4-pro"}
        loader = lambda: load_deepseek_config(env_values=file_values)
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(model_attribution.configured_model_attribution(loader)["model_id"], "deepseek-v4-pro")
            with patch.dict("os.environ", {"DEEPSEEK_MODEL": "other-model-3"}):
                self.assertEqual(model_attribution.configured_model_attribution(loader)["model_id"], "other-model-3")

    def test_missing_configuration_returns_no_badge_or_exception_text(self):
        with patch.object(model_attribution, "load_deepseek_config", side_effect=ValueError("secret diagnostic")):
            self.assertIsNone(model_attribution.configured_model_attribution())

    def test_response_model_takes_precedence_and_legacy_metadata_falls_back(self):
        self.assertEqual(model_attribution.run_model_attribution({
            "model": "deepseek-v4-flash", "response_model": "deepseek-v4.1-flash",
        }), {"model_id": "deepseek-v4.1-flash", "display_name": "DeepSeek V4.1 Flash", "source": "response"})
        self.assertEqual(model_attribution.run_model_attribution({"model": "deepseek-chat"})["source"], "configured")
        self.assertEqual(model_attribution.run_model_attribution({
            "model": "deepseek-chat", "response_model": "sk-sensitive",
        })["model_id"], "deepseek-chat")
        self.assertIsNone(model_attribution.run_model_attribution(None))

    def test_generation_captures_returned_model_without_changing_request_model(self):
        for returned_model in ("deepseek-v4.1-flash", None, "sk-sensitive"):
            with self.subTest(returned_model=returned_model), tempfile.TemporaryDirectory() as temporary:
                response = {
                    "choices": [{"message": {"content": "合成咨询记录。\nAGENT_DONE_W3\n"}, "finish_reason": "stop"}],
                }
                if returned_model is not None:
                    response["model"] = returned_model
                fake_api = Mock(return_value=response)
                with patch.object(run_agent, "load_retrieval_map", return_value={}), \
                     patch.object(run_agent, "selected_chunk_ids_for_workflow", return_value=[]), \
                     patch.object(run_agent, "load_rag_chunks", return_value=[]), \
                     patch.object(run_agent, "validate_retrieval_coverage"), \
                     patch.object(run_agent, "build_prompt_package", return_value="合成测试提示"):
                    result = run_agent.run_agent_once(
                        "W3", inline_input="合成材料", run_root=Path(temporary), no_clean=True,
                        config=DeepSeekConfig(api_key="test-credential", model="deepseek-v4-flash"),
                        http_post_json=fake_api,
                    )
                metadata = json.loads((result.run_dir / "metadata.json").read_text(encoding="utf-8"))
                self.assertEqual(result.status, "success")
                self.assertEqual(fake_api.call_args.args[2]["model"], "deepseek-v4-flash")
                self.assertEqual(metadata["model"], "deepseek-v4-flash")
                if returned_model == "deepseek-v4.1-flash":
                    self.assertEqual(metadata["response_model"], returned_model)
                else:
                    self.assertNotIn("response_model", metadata)
                self.assertNotIn("test-credential", json.dumps(metadata))


class ModelAttributionApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Load an isolated module with an inert store: importing these tests never opens user data.
        spec = importlib.util.spec_from_file_location(
            "_model_attribution_api_test", Path(__file__).with_name("web_workbench.py")
        )
        cls.web = importlib.util.module_from_spec(spec)
        with patch("workbench_store.WorkbenchStore", return_value=Mock()):
            spec.loader.exec_module(cls.web)

    def setUp(self):
        self.config_patch = patch.object(model_attribution, "load_deepseek_config", return_value=DeepSeekConfig(
            api_key="test-secret-credential", model="deepseek-v4-flash", base_url="https://private.example"
        ))
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        environment = patch.dict("os.environ", {"WORKBENCH_ALLOW_SIGNUP": "true"}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.web.STORE = Mock()
        self.web.STORE.session_user.return_value = None
        user = {"id": 1, "user_id": 1, "username": "synthetic", "role": "counselor"}
        self.web.STORE.authenticate.return_value = {"user": user, "token": "fake-session", "expires_at": "future"}
        self.web.STORE.create_user.return_value = user
        self.web.STORE.recover_password.return_value = user
        self.log_patch = patch.object(self.web, "append_run_log")
        self.log_patch.start()
        self.addCleanup(self.log_patch.stop)

    def parse(self, response):
        status, _headers, body = response
        self.assertEqual(status, 200)
        payload = json.loads(body)
        attribution = payload["model_attribution"]
        self.assertEqual(attribution, {
            "model_id": "deepseek-v4-flash", "display_name": "DeepSeek Flash", "source": "configured",
        })
        self.assertNotIn("test-secret-credential", body.decode())
        self.assertNotIn("private.example", body.decode())
        return payload

    def test_session_login_signup_and_recovery_include_only_public_identity(self):
        handler = SimpleNamespace(headers={})
        self.parse(self.web.handle_session(handler))
        self.parse(self.web.handle_login({"username": "synthetic", "password": "fake-password"}, handler))
        self.parse(self.web.handle_signup({
            "username": "synthetic", "password": "fake-password", "password_confirm": "fake-password",
        }, handler))
        self.parse(self.web.handle_recover({
            "recovery_token": "synthetic-recovery", "new_password": "fake-password",
            "new_password_confirm": "fake-password",
        }, handler))

    def test_session_works_without_model_configuration(self):
        with patch.object(model_attribution, "load_deepseek_config", side_effect=ValueError("private detail")):
            status, _headers, body = self.web.handle_session(SimpleNamespace(headers={}))
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(body)["model_attribution"])
        self.assertNotIn("private detail", body.decode())

    def test_product_result_exposes_response_identity_without_raw_metadata(self):
        payload = self.web.product_run_payload({
            "status": "success", "clean_output": "合成内容",
            "metadata": {"model": "deepseek-v4-flash", "response_model": "deepseek-v4.1-flash",
                         "api_key": "private-credential", "usage": {"total_tokens": 9}},
            "model_attribution": {"model_id": "injected", "display_name": "injected", "source": "response"},
        })
        self.assertEqual(payload["model_attribution"], {
            "model_id": "deepseek-v4.1-flash", "display_name": "DeepSeek V4.1 Flash", "source": "response",
        })
        self.assertNotIn("metadata", payload)
        self.assertNotIn("private-credential", json.dumps(payload))
        self.assertNotIn("usage", json.dumps(payload))
        self.assertNotIn("injected", json.dumps(payload))

    def test_product_result_without_model_keeps_identity_null(self):
        self.assertIsNone(self.web.product_run_payload({"status": "success"})["model_attribution"])


if __name__ == "__main__":
    unittest.main()
