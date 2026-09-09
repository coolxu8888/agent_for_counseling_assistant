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
            case_record = store.create_case(owner["id"], "Route case")
            store.register_run_artifact(owner["id"], str(run_dir), workflow="W3", case_id=case_record["id"])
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
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)

        self.assertEqual(users_status, 200)
        self.assertEqual(usage_status, 200)
        users = json.loads(users_body.decode("utf-8"))
        usage = json.loads(usage_body.decode("utf-8"))
        self.assertEqual(users["status"], "success")
        self.assertTrue(any(item["username"] == "operator" for item in users["users"]))
        self.assertEqual(usage["scope"], "single_case")
        self.assertEqual(usage["totals"]["total_tokens"], 3)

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
