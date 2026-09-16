import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import web_workbench
from workbench_store import WorkbenchStore


class WebServiceContractTest(unittest.TestCase):
    @staticmethod
    def request(base_url, path, method="GET", payload=None, token=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        request = Request(f"{base_url}{path}", data=body, method=method)
        request.add_header("Accept", "application/json")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def test_admin_users_and_single_case_usage_routes_use_contract_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_dir = run_root / "run-W3-route"
            run_dir.mkdir(parents=True)
            (run_dir / "metadata.json").write_text(
                json.dumps(
                    {
                        "status": "success",
                        "provider": "deepseek",
                        "model": "deepseek-test",
                        "workflow": "W3",
                        "latency_seconds": 0.5,
                        "usage": {"input_tokens": 2, "output_tokens": 1, "total_tokens": 3},
                    }
                ),
                encoding="utf-8",
            )
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            owner = store.authenticate("demo", "demo123")["user"]
            admin = store.create_user("operator", "operator-pass-123", role="admin")
            case_record = store.create_case(admin["id"], "Route case")
            foreign_case = store.create_case(owner["id"], "Foreign route case")
            store.register_run_artifact(admin["id"], str(run_dir), workflow="W3", case_id=case_record["id"])
            admin_auth = store.authenticate("operator", "operator-pass-123")

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    server = web_workbench.create_server(host="127.0.0.1", port=0)
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    base_url = f"http://127.0.0.1:{server.server_address[1]}"
                    try:
                        users_status, _headers, users_body = self.request(
                            base_url, "/api/admin/users", token=admin_auth["token"]
                        )
                        usage_status, _headers, usage_body = self.request(
                            base_url,
                            f"/api/admin/cases/{case_record['id']}/usage",
                            token=admin_auth["token"],
                        )
                        foreign_status, _headers, foreign_body = self.request(
                            base_url,
                            f"/api/admin/cases/{foreign_case['id']}/usage",
                            token=admin_auth["token"],
                        )
                        recovery_status, _headers, recovery_body = self.request(
                            base_url,
                            "/api/admin/users",
                            method="POST",
                            payload={"action": "issue_recovery", "username": owner["username"]},
                            token=admin_auth["token"],
                        )
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)

        self.assertEqual(users_status, 200)
        self.assertEqual(usage_status, 200)
        self.assertEqual(foreign_status, 404)
        self.assertEqual(recovery_status, 201)
        users = json.loads(users_body.decode("utf-8"))
        usage = json.loads(usage_body.decode("utf-8"))
        self.assertEqual(users["status"], "success")
        self.assertTrue(any(item["username"] == "operator" for item in users["users"]))
        self.assertEqual(usage["scope"], "single_case")
        self.assertEqual(usage["totals"]["total_tokens"], 3)
        self.assertEqual(
            set(usage["totals"]),
            {"input_tokens", "output_tokens", "total_tokens", "run_count"},
        )
        self.assertEqual(
            json.loads(foreign_body.decode("utf-8"))["message"], "Case not found."
        )
        self.assertEqual(
            json.loads(recovery_body.decode("utf-8"))["recovery"]["username"],
            owner["username"],
        )

    def test_run_history_and_artifact_routes_use_opaque_ids_and_product_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_dir = run_root / "run-safe-route"
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("safe output", encoding="utf-8")
            (run_dir / "structured_output.json").write_text(
                '{"workflow":"W3"}', encoding="utf-8"
            )
            (run_dir / "structured_check.json").write_text(
                '{"status":"PASS"}', encoding="utf-8"
            )
            (run_dir / "metadata.json").write_text(
                '{"provider":"deepseek","usage":{"total_tokens":99}}',
                encoding="utf-8",
            )
            (run_dir / "output.docx").write_bytes(b"route-docx")
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            case_record = store.create_case(auth["user"]["id"], "Safe history")
            store.register_run_artifact(
                auth["user"]["id"], str(run_dir), workflow="W3", case_id=case_record["id"]
            )

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    server = web_workbench.create_server(host="127.0.0.1", port=0)
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    base_url = f"http://127.0.0.1:{server.server_address[1]}"
                    try:
                        list_status, _headers, list_body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"action": "list"},
                            token=auth["token"],
                        )
                        detail_status, _headers, detail_body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"action": "detail", "run_id": run_dir.name},
                            token=auth["token"],
                        )
                        file_status, file_headers, file_body = self.request(
                            base_url,
                            f"/api/runs/{run_dir.name}/artifacts/docx",
                            token=auth["token"],
                        )
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)

        listed = json.loads(list_body.decode("utf-8"))
        detail = json.loads(detail_body.decode("utf-8"))
        serialized = json.dumps({"list": listed, "detail": detail}, ensure_ascii=False)
        self.assertEqual(list_status, 200)
        self.assertEqual(detail_status, 200)
        self.assertEqual(file_status, 200)
        self.assertEqual(file_body, b"route-docx")
        self.assertEqual(file_headers["Cache-Control"], "no-store")
        self.assertEqual(listed["runs"][0]["run_id"], run_dir.name)
        self.assertEqual(detail["run_id"], run_dir.name)
        self.assertEqual(detail["clean_output"], "safe output")
        self.assertEqual(
            detail["docx"]["download_url"],
            f"/api/runs/{run_dir.name}/artifacts/docx",
        )
        for forbidden in (
            "run_dir",
            "structured_check",
            "metadata",
            "provider",
            "usage",
            str(run_dir),
        ):
            self.assertNotIn(forbidden, serialized)

    def test_cross_account_case_is_rejected_before_run_or_upload_side_effect(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_root.mkdir()
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            owner_auth = store.authenticate("demo", "demo123")
            other = store.create_user("other.user", "safe-pass-123")
            foreign_case = store.create_case(other["id"], "Foreign case")

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    with patch.object(web_workbench, "run_agent_once") as run_agent:
                        server = web_workbench.create_server(host="127.0.0.1", port=0)
                        thread = threading.Thread(target=server.serve_forever, daemon=True)
                        thread.start()
                        base_url = f"http://127.0.0.1:{server.server_address[1]}"
                        try:
                            run_status, _headers, run_body = self.request(
                                base_url,
                                "/api/run",
                                method="POST",
                                payload={
                                    "case_id": foreign_case["id"],
                                    "input": "synthetic text",
                                    "workflow": "W3",
                                },
                                token=owner_auth["token"],
                            )
                            upload_status, _headers, upload_body = self.request(
                                base_url,
                                "/api/upload",
                                method="POST",
                                payload={
                                    "case_id": foreign_case["id"],
                                    "filename": "synthetic.txt",
                                    "content_base64": "dGVzdA==",
                                },
                                token=owner_auth["token"],
                            )
                        finally:
                            server.shutdown()
                            server.server_close()
                            thread.join(timeout=5)

            owner_uploads = store.list_uploads(owner_auth["user"]["id"])

        self.assertEqual(run_status, 404)
        self.assertEqual(upload_status, 404)
        self.assertEqual(json.loads(run_body.decode("utf-8"))["message"], "Case not found.")
        self.assertEqual(json.loads(upload_body.decode("utf-8"))["message"], "Case not found.")
        self.assertEqual(owner_uploads, [])
        run_agent.assert_not_called()

    def test_continue_route_returns_only_product_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = WorkbenchStore(Path(tmp) / "workbench.sqlite3", Path(tmp) / "uploads")
            auth = store.authenticate("demo", "demo123")
            with patch.object(web_workbench, "STORE", store):
                with patch.dict(web_workbench._CONTINUATION_LAST_REQUEST, {}, clear=True):
                    with patch.object(web_workbench, "run_continuation", return_value={"completion": "候选"}):
                        server = web_workbench.create_server(host="127.0.0.1", port=0)
                        thread = threading.Thread(target=server.serve_forever, daemon=True)
                        thread.start()
                        base_url = f"http://127.0.0.1:{server.server_address[1]}"
                        try:
                            status, _headers, body = self.request(
                                base_url,
                                "/api/continue",
                                method="POST",
                                payload={"request_id": "route-1", "prefix": "当前输入"},
                                token=auth["token"],
                            )
                        finally:
                            server.shutdown()
                            server.server_close()
                            thread.join(timeout=5)

        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload, {"status": "success", "request_id": "route-1", "completion": "候选"})

    def test_document_routes_bind_opaque_run_id_and_do_not_return_run_path(self):
        class RouteDocumentModule:
            class DocumentRevisionConflict(RuntimeError):
                def __init__(self, current, attempted):
                    self.current = current
                    self.attempted = attempted

            @staticmethod
            def load_current_document(run_dir):
                path = Path(run_dir) / "current_document.json"
                return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

            @classmethod
            def save_current_document(cls, run_dir, document, *, expected_revision=None):
                current = cls.load_current_document(run_dir)
                current_revision = current.get("revision", 0) if current else 0
                if expected_revision is not None and expected_revision != current_revision:
                    raise cls.DocumentRevisionConflict(current, document)
                saved = dict(document)
                saved["revision"] = current_revision + 1
                saved["updated_at"] = "2026-09-09T00:00:00+00:00"
                (Path(run_dir) / "current_document.json").write_text(
                    json.dumps(saved, ensure_ascii=False), encoding="utf-8"
                )
                return saved

            @classmethod
            def render_current_document(cls, run_dir, *, output_path=None, template_path=None):
                current = cls.load_current_document(run_dir)
                target = Path(output_path) if output_path else Path(run_dir) / "output.docx"
                target.write_bytes(b"route-docx")
                return {"status": "PASS", "revision": current["revision"], "output_file": str(target)}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_dir = run_root / "route-document"
            run_dir.mkdir(parents=True)
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            case_record = store.create_case(auth["user"]["id"], "Route document")
            store.register_run_artifact(auth["user"]["id"], str(run_dir), workflow="W3", case_id=case_record["id"])
            document = {
                "schema": "web-workbench-document/v1",
                "document_id": run_dir.name,
                "revision": 0,
                "updated_at": "2026-09-09T00:00:00+00:00",
                "template_ref": None,
                "blocks": [{"type": "paragraph", "runs": [{"text": "路由文本", "marks": []}]}],
            }
            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    with patch.object(web_workbench, "_DOCUMENT_MODULE", RouteDocumentModule):
                        server = web_workbench.create_server(host="127.0.0.1", port=0)
                        thread = threading.Thread(target=server.serve_forever, daemon=True)
                        thread.start()
                        base_url = f"http://127.0.0.1:{server.server_address[1]}"
                        try:
                            save_status, _headers, save_body = self.request(
                                base_url,
                                "/api/documents",
                                method="POST",
                                payload={"action": "save", "run_id": run_dir.name, "document": document, "revision": 0},
                                token=auth["token"],
                            )
                            get_status, _headers, get_body = self.request(
                                base_url,
                                f"/api/documents?run_id={run_dir.name}",
                                token=auth["token"],
                            )
                            regen_status, _headers, regen_body = self.request(
                                base_url,
                                "/api/documents",
                                method="POST",
                                payload={
                                    "action": "regenerate",
                                    "run_id": run_dir.name,
                                    "revision": 1,
                                    "confirm_overwrite": True,
                                },
                                token=auth["token"],
                            )
                            download_status, download_headers, download_body = self.request(
                                base_url,
                                f"/api/documents/download?run_id={run_dir.name}",
                                token=auth["token"],
                            )
                        finally:
                            server.shutdown()
                            server.server_close()
                            thread.join(timeout=5)

        save_payload = json.loads(save_body.decode("utf-8"))
        get_payload = json.loads(get_body.decode("utf-8"))
        regen_payload = json.loads(regen_body.decode("utf-8"))
        self.assertEqual(save_status, 200)
        self.assertEqual(get_status, 200)
        self.assertEqual(regen_status, 200)
        self.assertEqual(download_status, 200)
        self.assertEqual(download_body, b"route-docx")
        self.assertEqual(save_payload["document"]["revision"], 1)
        self.assertEqual(get_payload["document"]["run_id"], run_dir.name)
        self.assertNotIn(str(run_dir), json.dumps(get_payload, ensure_ascii=False))
        self.assertEqual(regen_payload["render"]["status"], "PASS")
        self.assertIn("application/vnd.openxmlformats-officedocument.wordprocessingml.document", download_headers["Content-Type"])

    def test_export_and_upload_http_responses_use_owned_opaque_downloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_root.mkdir()
            run_log = root / "run-log.jsonl"
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            owner = auth["user"]
            case_record = store.create_case(owner["id"], "Export case", client_code="E-001")
            foreign = store.create_user("foreign.export", "foreign-pass-123")
            foreign_case = store.create_case(foreign["id"], "Foreign export")
            upload = store.store_upload(
                owner["id"],
                "template.docx",
                "ZG9jeA==",
                content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                case_id=case_record["id"],
            )

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    with patch.object(web_workbench, "RUN_LOG_PATH", run_log):
                        server = web_workbench.create_server(host="127.0.0.1", port=0)
                        thread = threading.Thread(target=server.serve_forever, daemon=True)
                        thread.start()
                        base_url = f"http://127.0.0.1:{server.server_address[1]}"
                        try:
                            uploads_status, _headers, uploads_body = self.request(
                                base_url,
                                "/api/uploads",
                                method="POST",
                                payload={"case_id": case_record["id"]},
                                token=auth["token"],
                            )
                            foreign_status, _headers, foreign_body = self.request(
                                base_url,
                                "/api/uploads",
                                method="POST",
                                payload={"case_id": foreign_case["id"]},
                                token=auth["token"],
                            )
                            upload_status, upload_headers, upload_body = self.request(
                                base_url,
                                f"/api/uploads/{upload['id']}/download",
                                token=auth["token"],
                            )
                            case_status, _headers, case_body = self.request(
                                base_url,
                                "/api/cases",
                                method="POST",
                                payload={"action": "export", "case_id": case_record["id"]},
                                token=auth["token"],
                            )
                            workspace_status, _headers, workspace_body = self.request(
                                base_url,
                                "/api/workspace",
                                method="POST",
                                payload={"action": "export"},
                                token=auth["token"],
                            )
                        finally:
                            server.shutdown()
                            server.server_close()
                            thread.join(timeout=5)

        uploads = json.loads(uploads_body.decode("utf-8"))
        foreign_payload = json.loads(foreign_body.decode("utf-8"))
        case_export = json.loads(case_body.decode("utf-8"))
        workspace_export = json.loads(workspace_body.decode("utf-8"))
        for payload in (uploads, case_export, workspace_export):
            serialized = json.dumps(payload, ensure_ascii=False)
            self.assertNotIn("stored_path", serialized)
            self.assertNotIn("output_path", serialized)
            self.assertNotIn("run_dir", serialized)
            self.assertNotIn(str(root), serialized)
        self.assertEqual(uploads_status, 200)
        self.assertEqual(uploads["uploads"][0]["id"], upload["id"])
        self.assertEqual(
            uploads["uploads"][0]["download_url"],
            f"/api/uploads/{upload['id']}/download",
        )
        self.assertEqual(foreign_status, 404)
        self.assertEqual(foreign_payload["message"], "Case not found.")
        self.assertEqual(upload_status, 200)
        self.assertEqual(upload_body, b"docx")
        self.assertEqual(upload_headers["Cache-Control"], "no-store")
        for payload, artifact_key in ((case_export, "case_export"), (workspace_export, "workspace_backup")):
            self.assertEqual(payload["status"], "success")
            self.assertRegex(payload["run_id"], r"^[A-Za-z0-9._-]+$")
            self.assertEqual(
                payload["download_url"],
                f"/api/runs/{payload['run_id']}/artifacts/{artifact_key}",
            )
            self.assertTrue(payload["filename"].endswith(".zip"))

    def test_case_export_sanitizes_client_code_and_downloads_inside_run_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_root.mkdir()
            run_log = root / "run-log.jsonl"
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            owner = auth["user"]
            case_record = store.create_case(owner["id"], "Traversal export", client_code="foo/../../../outside")

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    with patch.object(web_workbench, "RUN_LOG_PATH", run_log):
                        server = web_workbench.create_server(host="127.0.0.1", port=0)
                        thread = threading.Thread(target=server.serve_forever, daemon=True)
                        thread.start()
                        base_url = f"http://127.0.0.1:{server.server_address[1]}"
                        try:
                            export_status, _headers, export_body = self.request(
                                base_url,
                                "/api/cases",
                                method="POST",
                                payload={"action": "export", "case_id": case_record["id"]},
                                token=auth["token"],
                            )
                            self.assertEqual(export_status, 200, export_body.decode("utf-8", errors="replace"))
                            export_payload = json.loads(export_body.decode("utf-8"))
                            download_status, _download_headers, download_body = self.request(
                                base_url,
                                export_payload["download_url"],
                                token=auth["token"],
                            )
                        finally:
                            server.shutdown()
                            server.server_close()
                            thread.join(timeout=5)

            run_record = store.list_run_artifacts(owner["id"], case_id=case_record["id"])[0]
            run_dir = Path(run_record["run_dir"]).resolve()
            target = (run_dir / export_payload["filename"]).resolve()
            target_exists = target.is_file()
            target_parent = target.parent
            run_root_resolved = run_root.resolve()

        self.assertEqual(export_status, 200)
        self.assertEqual(download_status, 200)
        self.assertTrue(run_root_resolved in run_dir.parents)
        self.assertEqual(target_parent, run_dir)
        self.assertTrue(target_exists)
        self.assertTrue(download_body.startswith(b"PK"))
        self.assertNotIn("..", export_payload["filename"])
        self.assertNotIn("/", export_payload["filename"])
        self.assertNotIn("\\", export_payload["filename"])

    def test_run_detail_rejects_run_bound_to_different_owned_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_dir = run_root / "case-b-run"
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("saved output", encoding="utf-8")
            (run_dir / "structured_output.json").write_text('{"workflow":"W3"}', encoding="utf-8")
            (run_dir / "structured_check.json").write_text('{"status":"PASS"}', encoding="utf-8")
            (run_dir / "metadata.json").write_text('{"status":"success"}', encoding="utf-8")
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            owner = auth["user"]
            case_a = store.create_case(owner["id"], "Case A")
            case_b = store.create_case(owner["id"], "Case B")
            store.register_run_artifact(owner["id"], str(run_dir), workflow="W3", case_id=case_b["id"])

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    server = web_workbench.create_server(host="127.0.0.1", port=0)
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    base_url = f"http://127.0.0.1:{server.server_address[1]}"
                    try:
                        status, _headers, body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"action": "detail", "run_id": run_dir.name, "case_id": case_a["id"]},
                            token=auth["token"],
                        )
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)

        self.assertEqual(status, 404, body.decode("utf-8", errors="replace"))
        self.assertEqual(json.loads(body.decode("utf-8"))["message"], "Run not found.")

    def test_render_fill_and_draft_http_responses_accept_run_id_without_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_dir = run_root / "run-product-template"
            run_dir.mkdir(parents=True)
            (run_dir / "structured_output.json").write_text('{"workflow":"W3"}', encoding="utf-8")
            run_log = root / "run-log.jsonl"
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            case_record = store.create_case(auth["user"]["id"], "Template case")
            store.register_run_artifact(
                auth["user"]["id"], str(run_dir), workflow="W3", case_id=case_record["id"]
            )
            upload = store.store_upload(
                auth["user"]["id"], "template.docx", "ZG9jeA==", case_id=case_record["id"]
            )

            def fake_render(_data, output_path):
                Path(output_path).write_bytes(b"rendered")
                return {"status": "PASS", "secret_check": "diagnostic"}

            def fake_fill(_template, _structured, output_path, report_path, mapping_output_path=None):
                Path(output_path).write_bytes(b"filled")
                Path(report_path).write_text('{"status":"PASS","path":"private"}', encoding="utf-8")
                if mapping_output_path:
                    Path(mapping_output_path).write_text('{"mappings":[]}', encoding="utf-8")
                return {"status": "PASS", "issues": [{"path": "private"}]}

            def fake_draft(_template, _raw_input, output_path, report_path, draft_path, **_kwargs):
                Path(output_path).write_bytes(b"drafted")
                Path(report_path).write_text('{"status":"PASS","path":"private"}', encoding="utf-8")
                Path(draft_path).write_text('{"drafts":[]}', encoding="utf-8")
                return {"status": "PASS", "issues": [{"path": "private"}]}

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    with patch.object(web_workbench, "RUN_LOG_PATH", run_log):
                        with patch.object(web_workbench, "render_docx", side_effect=fake_render):
                            with patch.object(web_workbench, "fill_docx_template", side_effect=fake_fill):
                                with patch.object(
                                    web_workbench,
                                    "fill_docx_template_from_raw",
                                    side_effect=fake_draft,
                                ):
                                    server = web_workbench.create_server(host="127.0.0.1", port=0)
                                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                                    thread.start()
                                    base_url = f"http://127.0.0.1:{server.server_address[1]}"
                                    try:
                                        render_status, _headers, render_body = self.request(
                                            base_url,
                                            "/api/render-docx",
                                            method="POST",
                                            payload={"run_id": run_dir.name},
                                            token=auth["token"],
                                        )
                                        fill_status, _headers, fill_body = self.request(
                                            base_url,
                                            "/api/fill-template",
                                            method="POST",
                                            payload={
                                                "run_id": run_dir.name,
                                                "template_ref": f"upload:{upload['id']}",
                                            },
                                            token=auth["token"],
                                        )
                                        draft_status, _headers, draft_body = self.request(
                                            base_url,
                                            "/api/draft-template",
                                            method="POST",
                                            payload={
                                                "run_id": run_dir.name,
                                                "template_ref": f"upload:{upload['id']}",
                                                "raw_input": "脱敏材料",
                                            },
                                            token=auth["token"],
                                        )
                                    finally:
                                        server.shutdown()
                                        server.server_close()
                                        thread.join(timeout=5)

        render = json.loads(render_body.decode("utf-8"))
        fill = json.loads(fill_body.decode("utf-8"))
        draft = json.loads(draft_body.decode("utf-8"))
        for status, payload, artifact_key in (
            (render_status, render, "docx"),
            (fill_status, fill, "filled_template"),
            (draft_status, draft, "filled_template"),
        ):
            self.assertEqual(status, 200)
            self.assertEqual(
                set(payload), {"status", "run_id", "filename", "download_url"}
            )
            self.assertEqual(payload["run_id"], run_dir.name)
            self.assertEqual(
                payload["download_url"],
                f"/api/runs/{run_dir.name}/artifacts/{artifact_key}",
            )
            serialized = json.dumps(payload, ensure_ascii=False)
            for forbidden in ("output_path", "check_path", "report_path", "mapping_path", "draft_path", "check", "issues", str(root)):
                self.assertNotIn(forbidden, serialized)

    def test_audit_http_responses_use_product_allowlist_without_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            owner = auth["user"]
            case_record = store.create_case(owner["id"], "Audit case")
            store.audit(
                owner["id"],
                case_record["id"],
                "workflow.run",
                {
                    "workflow": "W3",
                    "status": "success",
                    "title": "Safe summary",
                    "run_dir": str(root / "private-run"),
                    "output_path": str(root / "private-run" / "output.docx"),
                    "template": str(root / "private-template.docx"),
                    "path": str(root / "private-diagnostic.json"),
                    "routing_reasons": ["private diagnostic"],
                    "nested": {"path": str(root / "nested-secret")},
                },
            )

            with patch.object(web_workbench, "STORE", store):
                server = web_workbench.create_server(host="127.0.0.1", port=0)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base_url = f"http://127.0.0.1:{server.server_address[1]}"
                try:
                    detail_status, _headers, detail_body = self.request(
                        base_url,
                        "/api/cases",
                        method="POST",
                        payload={"action": "detail", "case_id": case_record["id"]},
                        token=auth["token"],
                    )
                    audit_status, _headers, audit_body = self.request(
                        base_url,
                        "/api/audit",
                        method="POST",
                        payload={},
                        token=auth["token"],
                    )
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)

        detail = json.loads(detail_body.decode("utf-8"))
        audit = json.loads(audit_body.decode("utf-8"))
        self.assertEqual(detail_status, 200)
        self.assertEqual(audit_status, 200)
        self.assertEqual(
            detail["audit_logs"][0]["details"],
            {"workflow": "W3", "status": "success", "title": "Safe summary"},
        )
        self.assertEqual(audit["audit_logs"][0]["details"], detail["audit_logs"][0]["details"])
        for payload in (detail, audit):
            for log in payload["audit_logs"]:
                self.assertEqual(set(log), {"id", "case_id", "action", "details", "created_at"})
                self.assertIsInstance(log["details"], dict)
            serialized = json.dumps(payload["audit_logs"], ensure_ascii=False)
            for forbidden in ("run_dir", "output_path", "template", "path", "routing_reasons", "private diagnostic", str(root)):
                self.assertNotIn(forbidden, serialized)

    def test_runs_case_filter_requires_owned_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_root = root / "agent-runs"
            run_root.mkdir()
            store = WorkbenchStore(root / "workbench.sqlite3", root / "uploads")
            auth = store.authenticate("demo", "demo123")
            owner = auth["user"]
            owner_case = store.create_case(owner["id"], "Owned run case")
            foreign = store.create_user("foreign.runs", "foreign-pass-123")
            foreign_case = store.create_case(foreign["id"], "Foreign run case")
            run_dir = run_root / "owned-run"
            run_dir.mkdir()
            store.register_run_artifact(owner["id"], str(run_dir), workflow="W3", case_id=owner_case["id"])

            with patch.object(web_workbench, "STORE", store):
                with patch.object(web_workbench, "RUN_ROOT", run_root):
                    server = web_workbench.create_server(host="127.0.0.1", port=0)
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    base_url = f"http://127.0.0.1:{server.server_address[1]}"
                    try:
                        owned_status, _headers, owned_body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"case_id": owner_case["id"]},
                            token=auth["token"],
                        )
                        foreign_status, _headers, foreign_body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"case_id": foreign_case["id"]},
                            token=auth["token"],
                        )
                        missing_status, _headers, missing_body = self.request(
                            base_url,
                            "/api/runs",
                            method="POST",
                            payload={"case_id": 999999},
                            token=auth["token"],
                        )
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)

        self.assertEqual(owned_status, 200)
        self.assertEqual(json.loads(owned_body.decode("utf-8"))["runs"][0]["run_id"], "owned-run")
        for status, body in ((foreign_status, foreign_body), (missing_status, missing_body)):
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(body.decode("utf-8"))["message"], "Case not found.")


if __name__ == "__main__":
    unittest.main()
