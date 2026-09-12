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


if __name__ == "__main__":
    unittest.main()
