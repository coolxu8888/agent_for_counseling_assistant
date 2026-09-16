import base64
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workbench_store import WorkbenchStore
from workbench_store import utc_now


class WorkbenchStoreTest(unittest.TestCase):
    def make_store(self, tmp):
        root = Path(tmp)
        return WorkbenchStore(root / "workbench.sqlite3", root / "uploads")

    def test_authenticate_default_user_and_session_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)

            auth = store.authenticate("demo", "demo123")
            user = store.session_user(auth["token"])

        self.assertEqual(auth["user"]["username"], "demo")
        self.assertEqual(user["username"], "demo")

    def test_create_user_supports_isolated_account_authentication(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)

            created = store.create_user("pilot.user", "safe-pass-123")
            auth = store.authenticate("pilot.user", "safe-pass-123")

        self.assertEqual(created["username"], "pilot.user")
        self.assertEqual(auth["user"]["username"], "pilot.user")

    def test_update_user_password_rotates_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            created = store.create_user("pilot.user", "safe-pass-123")

            updated = store.update_user_password(created["id"], "safe-pass-123", "safer-pass-456")
            old_auth = store.authenticate("pilot.user", "safe-pass-123")
            new_auth = store.authenticate("pilot.user", "safer-pass-456")

        self.assertEqual(updated["username"], "pilot.user")
        self.assertIsNone(old_auth)
        self.assertEqual(new_auth["user"]["username"], "pilot.user")

    def test_create_user_rejects_duplicate_username_case_insensitively(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)

            store.create_user("Pilot.User", "safe-pass-123")
            with self.assertRaisesRegex(ValueError, "already in use"):
                store.create_user("pilot.user", "another-pass-123")

    def test_configured_default_user_can_be_bootstrapped_as_admin(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"WORKBENCH_USER": "operator", "WORKBENCH_PASSWORD": "operator-pass-123", "WORKBENCH_ADMIN_USER": "operator"}, clear=False):
                store = self.make_store(tmp)
                user = store.get_user_by_username("operator")

        self.assertEqual(user["role"], "admin")

    def test_invitation_is_single_use_and_bound_to_username(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            admin = store.create_user("operator", "operator-pass-123", role="admin")

            invitation = store.create_invitation(admin["id"], "pilot.user", expires_in_hours=24)
            accepted = store.consume_invitation(invitation["invite_token"], "pilot.user")
            replay = store.consume_invitation(invitation["invite_token"], "pilot.user")
            wrong_user = store.consume_invitation(
                store.create_invitation(admin["id"], "another.user")["invite_token"],
                "pilot.user",
            )

        self.assertEqual(accepted["username"], "pilot.user")
        self.assertEqual(accepted["role"], "counselor")
        self.assertIsNone(replay)
        self.assertIsNone(wrong_user)

    def test_accept_invitation_validates_before_atomic_consumption(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            admin = store.create_user("operator", "operator-pass-123", role="admin")
            invitation = store.create_invitation(admin["id"], "pilot.user", expires_in_hours=24)

            with self.assertRaisesRegex(ValueError, "at least"):
                store.accept_invitation(
                    invitation["invite_token"], "pilot.user", "short"
                )
            created = store.accept_invitation(
                invitation["invite_token"], "pilot.user", "safe-pass-123"
            )
            replay = store.accept_invitation(
                invitation["invite_token"], "pilot.user", "another-pass-456"
            )

        self.assertEqual(created["username"], "pilot.user")
        self.assertIsNone(replay)

    def test_recovery_token_is_single_use_and_returns_target_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            admin = store.create_user("operator", "operator-pass-123", role="admin")
            target = store.create_user("pilot.user", "safe-pass-123")

            recovery = store.issue_recovery_token(admin["id"], target["id"], expires_in_hours=1)
            exchanged = store.consume_recovery_token(recovery["recovery_token"])
            replay = store.consume_recovery_token(recovery["recovery_token"])

        self.assertEqual(exchanged["user_id"], target["id"])
        self.assertEqual(exchanged["username"], "pilot.user")
        self.assertIsNone(replay)

    def test_recover_password_validates_before_atomic_consumption(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            admin = store.create_user("operator", "operator-pass-123", role="admin")
            target = store.create_user("pilot.user", "safe-pass-123")
            recovery = store.issue_recovery_token(admin["id"], target["id"], expires_in_hours=1)

            with self.assertRaisesRegex(ValueError, "at least"):
                store.recover_password(recovery["recovery_token"], "short")
            recovered = store.recover_password(
                recovery["recovery_token"], "safer-pass-456"
            )
            replay = store.recover_password(
                recovery["recovery_token"], "another-pass-789"
            )

            old_auth = store.authenticate("pilot.user", "safe-pass-123")
            new_auth = store.authenticate("pilot.user", "safer-pass-456")

        self.assertEqual(recovered["username"], "pilot.user")
        self.assertIsNone(replay)
        self.assertIsNone(old_auth)
        self.assertIsNotNone(new_auth)

    def test_list_users_exposes_only_public_account_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            store.create_user("pilot.user", "safe-pass-123")

            users = store.list_users()

        self.assertTrue(any(item["username"] == "pilot.user" for item in users))
        self.assertTrue(all("password_hash" not in item and "password_salt" not in item for item in users))

    def test_register_run_artifact_rejects_case_owned_by_another_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = self.make_store(tmp)
            owner = store.authenticate("demo", "demo123")["user"]
            other = store.create_user("other.user", "safe-pass-123")
            foreign_case = store.create_case(other["id"], "Other case")
            run_dir = root / "agent-runs" / "foreign-case"
            run_dir.mkdir(parents=True)

            with self.assertRaisesRegex(ValueError, "Case"):
                store.register_run_artifact(owner["id"], str(run_dir), workflow="W3", case_id=foreign_case["id"])

    def test_create_case_list_and_update_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]

            case_record = store.create_case(user_id, "初访个案", client_code="A001")
            updated = store.update_case(user_id, case_record["id"], notes="去识别笔记")
            cases = store.list_cases(user_id)

        self.assertEqual(updated["notes"], "去识别笔记")
        self.assertEqual(cases[0]["client_code"], "A001")

    def test_create_case_defaults_to_untitled_case_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")

            case_record = store.create_case(auth["user"]["id"], "   ")

        self.assertEqual(case_record["title"], "Untitled case")

    def test_store_upload_and_audit_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_record = store.create_case(user_id, "初访个案")

            upload = store.store_upload(
                user_id,
                "template.docx",
                base64.b64encode(b"docx").decode("ascii"),
                case_id=case_record["id"],
            )
            logs = store.list_audit_logs(user_id)

            self.assertTrue(Path(upload["stored_path"]).exists())
            self.assertEqual(upload["size_bytes"], 4)
            self.assertTrue(any(item["action"] == "file.upload" for item in logs))

    def test_workspace_summary_reports_counts_and_upload_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_record = store.create_case(user_id, "Summary Case")
            store.store_upload(user_id, "template.docx", base64.b64encode(b"docx").decode("ascii"), case_id=case_record["id"])
            run_dir = Path(tmp) / "agent-runs" / "run-1"
            run_dir.mkdir(parents=True)
            store.register_run_artifact(user_id, str(run_dir), workflow="W2", case_id=case_record["id"], source_action="workflow.run")

            summary = store.workspace_summary(user_id)

        self.assertEqual(summary["counts"]["cases"], 1)
        self.assertEqual(summary["counts"]["uploads"], 1)
        self.assertEqual(summary["counts"]["run_artifacts"], 1)
        self.assertGreaterEqual(summary["upload_bytes"], 4)

    def test_prune_workspace_data_removes_old_uploads_runs_and_audit_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_record = store.create_case(user_id, "Prune Case")
            old_upload = store.store_upload(user_id, "old.docx", base64.b64encode(b"old").decode("ascii"), case_id=case_record["id"])
            fresh_upload = store.store_upload(user_id, "new.docx", base64.b64encode(b"newer").decode("ascii"), case_id=case_record["id"])
            old_run = root / "agent-runs" / "old-run"
            new_run = root / "agent-runs" / "new-run"
            old_run.mkdir(parents=True)
            new_run.mkdir(parents=True)
            store.register_run_artifact(
                user_id,
                str(old_run),
                workflow="W1",
                case_id=case_record["id"],
                source_action="workflow.run",
                created_at=(utc_now() - timedelta(days=10)).isoformat(timespec="seconds"),
            )
            store.register_run_artifact(
                user_id,
                str(new_run),
                workflow="W2",
                case_id=case_record["id"],
                source_action="workflow.run",
                created_at=utc_now().isoformat(timespec="seconds"),
            )
            store.import_audit_log(
                user_id,
                case_record["id"],
                "workflow.run",
                {"workflow": "W1"},
                created_at=(utc_now() - timedelta(days=10)).isoformat(timespec="seconds"),
            )
            store.import_audit_log(
                user_id,
                case_record["id"],
                "workflow.run",
                {"workflow": "W2"},
                created_at=utc_now().isoformat(timespec="seconds"),
            )
            with store.connect() as conn:
                old_created = (utc_now() - timedelta(days=10)).isoformat(timespec="seconds")
                conn.execute("UPDATE uploads SET created_at = ? WHERE id = ?", (old_created, old_upload["id"]))
                conn.execute("UPDATE uploads SET created_at = ? WHERE id = ?", (utc_now().isoformat(timespec="seconds"), fresh_upload["id"]))

            pruned = store.prune_workspace_data(user_id, utc_now() - timedelta(days=5))
            old_upload_exists = Path(old_upload["stored_path"]).exists()
            fresh_upload_exists = Path(fresh_upload["stored_path"]).exists()
            old_run_exists = old_run.exists()
            new_run_exists = new_run.exists()

        self.assertEqual(pruned["counts"]["uploads"], 1)
        self.assertEqual(pruned["counts"]["run_artifacts"], 1)
        self.assertEqual(pruned["counts"]["audit_logs"], 1)
        self.assertFalse(old_upload_exists)
        self.assertTrue(fresh_upload_exists)
        self.assertFalse(old_run_exists)
        self.assertTrue(new_run_exists)

    def test_register_run_artifact_tracks_owner_and_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_record = store.create_case(user_id, "Run Case")
            run_dir = Path(tmp) / "agent-runs" / "run-1"
            run_dir.mkdir(parents=True)

            store.register_run_artifact(
                user_id,
                str(run_dir),
                workflow="W3",
                case_id=case_record["id"],
                source_action="workflow.run",
            )
            record = store.get_run_artifact(user_id, str(run_dir))

        self.assertEqual(record["workflow"], "W3")
        self.assertEqual(record["case_id"], case_record["id"])
        self.assertEqual(record["source_action"], "workflow.run")

    def test_list_run_artifacts_returns_case_scoped_runs_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_a = store.create_case(user_id, "Case A")
            case_b = store.create_case(user_id, "Case B")
            run_root = Path(tmp) / "agent-runs"
            run_one = run_root / "run-1"
            run_two = run_root / "run-2"
            run_three = run_root / "run-3"
            run_one.mkdir(parents=True)
            run_two.mkdir(parents=True)
            run_three.mkdir(parents=True)

            store.register_run_artifact(user_id, str(run_one), workflow="W1", case_id=case_a["id"], source_action="workflow.run")
            store.register_run_artifact(user_id, str(run_two), workflow="W3", case_id=case_a["id"], source_action="template.draft")
            store.register_run_artifact(user_id, str(run_three), workflow="W2", case_id=case_b["id"], source_action="workflow.run")

            case_a_runs = store.list_run_artifacts(user_id, case_id=case_a["id"])
            all_runs = store.list_run_artifacts(user_id)

        self.assertEqual([item["run_dir"] for item in case_a_runs], [str(run_two.resolve()), str(run_one.resolve())])
        self.assertEqual(case_a_runs[0]["workflow"], "W3")
        self.assertEqual(len(all_runs), 3)

    def test_import_helpers_and_clear_workspace_preserve_metadata_then_remove_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]

            imported_case = store.import_case(
                user_id,
                "Imported Case",
                client_code="RESTORE-001",
                notes="restored notes",
                created_at="2026-06-01T10:00:00+00:00",
                updated_at="2026-06-02T11:00:00+00:00",
            )
            upload_path = Path(tmp) / "uploads" / "user-1" / "case-1" / "restored-template.docx"
            upload_path.parent.mkdir(parents=True, exist_ok=True)
            upload_path.write_bytes(b"docx")
            imported_upload = store.import_upload_record(
                user_id,
                imported_case["id"],
                "template.docx",
                str(upload_path),
                content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                size_bytes=4,
                created_at="2026-06-03T12:00:00+00:00",
            )
            store.import_audit_log(
                user_id,
                imported_case["id"],
                "workspace.restore",
                {"source": "backup"},
                created_at="2026-06-04T13:00:00+00:00",
            )
            run_dir = Path(tmp) / "agent-runs" / "restore-run"
            run_dir.mkdir(parents=True)
            store.register_run_artifact(
                user_id,
                str(run_dir),
                workflow="W2",
                case_id=imported_case["id"],
                source_action="workspace.restore",
                created_at="2026-06-05T14:00:00+00:00",
            )

            self.assertEqual(imported_case["created_at"], "2026-06-01T10:00:00+00:00")
            self.assertEqual(imported_case["updated_at"], "2026-06-02T11:00:00+00:00")
            self.assertEqual(imported_upload["created_at"], "2026-06-03T12:00:00+00:00")
            self.assertEqual(store.list_audit_logs(user_id)[0]["created_at"], "2026-06-04T13:00:00+00:00")
            self.assertEqual(store.list_run_artifacts(user_id)[0]["created_at"], "2026-06-05T14:00:00+00:00")

            store.clear_workspace(user_id)

            self.assertEqual(store.list_cases(user_id), [])
            self.assertEqual(store.list_uploads(user_id), [])
            self.assertEqual(store.list_audit_logs(user_id), [])
            self.assertEqual(store.list_run_artifacts(user_id), [])

    def test_delete_case_removes_case_scoped_records_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = self.make_store(tmp)
            auth = store.authenticate("demo", "demo123")
            user_id = auth["user"]["id"]
            case_record = store.create_case(user_id, "Delete Me", client_code="DEL-001", notes="remove")
            other_case = store.create_case(user_id, "Keep Me", client_code="KEEP-001", notes="stay")

            upload = store.store_upload(
                user_id,
                "template.docx",
                base64.b64encode(b"docx").decode("ascii"),
                case_id=case_record["id"],
            )
            other_upload = store.store_upload(
                user_id,
                "keep.docx",
                base64.b64encode(b"keep").decode("ascii"),
                case_id=other_case["id"],
            )
            store.audit(user_id, case_record["id"], "workflow.run", {"workflow": "W2"})
            store.audit(user_id, other_case["id"], "workflow.run", {"workflow": "W1"})

            run_root = root / "agent-runs"
            delete_run = run_root / "delete-run"
            keep_run = run_root / "keep-run"
            delete_run.mkdir(parents=True)
            keep_run.mkdir(parents=True)
            (delete_run / "clean_output.md").write_text("delete", encoding="utf-8")
            (keep_run / "clean_output.md").write_text("keep", encoding="utf-8")
            store.register_run_artifact(user_id, str(delete_run), workflow="W2", case_id=case_record["id"], source_action="workflow.run")
            store.register_run_artifact(user_id, str(keep_run), workflow="W1", case_id=other_case["id"], source_action="workflow.run")

            deleted = store.delete_case(user_id, case_record["id"])

            self.assertEqual(deleted["case"]["title"], "Delete Me")
            self.assertEqual(deleted["counts"]["uploads"], 1)
            self.assertEqual(deleted["counts"]["run_artifacts"], 1)
            self.assertEqual(deleted["counts"]["audit_logs"], 3)
            self.assertFalse(Path(upload["stored_path"]).exists())
            self.assertTrue(Path(other_upload["stored_path"]).exists())
            self.assertFalse(store.get_case(user_id, case_record["id"]))
            self.assertIsNotNone(store.get_case(user_id, other_case["id"]))
            self.assertEqual(store.list_uploads(user_id, case_id=case_record["id"]), [])
            self.assertEqual(len(store.list_run_artifacts(user_id, case_id=case_record["id"])), 0)
            self.assertEqual(len(store.list_audit_logs(user_id, case_id=case_record["id"])), 0)
            self.assertEqual(len(store.list_run_artifacts(user_id, case_id=other_case["id"])), 1)


if __name__ == "__main__":
    unittest.main()
