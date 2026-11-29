"""Non-UI enumeration regressions; only temporary synthetic workspaces are used."""

import builtins
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from test_web_release_acceptance import temp_workbench


class WorkspaceEnumerationIntegrityTests(unittest.TestCase):
    def setUp(self):
        # All guards are reversible patches owned by this test's ExitStack.
        # No persistent audit hook or monkeypatch survives the test cleanup.
        repo = Path(__file__).resolve().parents[1]
        temporary_root = Path(tempfile.gettempdir()).resolve()
        protected = [(repo / name).resolve() for name in (
            "workbench-data", "agent-runs", "workbench-run-log.jsonl", "eval-results/api",
        )]

        def inside(path, root):
            return path == root or root in path.parents

        def guarded_open(original):
            def open_file(file, mode="r", *args, **kwargs):
                if not isinstance(file, int):
                    path = Path(os.fsdecode(file)).resolve()
                    if path.name.lower() == ".env" or any(inside(path, root) for root in protected):
                        raise AssertionError("Synthetic test attempted protected data access.")
                    if any(flag in mode for flag in "wax+") and not inside(path, temporary_root):
                        raise AssertionError("Synthetic test attempted a non-temporary write.")
                return original(file, mode, *args, **kwargs)
            return open_file

        original_connect = sqlite3.connect

        def connect(database, *args, **kwargs):
            if database != ":memory:" and not inside(Path(database).resolve(), temporary_root):
                raise AssertionError("Synthetic test attempted non-temporary SQLite access.")
            return original_connect(database, *args, **kwargs)

        previous_bytecode = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        self.addCleanup(setattr, sys, "dont_write_bytecode", previous_bytecode)
        self.enterContext(patch("builtins.open", guarded_open(builtins.open)))
        self.enterContext(patch("io.open", guarded_open(io.open)))
        self.enterContext(patch.object(sqlite3, "connect", connect))
        for target in ("socket.socket.connect", "socket.socket.bind", "socket.getaddrinfo",
                       "socket.socket.sendto", "subprocess.Popen", "os.system"):
            self.enterContext(patch(target, side_effect=AssertionError("Network/process use is forbidden.")))
        self.enterContext(patch.dict(os.environ, {
            "WORKBENCH_USER": "synthetic.bootstrap", "WORKBENCH_PASSWORD": "synthetic-bootstrap-credential",
            "WORKBENCH_ADMIN_USER": "", "WORKBENCH_ALLOW_SIGNUP": "false",
            "WORKBENCH_SIGNUP_INVITE_CODE": "", "DEEPSEEK_API_KEY": "",
        }))
        self.web, self.root = self.enterContext(temp_workbench())
        self.owner = self.web.STORE.create_user("synthetic.owner", "synthetic-owner-credential", role="admin")
        self.other = self.web.STORE.create_user("synthetic.other", "synthetic-other-credential")
        self.case = self.web.STORE.create_case(self.owner["id"], "Synthetic target case")
        self.keep_case = self.web.STORE.create_case(self.owner["id"], "Synthetic retained case")
        self.other_case = self.web.STORE.create_case(self.other["id"], "Synthetic other account")
        self.base = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def add_runs(self, count, *, user=None, case=None, prefix="owner", files=None):
        user, case = user or self.owner, case or self.case
        paths, records = [], []
        for index in range(count):
            run = self.web.RUN_ROOT / f"synthetic-{prefix}-{index:04d}"
            if files is not None:
                run.mkdir(parents=True)
                for name, content in files.items():
                    (run / name).write_text(content, encoding="utf-8")
            records.append((str(run.resolve()), user["id"], case["id"], "W3", "workflow.run",
                            (self.base + timedelta(seconds=index)).isoformat()))
            paths.append(run)
        with self.web.STORE.connect() as connection:
            connection.executemany(
                "INSERT INTO run_artifacts (run_dir, user_id, case_id, workflow, source_action, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)", records,
            )
        return paths

    def old_lookup_run(self):
        runs = self.add_runs(1001)
        runs[0].mkdir(parents=True)
        (runs[0] / "clean_output.md").write_text("Synthetic retained old result", encoding="utf-8")
        return runs[0]

    def test_web_opaque_lookup_finds_owned_run_older_than_latest_1000(self):
        oldest = self.old_lookup_run()
        self.assertIsNone(self.web.find_web_run_record(self.other["id"], oldest.name))
        result = self.web.find_web_run_record(self.owner["id"], oldest.name)
        self.assertIsNotNone(result, "Registered owned history must not expire at the UI enumeration limit.")
        self.assertEqual(Path(result["run_dir"]), oldest)

    def test_mobile_opaque_lookup_finds_owned_run_older_than_latest_1000(self):
        oldest = self.old_lookup_run()
        self.assertIsNone(self.web.find_mobile_run_record(self.other["id"], oldest.name))
        result = self.web.find_mobile_run_record(self.owner["id"], oldest.name)
        self.assertIsNotNone(result, "Mobile lookup must cover all owned registered runs.")
        self.assertEqual(Path(result["run_dir"]), oldest)

    def test_canonical_lookup_finds_owned_run_older_than_latest_1000(self):
        oldest = self.old_lookup_run()
        self.assertEqual(self.web._authorized_document_run(self.other, oldest.name), (None, None))
        record, run_dir = self.web._authorized_document_run(self.owner, oldest.name)
        self.assertIsNotNone(record, "Canonical document access must not depend on the latest 1000 runs.")
        self.assertEqual(run_dir, oldest)

    def deletion_sources(self):
        removed = self.add_runs(1001, files={})
        (removed[0] / "current_document.json").write_text("{}", encoding="utf-8")
        (removed[0] / "clean_output.md").write_text("Synthetic text to remove", encoding="utf-8")
        retained = self.add_runs(1, case=self.keep_case, prefix="retained", files={"clean_output.md": "Retained"})[0]
        foreign = self.add_runs(1, user=self.other, case=self.other_case, prefix="foreign",
                                files={"clean_output.md": "Other account"})[0]
        return removed, retained, foreign

    def assert_case_deletion_complete(self, removed, retained, foreign):
        self.assertIsNone(self.web.STORE.get_case(self.owner["id"], self.case["id"]))
        self.assertTrue(retained.is_dir(), "Deleting one case must preserve the owner's other case.")
        self.assertTrue(foreign.is_dir(), "Deleting one case must preserve another account's files.")
        self.assertIsNotNone(self.web.STORE.get_run_artifact(self.owner["id"], str(retained)))
        self.assertIsNotNone(self.web.STORE.get_run_artifact(self.other["id"], str(foreign)))
        self.assertFalse(any(run.exists() for run in removed), "All 1001 run directories and canonical states must be removed.")

    def test_store_case_delete_removes_all_1001_runs_and_preserves_other_cases(self):
        removed, retained, foreign = self.deletion_sources()
        result = self.web.STORE.delete_case(self.owner["id"], self.case["id"])
        self.assertIsNotNone(result)
        self.assert_case_deletion_complete(removed, retained, foreign)
        self.assertEqual(result["counts"]["run_artifacts"], 1001)

    def test_web_case_delete_removes_all_1001_runs_and_preserves_other_cases(self):
        removed, retained, foreign = self.deletion_sources()
        status, _, body = self.web.handle_cases(self.owner, {"action": "delete", "case_id": self.case["id"]})
        self.assertEqual(status, 200)
        self.assert_case_deletion_complete(removed, retained, foreign)
        self.assertEqual(json.loads(body)["summary"]["counts"]["run_artifacts"], 1001)

    def test_case_export_keeps_all_51_owned_runs(self):
        expected = self.add_runs(51, files={"clean_output.md": "Synthetic exported content"})
        foreign = self.add_runs(1, user=self.other, case=self.other_case, prefix="foreign",
                                files={"clean_output.md": "Other account"})[0]
        result = self.web.build_case_export_bundle(self.owner, self.case)
        with zipfile.ZipFile(result["output_path"]) as archive:
            exported = {name for name in archive.namelist() if name.startswith("runs/")}
        self.assertNotIn(f"runs/{foreign.name}/clean_output.md", exported)
        self.assertEqual(exported, {f"runs/{run.name}/clean_output.md" for run in expected})
        self.assertEqual(result["manifest"]["artifacts"]["run_count"], 51)

    def test_case_export_keeps_all_201_owned_audit_records(self):
        with self.web.STORE.connect() as connection:
            connection.executemany(
                "INSERT INTO audit_logs (user_id, case_id, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                [(self.owner["id"], self.case["id"], "workflow.run", json.dumps({"marker": f"owner-{index}"}),
                  (self.base + timedelta(seconds=index)).isoformat()) for index in range(201)]
                + [(self.other["id"], self.other_case["id"], "workflow.run", json.dumps({"marker": "foreign"}),
                    self.base.isoformat())],
            )
        result = self.web.build_case_export_bundle(self.owner, self.case)
        with zipfile.ZipFile(result["output_path"]) as archive:
            audits = json.loads(archive.read("audit-log.json"))
        markers = {item["details"]["marker"] for item in audits if "marker" in item["details"]}
        self.assertNotIn("foreign", markers)
        self.assertEqual(markers, {f"owner-{index}" for index in range(201)})

    def test_case_export_keeps_all_51_case_activities_with_existing_action_scope(self):
        activities = [{"timestamp": (self.base + timedelta(seconds=index)).isoformat(),
                       "action": "workflow.run", "user_id": self.owner["id"], "case_id": self.case["id"],
                       "details": {"marker": f"owner-{index}"}} for index in range(51)]
        activities += [
            {"action": "workflow.run", "user_id": self.other["id"], "case_id": self.other_case["id"], "details": {"marker": "foreign"}},
            {"action": "auth.login", "user_id": self.owner["id"], "case_id": self.case["id"], "details": {"marker": "outside-v1-action-scope"}},
        ]
        self.web.RUN_LOG_PATH.write_text("\n".join(json.dumps(item) for item in activities) + "\n", encoding="utf-8")
        result = self.web.build_case_export_bundle(self.owner, self.case)
        with zipfile.ZipFile(result["output_path"]) as archive:
            exported = json.loads(archive.read("recent-runs.json"))
        self.assertEqual({item["details"]["marker"] for item in exported}, {f"owner-{index}" for index in range(51)})

    def test_case_usage_totals_cover_all_501_owned_runs(self):
        metadata = json.dumps({"status": "success", "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}})
        self.add_runs(501, files={"metadata.json": metadata})
        foreign = self.add_runs(1, user=self.other, case=self.other_case, prefix="foreign",
                                files={"metadata.json": metadata})[0]
        result, error = self.web.build_case_usage_payload(self.owner, self.case["id"])
        self.assertIsNone(error)
        self.assertNotIn(foreign.name, {item["run_id"] for item in result["records"]})
        self.assertEqual(len(result["records"]), 501)
        self.assertEqual(result["totals"], {"input_tokens": 501, "output_tokens": 1002,
                                           "total_tokens": 1503, "run_count": 501})

    def test_workspace_storage_summary_counts_all_1001_owned_run_files(self):
        self.add_runs(1001, files={"clean_output.md": "abc"})
        self.add_runs(1, user=self.other, case=self.other_case, prefix="foreign",
                      files={"clean_output.md": "other account bytes"})
        result = self.web.summarize_workspace_status(self.owner)
        self.assertEqual(result["counts"]["run_artifacts"], 1001)
        self.assertEqual(result["storage"]["run_artifacts_bytes"], 3003)
        self.assertEqual(result["storage"]["total_bytes"], 3003)

    def test_retention_prune_locks_all_1001_candidates_and_preserves_other_account(self):
        removed = self.add_runs(1001, files={})
        (removed[0] / "clean_output.md").write_text("Synthetic oldest source", encoding="utf-8")
        foreign = self.add_runs(1, user=self.other, case=self.other_case, prefix="foreign",
                                files={"clean_output.md": "Retained other account source"})[0]
        locked = set()
        real_locks = self.web.locked_document_runs

        @contextmanager
        def observed_locks(records):
            locked.update(Path(record["run_dir"]) for record in records)
            with real_locks(records):
                yield

        with patch.object(self.web, "locked_document_runs", observed_locks), patch.dict(
                os.environ, {"WORKBENCH_RETENTION_DAYS": "1"}):
            result = self.web.prune_workspace_retention(self.owner)
        self.assertEqual(result["pruned"]["counts"]["run_artifacts"], 1001)
        self.assertFalse(any(run.exists() for run in removed))
        self.assertTrue(foreign.is_dir())
        self.assertIsNotNone(self.web.STORE.get_run_artifact(self.other["id"], str(foreign)))
        self.assertEqual(locked, set(removed), "Every actually pruned run must have its real document lock held.")


if __name__ == "__main__":
    unittest.main()
