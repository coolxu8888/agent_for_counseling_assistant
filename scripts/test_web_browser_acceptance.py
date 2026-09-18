import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import web_browser_acceptance as acceptance


class BrowserAcceptanceLauncherTests(unittest.TestCase):
    EXPECTED_SCENARIOS = [
        "desktop-main-flow",
        "mobile-document-layout",
        "synthetic-continuation-and-failure-retry",
        "identity-and-console-health",
        "account-and-case-races",
    ]

    def _complete_browser_result(self):
        return {
            "status": "PASS",
            "browser": {"name": "Microsoft Edge", "version": "synthetic"},
            "viewports": [{"width": 1440, "height": 1000}, {"width": 390, "height": 844}],
            "scenarios": [{"name": name, "status": "PASS"} for name in self.EXPECTED_SCENARIOS],
            "console_errors": [],
            "api_status_summary": [{"endpoint": "/api/session", "method": "GET", "status": 200, "count": 1}],
            "screenshots": ["desktop-initial.png"],
            "edited_docx": "edited-current.docx",
            "provider_error_events": [],
            "screenshot_failures": [],
        }

    def test_main_flow_failure_marks_every_unfinished_scenario_failed(self):
        source = acceptance.JS_RUNNER.as_posix()
        probe = (
            "const runner = require(process.argv[1]);"
            "if (typeof runner.buildMainFlowScenarios !== 'function') "
            "  throw new Error('buildMainFlowScenarios is not exported');"
            "const rows = runner.buildMainFlowScenarios({desktopDone:true,mobileDone:true,continuationDone:true,failure:'logout failed',unexpectedConsoleErrors:[],screenshots:[]});"
            "if (rows.some(row => row.status === 'PASS')) throw new Error(JSON.stringify(rows));"
        )
        completed = subprocess.run(["node", "-e", probe, source], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)

    def test_report_requires_complete_browser_evidence_and_exact_scenarios(self):
        complete = self._complete_browser_result()
        valid = acceptance.build_report(
            source_commit="a" * 40,
            browser_result=complete,
            process_returncode=0,
            launch_error=None,
            report_path=Path("report.json"),
        )
        self.assertEqual(valid["status"], "PASS")
        for field in ("browser", "viewports", "console_errors", "api_status_summary", "screenshots", "screenshot_failures"):
            candidate = dict(complete)
            candidate.pop(field)
            with self.subTest(missing=field):
                report = acceptance.build_report(
                    source_commit="a" * 40,
                    browser_result=candidate,
                    process_returncode=0,
                    launch_error=None,
                    report_path=Path("report.json"),
                )
                self.assertEqual(report["status"], "ERROR")

        candidate = dict(complete)
        candidate["scenarios"] = candidate["scenarios"][:1]
        report = acceptance.build_report(
            source_commit="a" * 40,
            browser_result=candidate,
            process_returncode=0,
            launch_error=None,
            report_path=Path("report.json"),
        )
        self.assertEqual(report["status"], "ERROR")

        duplicate = dict(complete)
        duplicate["scenarios"] = list(complete["scenarios"])
        duplicate["scenarios"][-1] = dict(duplicate["scenarios"][0])
        duplicate_report = acceptance.build_report(
            source_commit="a" * 40,
            browser_result=duplicate,
            process_returncode=0,
            launch_error=None,
            report_path=Path("report.json"),
        )
        self.assertEqual(duplicate_report["status"], "ERROR")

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
        browser_result = self._complete_browser_result()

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
        browser_result = self._complete_browser_result()
        browser_result["status"] = "FAIL"
        browser_result["scenarios"][0] = {
            "name": "desktop-main-flow",
            "status": "FAIL",
            "detail": fixture_path + " password=secret-material",
        }
        browser_result["console_errors"] = [
            fixture_path,
            "Traceback in /opt/workbench/run-data/secret.json and /srv/app/cache",
        ]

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
        self.assertNotIn("/opt/workbench/run-data/secret.json", rendered)
        self.assertNotIn("/srv/app/cache", rendered)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["screenshots"], ["desktop-initial.png"])
        self.assertEqual(report["api_status_summary"][0]["endpoint"], "/api/session")
        self.assertIn("<fixture>", report["scenarios"][0]["detail"])
        self.assertIn("<redacted>", report["scenarios"][0]["detail"])

    def test_run_directory_is_unique_and_does_not_overwrite_existing_report(self):
        with tempfile.TemporaryDirectory() as raw:
            output_dir = Path(raw)
            first = acceptance.create_run_directory(output_dir)
            (first / "report.json").write_text("existing", encoding="utf-8")
            second = acceptance.create_run_directory(output_dir)
            existing = (first / "report.json").read_text(encoding="utf-8")

        self.assertNotEqual(first, second)
        self.assertEqual(existing, "existing")

    def test_timed_out_child_is_terminated_before_timeout_is_reported(self):
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            acceptance.run_process_with_timeout(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                timeout=0.1,
            )
        self.assertLess(time.monotonic() - started, 8)

    def test_posix_cleanup_kills_saved_group_after_parent_exits(self):
        process = mock.Mock()
        process.pid = 4321
        process.poll.return_value = None
        process.wait.side_effect = [None, None]
        sigkill = 9
        with (
            mock.patch.object(acceptance.os, "name", "posix"),
            mock.patch.object(acceptance.os, "killpg", create=True) as killpg,
            mock.patch.object(acceptance.signal, "SIGKILL", sigkill, create=True),
        ):
            acceptance._terminate_process_tree(process, process_group_id=4321)

        self.assertEqual(
            killpg.call_args_list,
            [
                mock.call(4321, acceptance.signal.SIGTERM),
                mock.call(4321, sigkill),
            ],
        )

    def test_windows_taskkill_cleanup_has_a_timeout(self):
        process = mock.Mock()
        process.pid = 4321
        process.poll.return_value = None
        process.wait.return_value = None
        with mock.patch.object(acceptance.os, "name", "nt"), mock.patch.object(acceptance.subprocess, "run") as run:
            acceptance._terminate_process_tree(process, process_group_id=None)

        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.kwargs["timeout"], 5)

    def test_real_timeout_terminates_spawned_child_and_grandchild(self):
        with tempfile.TemporaryDirectory() as raw:
            grandchild_pid_file = Path(raw) / "grandchild.pid"
            parent_pid_file = Path(raw) / "parent-and-grandchild.pid"
            grandchild_code = (
                "import os,pathlib,sys,time; "
                "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()), encoding='ascii'); "
                "time.sleep(30)"
            )
            parent_code = (
                "import os,pathlib,subprocess,sys,time; "
                "child=subprocess.Popen([sys.executable, '-c', sys.argv[3], sys.argv[1]]); "
                "pathlib.Path(sys.argv[2]).write_text(f'{os.getpid()}:{child.pid}', encoding='ascii'); "
                "time.sleep(30)"
            )
            command = [
                sys.executable,
                "-c",
                parent_code,
                str(grandchild_pid_file),
                str(parent_pid_file),
                grandchild_code,
            ]
            with self.assertRaises(subprocess.TimeoutExpired):
                acceptance.run_process_with_timeout(command, timeout=1.0)

            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not parent_pid_file.exists():
                time.sleep(0.05)
            self.assertTrue(parent_pid_file.exists(), "parent did not publish descendant PIDs")
            parent_pid, grandchild_pid = [int(item) for item in parent_pid_file.read_text(encoding="ascii").split(":")]

            def running(pid):
                if os.name == "nt":
                    probe = subprocess.run(
                        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    return str(pid) in probe.stdout
                try:
                    os.kill(pid, 0)
                except (OSError, ProcessLookupError):
                    return False
                return True

            while time.monotonic() < deadline and (running(parent_pid) or running(grandchild_pid)):
                time.sleep(0.05)
            self.assertFalse(running(parent_pid), "timed-out parent survived cleanup")
            self.assertFalse(running(grandchild_pid), "timed-out grandchild survived cleanup")

    def test_initial_store_is_temporary_before_fixture_rebinding(self):
        with acceptance.synthetic_fixture() as (module, temp_root):
            initial_db = Path(module._INITIAL_STORE_DB_PATH).resolve()
            self.assertTrue(initial_db.is_relative_to(Path(temp_root).resolve()))
            self.assertTrue(initial_db.exists())
            self.assertTrue(Path(module.STORE.db_path).resolve().is_relative_to(Path(temp_root).resolve()))


if __name__ == "__main__":
    unittest.main()
