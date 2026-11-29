"""Backup completeness and failure atomicity, using temporary synthetic data only."""

import base64
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_web_release_acceptance import temp_workbench


_GUARD = SimpleNamespace(active=False, blocked=[])
_REPO = Path(__file__).resolve().parents[1]
_SYSTEM_TEMP = Path(tempfile.gettempdir()).resolve()
_PROTECTED = tuple((_REPO / item).resolve() for item in (
    "workbench-data", "agent-runs", "workbench-run-log.jsonl", "eval-results/api",
))


def _inside(path, root):
    return path == root or root in path.parents


def _isolation_audit(event, args):
    if not getattr(_GUARD, "active", False):
        return

    def reject():
        _GUARD.blocked.append(event)
        raise RuntimeError("Synthetic backup test isolation rejected an operation.")

    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen", "os.system"}:
        reject()
    if event == "sqlite3.connect" and args[0] != ":memory:":
        if not _inside(Path(args[0]).resolve(), _SYSTEM_TEMP):
            reject()
    if event == "open" and not isinstance(args[0], int):
        path = Path(os.fsdecode(args[0])).resolve()
        if path.name.lower() == ".env" or any(_inside(path, root) for root in _PROTECTED):
            reject()
        mode, flags = args[1:3]
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(
            flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        if writing and not _inside(path, _SYSTEM_TEMP):
            reject()
    if event in {"os.mkdir", "os.remove", "os.rmdir"}:
        if not _inside(Path(os.fsdecode(args[0])).resolve(), _SYSTEM_TEMP):
            reject()
    if event == "os.rename":
        if any(not _inside(Path(os.fsdecode(value)).resolve(), _SYSTEM_TEMP) for value in args[:2]):
            reject()


sys.addaudithook(_isolation_audit)


class WorkspaceBackupIntegrityTests(unittest.TestCase):
    def setUp(self):
        _GUARD.active = True
        _GUARD.blocked = []
        previous_bytecode = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        self.addCleanup(setattr, sys, "dont_write_bytecode", previous_bytecode)
        self.addCleanup(setattr, _GUARD, "active", False)
        self.enterContext(patch.dict(os.environ, {
            "WORKBENCH_USER": "synthetic.bootstrap",
            "WORKBENCH_PASSWORD": "synthetic-bootstrap-credential",
            "WORKBENCH_ADMIN_USER": "",
            "WORKBENCH_ALLOW_SIGNUP": "false",
            "WORKBENCH_SIGNUP_INVITE_CODE": "",
            "DEEPSEEK_API_KEY": "",
        }))
        self.web, self.root = self.enterContext(temp_workbench())
        self.assertTrue(_inside(Path(self.web.STORE.db_path).resolve(), _SYSTEM_TEMP))
        self.owner = self.web.STORE.create_user("synthetic.owner", "synthetic-owner-password")
        self.other = self.web.STORE.create_user("synthetic.other", "synthetic-other-password")
        self.base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.addCleanup(lambda: self.assertEqual(_GUARD.blocked, []))

    def add_runs(self, count, *, user=None, prefix="owner"):
        user = user or self.owner
        names = set()
        records = []
        for index in range(count):
            run = self.web.RUN_ROOT / f"synthetic-{prefix}-{index:04d}"
            run.mkdir(parents=True)
            (run / "clean_output.md").write_text(f"Synthetic output {index}", encoding="utf-8")
            records.append((str(run.resolve()), user["id"], "W3", "workflow.run",
                            (self.base + timedelta(seconds=index)).isoformat()))
            names.add(run.name)
        with self.web.STORE.connect() as conn:
            conn.executemany(
                "INSERT INTO run_artifacts (run_dir, user_id, workflow, source_action, created_at) VALUES (?, ?, ?, ?, ?)",
                records,
            )
        return names

    def add_audits(self, count, *, user=None, prefix="owner"):
        user = user or self.owner
        with self.web.STORE.connect() as conn:
            conn.executemany(
                "INSERT INTO audit_logs (user_id, case_id, action, details, created_at) VALUES (?, NULL, ?, ?, ?)",
                [(user["id"], "workflow.run", json.dumps({"marker": f"{prefix}-{index}"}),
                  (self.base + timedelta(seconds=index)).isoformat()) for index in range(count)],
            )

    def add_activities(self, count, *, user=None, prefix="owner", action="workflow.run"):
        user = user or self.owner
        self.web.RUN_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with self.web.RUN_LOG_PATH.open("a", encoding="utf-8") as handle:
            for index in range(count):
                handle.write(json.dumps({
                    "timestamp": (self.base + timedelta(seconds=index)).isoformat(),
                    "action": action, "user_id": user["id"], "case_id": None,
                    "details": {"marker": f"{prefix}-{index}"},
                }) + "\n")

    def read_backup(self):
        result = self.web.build_workspace_backup_bundle(self.owner)
        with zipfile.ZipFile(result["output_path"]) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            workspace = json.loads(archive.read("workspace.json"))
            self.web.validate_workspace_backup_archive(archive, manifest, workspace)
            return manifest, workspace, archive.namelist()

    def assert_export_fails_without_downloadable_bundle(self):
        with self.web.STORE.connect() as conn:
            before = conn.execute("SELECT COUNT(*) FROM run_artifacts WHERE user_id = ?", (self.owner["id"],)).fetchone()[0]
        existing_zips = set(self.web.RUN_ROOT.rglob("*.zip"))
        with self.assertRaises(ValueError):
            self.web.build_workspace_backup_bundle(self.owner)
        with self.web.STORE.connect() as conn:
            after = conn.execute("SELECT COUNT(*) FROM run_artifacts WHERE user_id = ?", (self.owner["id"],)).fetchone()[0]
        self.assertEqual(after, before, "Failed backup must not register a successful download.")
        self.assertEqual(set(self.web.RUN_ROOT.rglob("*.zip")), existing_zips,
                         "Failed backup must not leave a partial ZIP.")

    def test_backup_keeps_all_501_runs_and_excludes_other_account(self):
        expected = self.add_runs(501)
        self.add_runs(1, user=self.other, prefix="foreign")
        manifest, workspace, _ = self.read_backup()
        self.assertEqual(len(workspace["run_artifacts"]), 501)
        self.assertEqual({item["run_name"] for item in workspace["run_artifacts"]}, expected)
        self.assertEqual(manifest["version"], 1)
        self.assertEqual(manifest["counts"]["runs"], 501)

    def test_backup_keeps_all_1001_runs(self):
        expected = self.add_runs(1001)
        _, workspace, _ = self.read_backup()
        self.assertEqual(len(workspace["run_artifacts"]), 1001)
        self.assertEqual({item["run_name"] for item in workspace["run_artifacts"]}, expected)

    def test_backup_keeps_all_1001_audits_and_excludes_other_account(self):
        self.add_audits(1001)
        self.add_audits(1, user=self.other, prefix="foreign")
        manifest, workspace, _ = self.read_backup()
        self.assertEqual(len(workspace["audit_logs"]), 1001)
        self.assertEqual({item["details"]["marker"] for item in workspace["audit_logs"]},
                         {f"owner-{index}" for index in range(1001)})
        self.assertEqual(manifest["counts"]["audit_logs"], 1001)

    def test_backup_keeps_all_1001_activities_and_excludes_other_account(self):
        self.add_activities(1001)
        self.add_activities(1, user=self.other, prefix="foreign")
        manifest, workspace, _ = self.read_backup()
        self.assertEqual(len(workspace["recent_activity"]), 1001)
        self.assertEqual({item["details"]["marker"] for item in workspace["recent_activity"]},
                         {f"owner-{index}" for index in range(1001)})
        self.assertEqual(manifest["counts"]["recent_activity"], 1001)

    def test_backup_preserves_owner_activity_outside_ui_recent_action_filter(self):
        self.add_activities(1, action="workspace.export")
        _, workspace, _ = self.read_backup()
        self.assertEqual([item["action"] for item in workspace["recent_activity"]], ["workspace.export"])

    def test_missing_registered_run_directory_rejects_entire_backup(self):
        self.web.STORE.register_run_artifact(self.owner["id"], str(self.web.RUN_ROOT / "missing-run"), workflow="W3")
        self.assert_export_fails_without_downloadable_bundle()

    def test_missing_registered_upload_rejects_entire_backup(self):
        upload = self.web.STORE.store_upload(self.owner["id"], "synthetic.txt", base64.b64encode(b"source").decode("ascii"))
        Path(upload["stored_path"]).unlink()
        self.assert_export_fails_without_downloadable_bundle()

    def test_registered_business_run_with_no_remaining_source_rejects_backup(self):
        self.add_runs(1)
        (self.web.RUN_ROOT / "synthetic-owner-0000" / "clean_output.md").unlink()
        self.assert_export_fails_without_downloadable_bundle()

    def test_export_endpoint_reports_limit_failure_without_download_link(self):
        self.add_runs(1)
        with patch.dict(os.environ, {"WORKBENCH_BACKUP_MAX_ENTRIES": "2"}):
            status, _, body = self.web.handle_workspace(self.owner, {"action": "export"})
        self.assertEqual(status, 400)
        payload = json.loads(body)
        self.assertNotIn("output_path", payload)
        self.assertNotIn("download_url", payload)
        self.assertNotIn("run_dir", payload)

    def test_failed_run_without_optional_docx_is_preserved(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "metadata.json").write_text(json.dumps({"status": "api_error"}), encoding="utf-8")
        _, workspace, names = self.read_backup()
        self.assertEqual(len(workspace["run_artifacts"]), 1)
        self.assertIn("runs/synthetic-owner-0000/metadata.json", names)
        self.assertNotIn("runs/synthetic-owner-0000/output.docx", names)

    def test_previous_export_zip_is_not_recursively_archived(self):
        export = self.web.RUN_ROOT / "synthetic-prior-backup"
        export.mkdir(parents=True)
        with zipfile.ZipFile(export / "workspace-backup-prior.zip", "w") as old:
            old.writestr("synthetic-marker.txt", "previous export")
        self.web.STORE.register_run_artifact(self.owner["id"], str(export), workflow="WORKSPACE-BACKUP", source_action="workspace.export")
        _, workspace, names = self.read_backup()
        self.assertEqual([item["run_name"] for item in workspace["run_artifacts"]], [export.name])
        self.assertFalse(any(name.endswith(".zip") for name in names))

    def assert_export_limit(self, setting, limit):
        self.add_runs(1)
        with patch.dict(os.environ, {setting: str(limit)}):
            self.assert_export_fails_without_downloadable_bundle()

    def test_export_rejects_restore_entry_count_limit_without_partial_bundle(self):
        self.assert_export_limit("WORKBENCH_BACKUP_MAX_ENTRIES", 2)

    def test_export_rejects_restore_entry_size_limit_without_partial_bundle(self):
        self.assert_export_limit("WORKBENCH_BACKUP_MAX_ENTRY_BYTES", 8)

    def test_export_rejects_restore_total_size_limit_without_partial_bundle(self):
        self.assert_export_limit("WORKBENCH_BACKUP_MAX_TOTAL_BYTES", 16)

    def test_export_rejects_restore_compressed_size_limit_without_partial_bundle(self):
        self.assert_export_limit("WORKBENCH_BACKUP_MAX_COMPRESSED_BYTES", 32)

    def test_export_rejects_restore_base64_limit_without_partial_bundle(self):
        self.assert_export_limit("WORKBENCH_BACKUP_MAX_BASE64_BYTES", 32)

    def test_store_unlimited_run_enumeration_is_owner_scoped_and_ui_default_stays_100(self):
        expected = self.add_runs(101)
        self.add_runs(1, user=self.other, prefix="foreign")
        self.assertEqual(len(self.web.STORE.list_run_artifacts(self.owner["id"])), 100)
        self.assertEqual({Path(item["run_dir"]).name for item in self.web.STORE.list_run_artifacts(self.owner["id"], limit=None)}, expected)

    def test_store_unlimited_audit_enumeration_is_owner_scoped_and_ui_default_stays_50(self):
        self.add_audits(51)
        self.add_audits(1, user=self.other, prefix="foreign")
        self.assertEqual(len(self.web.STORE.list_audit_logs(self.owner["id"])), 50)
        self.assertEqual({json.loads(item["details"])["marker"] for item in self.web.STORE.list_audit_logs(self.owner["id"], limit=None)},
                         {f"owner-{index}" for index in range(51)})

    def test_unlimited_store_enumeration_keeps_case_and_owner_filters(self):
        first = self.web.STORE.create_case(self.owner["id"], "Synthetic first")
        second = self.web.STORE.create_case(self.owner["id"], "Synthetic second")
        foreign = self.web.STORE.create_case(self.other["id"], "Synthetic foreign")
        for user, case, name in ((self.owner, first, "first"), (self.owner, second, "second"),
                                 (self.other, foreign, "foreign")):
            run = self.web.RUN_ROOT / f"synthetic-case-{name}"
            run.mkdir(parents=True)
            self.web.STORE.register_run_artifact(user["id"], str(run), case_id=case["id"], workflow="W3")
            self.web.STORE.audit(user["id"], case["id"], "workflow.run", {"marker": name})
        runs = self.web.STORE.list_run_artifacts(self.owner["id"], case_id=first["id"], limit=None)
        self.assertEqual([Path(item["run_dir"]).name for item in runs], ["synthetic-case-first"])
        audits = self.web.STORE.list_audit_logs(self.owner["id"], case_id=first["id"], limit=None)
        self.assertTrue(audits)
        self.assertTrue(all(item["case_id"] == first["id"] for item in audits))
        self.assertEqual(self.web.STORE.list_run_artifacts(self.owner["id"], case_id=foreign["id"], limit=None), [])
        self.assertEqual(self.web.STORE.list_audit_logs(self.owner["id"], case_id=foreign["id"], limit=None), [])

    def test_restore_replacement_removes_all_1001_old_runs_and_keeps_other_account(self):
        old_names = self.add_runs(1001)
        foreign_name = next(iter(self.add_runs(1, user=self.other, prefix="foreign")))
        workspace = {key: [] for key in ("cases", "uploads", "audit_logs", "run_artifacts", "recent_activity")}
        archive_path = self.root / "synthetic-empty-v1.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"version": 1, "counts": {
                "cases": 0, "uploads": 0, "audit_logs": 0, "runs": 0, "recent_activity": 0,
            }}))
            archive.writestr("workspace.json", json.dumps(workspace))
        self.web.restore_workspace_backup_bundle(self.owner, archive_path)
        self.assertFalse(any((self.web.RUN_ROOT / name).exists() for name in old_names),
                         "Replacing a workspace must remove files beyond the old 1000-row page.")
        self.assertEqual(self.web.STORE.list_run_artifacts(self.owner["id"], limit=None), [])
        foreign_path = self.web.RUN_ROOT / foreign_name
        self.assertEqual((foreign_path / "clean_output.md").read_text(encoding="utf-8"), "Synthetic output 0")
        self.assertIsNotNone(self.web.STORE.get_run_artifact(self.other["id"], str(foreign_path)))

    def test_reset_removes_all_1001_runs_and_counts_all_audits_activities_without_touching_other_account(self):
        old_names = self.add_runs(1001)
        foreign_name = next(iter(self.add_runs(1, user=self.other, prefix="foreign")))
        self.add_audits(1001)
        self.add_audits(1, user=self.other, prefix="foreign")
        self.add_activities(1001)
        self.add_activities(1, user=self.other, prefix="foreign")
        result = self.web.reset_workspace_data(self.owner)
        self.assertFalse(any((self.web.RUN_ROOT / name).exists() for name in old_names),
                         "Reset must remove files beyond the old 1000-row page.")
        self.assertEqual(result["counts"]["run_artifacts"], 1001)
        self.assertEqual(result["counts"]["audit_logs"], 1001)
        self.assertEqual(result["counts"]["recent_activity"], 1001)
        foreign_path = self.web.RUN_ROOT / foreign_name
        self.assertEqual((foreign_path / "clean_output.md").read_text(encoding="utf-8"), "Synthetic output 0")
        self.assertIsNotNone(self.web.STORE.get_run_artifact(self.other["id"], str(foreign_path)))
        self.assertEqual(len(self.web.STORE.list_audit_logs(self.other["id"], limit=None)), 1)
        self.assertEqual(len(self.web.workspace_backup_activity(self.other["id"])), 1)

    def test_successful_cleaned_run_missing_clean_output_rejects_entire_backup(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "metadata.json").write_text(json.dumps({"status": "success", "safety_status": "PASS"}), encoding="utf-8")
        (run / "clean_output.md").unlink()
        self.assert_export_fails_without_downloadable_bundle()

    def test_metadata_docx_pass_without_output_docx_rejects_entire_backup(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "metadata.json").write_text(json.dumps({"status": "success", "docx_status": "PASS"}), encoding="utf-8")
        self.assert_export_fails_without_downloadable_bundle()

    def test_docx_check_pass_without_output_docx_rejects_entire_backup(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "docx_check.json").write_text(json.dumps({"status": "PASS", "output_file": str(run / "output.docx")}), encoding="utf-8")
        self.assert_export_fails_without_downloadable_bundle()

    def test_successful_raw_only_history_does_not_require_unproven_clean_or_docx(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "clean_output.md").unlink()
        (run / "raw_output.txt").write_text("Synthetic raw-only CLI output", encoding="utf-8")
        (run / "metadata.json").write_text(json.dumps({"status": "success"}), encoding="utf-8")
        _, workspace, names = self.read_backup()
        self.assertEqual(len(workspace["run_artifacts"]), 1)
        self.assertIn("runs/synthetic-owner-0000/raw_output.txt", names)
        self.assertNotIn("runs/synthetic-owner-0000/output.docx", names)

    def test_failed_docx_generation_does_not_require_optional_docx(self):
        self.add_runs(1)
        run = self.web.RUN_ROOT / "synthetic-owner-0000"
        (run / "metadata.json").write_text(json.dumps({"status": "success", "docx_status": "FAIL"}), encoding="utf-8")
        (run / "docx_check.json").write_text(json.dumps({"status": "FAIL"}), encoding="utf-8")
        _, workspace, names = self.read_backup()
        self.assertEqual(len(workspace["run_artifacts"]), 1)
        self.assertNotIn("runs/synthetic-owner-0000/output.docx", names)


if __name__ == "__main__":
    unittest.main()
