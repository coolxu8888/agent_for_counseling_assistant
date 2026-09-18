import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import web_browser_acceptance as acceptance


class BrowserAcceptanceLauncherTests(unittest.TestCase):
    def test_report_rejects_missing_browser_result(self):
        with tempfile.TemporaryDirectory() as raw:
            report_path = Path(raw) / "report.json"
            report = acceptance.build_report(
                source_commit="abc123",
                browser_result=None,
                process_returncode=0,
                launch_error="browser result was not produced",
                report_path=report_path,
            )

        self.assertEqual(report["status"], "ERROR")
        self.assertNotEqual(report["status"], "PASS")
        self.assertEqual(report["scenarios"][0]["status"], "ERROR")

    def test_malformed_browser_result_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as raw:
            malformed = Path(raw) / "browser_result.json"
            malformed.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(acceptance.AcceptanceRunnerError):
                acceptance._load_browser_result(malformed)

    def test_report_rejects_false_success_exit_code(self):
        browser_result = {
            "status": "PASS",
            "browser": {"name": "Microsoft Edge", "version": "synthetic"},
            "viewports": [{"width": 1440, "height": 1000}],
            "scenarios": [{"name": "desktop-main-flow", "status": "PASS"}],
            "console_errors": [],
            "api_status_summary": [],
            "screenshots": [],
        }

        report = acceptance.build_report(
            source_commit="abc123",
            browser_result=browser_result,
            process_returncode=1,
            launch_error=None,
            report_path=Path("report.json"),
        )

        self.assertEqual(report["status"], "ERROR")
        self.assertNotEqual(report["status"], "PASS")

    def test_report_never_copies_raw_request_material_or_absolute_fixture_path(self):
        fixture_path = r"C:\private\synthetic-workbench\agent-runs\qa-run-1"
        browser_result = {
            "status": "FAIL",
            "browser": {"name": "Microsoft Edge", "version": "synthetic"},
            "viewports": [{"width": 390, "height": 844}],
            "scenarios": [
                {
                    "name": "failure-input-retention",
                    "status": "FAIL",
                    "detail": fixture_path,
                    "request_body": "password=secret-material",
                }
            ],
            "console_errors": [fixture_path],
            "api_status_summary": [{"endpoint": "/api/run", "status": 500, "body": "secret-material"}],
            "screenshots": ["failure.png"],
        }

        report = acceptance.build_report(
            source_commit="abc123",
            browser_result=browser_result,
            process_returncode=1,
            launch_error=None,
            report_path=Path("report.json"),
            fixture_root=Path(r"C:\private\synthetic-workbench"),
        )

        rendered = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("secret-material", rendered)
        self.assertNotIn("synthetic-workbench", rendered)
        self.assertNotIn("request_body", rendered)
        self.assertEqual(report["screenshots"], ["failure.png"])

    def test_run_directory_is_unique_and_does_not_overwrite_existing_report(self):
        with tempfile.TemporaryDirectory() as raw:
            output_dir = Path(raw)
            first = acceptance.create_run_directory(output_dir)
            (first / "report.json").write_text("existing", encoding="utf-8")
            second = acceptance.create_run_directory(output_dir)
            existing = (first / "report.json").read_text(encoding="utf-8")

        self.assertNotEqual(first, second)
        self.assertEqual(existing, "existing")


if __name__ == "__main__":
    unittest.main()
