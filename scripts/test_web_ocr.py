"""Isolated OCR API/lifecycle tests, with synthetic images and provider only."""
import base64
import io
import http.client
import json
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from web_browser_acceptance import synthetic_fixture
from test_workbench_ocr import sample_image


def result(response):
    return response[0], json.loads(response[2])


class WebOcrTests(unittest.TestCase):
    def setUp(self):
        self.fixture = synthetic_fixture()
        self.web, self.root = self.fixture.__enter__()
        self.addCleanup(self.fixture.__exit__, None, None, None)
        self.assertTrue(Path(self.web.STORE.db_path).is_relative_to(self.root))
        self.assertTrue(Path(self.web.STORE.upload_root).is_relative_to(self.root))
        self.assertTrue(Path(self.web._INITIAL_STORE_DB_PATH).is_relative_to(self.root))
        self.user = self.web.STORE.create_user("ocr_owner", "synthetic-password")
        self.other = self.web.STORE.create_user("ocr_other", "synthetic-password")
        self.case = self.web.STORE.create_case(self.user["id"], "Synthetic OCR")
        self.assertTrue(hasattr(self.web, "handle_ocr_preview"), "OCR routes are missing")
        self.calls = []
        def provider(raw):
            self.calls.append(raw)
            return "original draft"
        self.web.OCR_SERVICE.provider = provider
        self.payload = {"case_id": self.case["id"], "filename": "note.png", "content_base64": base64.b64encode(sample_image()).decode()}

    def draft(self):
        status, data = result(self.web.handle_ocr_preview(self.user, self.payload))
        self.assertEqual(status, 200, data)
        return data["draft"]

    def confirmation(self, draft=None):
        draft = draft or self.draft()
        return {"case_id": self.case["id"], "receipt": draft["receipt"], "image_base64": draft["image_base64"], "text": "edited final text", "confirm": True}

    def test_response_writer_handles_only_explicit_client_disconnects(self):
        from types import SimpleNamespace
        response = (200, {"Content-Type": "text/plain"}, b"synthetic response")
        for stage in ("end_headers", "body"):
            for error_type in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                with self.subTest(stage=stage, error=error_type.__name__):
                    def disconnected(*args):
                        raise error_type("synthetic disconnected client")
                    handler = SimpleNamespace(
                        close_connection=False,
                        send_response=lambda status: None,
                        send_header=lambda name, value: None,
                        end_headers=disconnected if stage == "end_headers" else lambda: None,
                        wfile=SimpleNamespace(write=disconnected if stage == "body" else lambda body: None),
                    )
                    self.web.send_response_tuple(handler, response)
                    self.assertTrue(handler.close_connection)
        for error_type in (OSError, ValueError, RuntimeError):
            with self.subTest(non_disconnect=error_type.__name__):
                def unrelated_failure(*args):
                    raise error_type("synthetic unrelated failure")
                handler = SimpleNamespace(
                    close_connection=False,
                    send_response=lambda status: None,
                    send_header=lambda name, value: None,
                    end_headers=lambda: None,
                    wfile=SimpleNamespace(write=unrelated_failure),
                )
                with self.assertRaises(error_type):
                    self.web.send_response_tuple(handler, response)
                self.assertFalse(handler.close_connection)

    def test_response_writer_preserves_successful_status_headers_and_body(self):
        from types import SimpleNamespace
        events = []
        handler = SimpleNamespace(
            close_connection=False,
            send_response=lambda status: events.append(("status", status)),
            send_header=lambda name, value: events.append((name, value)),
            end_headers=lambda: events.append(("headers", "ended")),
            wfile=SimpleNamespace(write=lambda body: events.append(("body", body))),
        )
        self.web.send_response_tuple(handler, (201, {"Content-Type": "text/plain"}, b"test"))
        self.assertEqual(events, [("status", 201), ("Content-Type", "text/plain"), ("Content-Length", "4"), ("headers", "ended"), ("body", b"test")])
        self.assertFalse(handler.close_connection)

    def test_preview_ephemeral_and_confirm_exact_image_final_text(self):
        draft = self.draft()
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.*")), [])
        self.assertEqual(list(self.web.RUN_ROOT.iterdir()), [])
        self.assertEqual(self.calls, [base64.b64decode(draft["image_base64"])])
        response = self.web.handle_ocr_confirm(self.user, self.confirmation(draft))
        status, data = result(response)
        self.assertEqual(status, 200, data)
        upload = data["upload"]
        self.assertEqual(upload["confirmed_text"], "edited final text")
        self.assertEqual(upload["purpose"], "ocr_source")
        self.assertNotIn("stored_path", upload)
        self.assertNotIn("template_ref", upload)
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), self.calls[0])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result(self.web.handle_ocr_material(self.other, upload["id"]))[0], 404)
        self.assertEqual(result(self.web.handle_ocr_material(self.user, upload["id"]))[1]["upload"], upload)
        with self.assertRaises((ValueError, PermissionError)):
            self.web.resolve_template_path(user_id=self.user["id"], template_ref=f"upload:{upload['id']}")
        with self.assertRaises((ValueError, PermissionError)):
            self.web.resolve_template_path(saved["stored_path"], user_id=self.user["id"])
        self.assertNotIn("edited final text", json.dumps(self.web.STORE.list_audit_logs(self.user["id"])))

    def test_receipt_tamper_foreign_case_expiry_and_hash(self):
        draft = self.draft()
        payload = self.confirmation(draft)
        for changes in ({"receipt": draft["receipt"] + "x"}, {"case_id": 9999}, {"image_base64": base64.b64encode(b"changed").decode()}, {"confirm": False}, {"text": " "}, {"text": "x"*50001}):
            with self.subTest(changes=list(changes)):
                self.assertGreaterEqual(result(self.web.handle_ocr_confirm(self.user, {**payload, **changes}))[0], 400)
        self.assertGreaterEqual(result(self.web.handle_ocr_confirm(self.other, payload))[0], 400)
        with patch.object(self.web.OCR_SERVICE, "clock", return_value=99999999999):
            self.assertEqual(result(self.web.handle_ocr_confirm(self.user, payload))[0], 409)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_idempotent_concurrent_confirmation_and_text_conflict(self):
        payload = self.confirmation()
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: result(self.web.handle_ocr_confirm(self.user, payload)), range(4)))
        self.assertEqual([status for status, _ in responses], [200]*4)
        self.assertEqual(len({data["upload"]["id"] for _, data in responses}), 1)
        self.assertEqual(len(self.web.STORE.list_uploads(self.user["id"])), 1)
        self.assertEqual(len(list(self.web.STORE.upload_root.rglob("*.webp"))), 1)
        self.assertEqual(result(self.web.handle_ocr_confirm(self.user, {**payload, "text": "different"}))[0], 409)

    def test_owner_checks_before_after_provider_and_safe_errors(self):
        self.assertEqual(result(self.web.handle_ocr_preview(self.other, self.payload))[0], 404)
        self.assertEqual(self.calls, [])
        def deleted(raw):
            self.web.STORE.delete_case(self.user["id"], self.case["id"])
            return "draft"
        self.web.OCR_SERVICE.provider = deleted
        self.assertEqual(result(self.web.handle_ocr_preview(self.user, self.payload))[0], 404)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_failure_no_write_and_busy_capacity(self):
        self.web.OCR_SERVICE.provider = lambda raw: (_ for _ in ()).throw(RuntimeError("private-token private-path"))
        status, data = result(self.web.handle_ocr_preview(self.user, self.payload))
        self.assertEqual(status, 502)
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        entered, release = threading.Event(), threading.Event()
        def blocked(raw):
            entered.set(); release.wait(5); return "draft"
        self.web.OCR_SERVICE.provider = blocked
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.web.handle_ocr_preview, self.user, self.payload)
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(result(self.web.handle_ocr_preview(self.user, self.payload))[0], 409)
            finally:
                release.set()
            self.assertEqual(result(future.result())[0], 200)

    def test_deletion_prevents_confirm_and_removes_text_image(self):
        payload = self.confirmation()
        status, data = result(self.web.handle_ocr_confirm(self.user, payload))
        self.assertEqual(status, 200)
        self.web.STORE.delete_case(self.user["id"], self.case["id"])
        self.assertEqual(result(self.web.handle_ocr_confirm(self.user, payload))[0], 404)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.webp")), [])

    def test_body_limit_is_checked_before_read_and_bad_json_safe(self):
        class Unreadable:
            def read(self, size):
                self.fail("Oversized body must not be read")
        from types import SimpleNamespace
        for length in (str(6*1024*1024+1), "invalid", "-1"):
            with self.subTest(length=length), self.assertRaises(self.web.OcrError):
                self.web.read_ocr_json_body(SimpleNamespace(headers={"Content-Length": length}, rfile=Unreadable()))
        for raw in (b"[]", b"null", b"\xff", b"{"):
            with self.subTest(raw=raw), self.assertRaises(self.web.OcrError):
                self.web.read_ocr_json_body(SimpleNamespace(headers={"Content-Length": str(len(raw))}, rfile=io.BytesIO(raw)))

    def test_deeply_nested_json_is_safe_invalid_request_without_provider_or_write(self):
        from types import SimpleNamespace
        raw = b'{"nested":' + b'[' * 100000 + b'0' + b']' * 100000 + b'}'
        with self.assertRaises(self.web.OcrError) as caught:
            self.web.read_ocr_json_body(SimpleNamespace(headers={"Content-Length": str(len(raw))}, rfile=io.BytesIO(raw)))
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "invalid_request")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.webp")), [])

    def test_backup_restore_preserves_typed_text_and_rejects_bad_metadata_before_delete(self):
        _, data = result(self.web.handle_ocr_confirm(self.user, self.confirmation()))
        expected = data["upload"]
        bundle = self.web.build_workspace_backup_bundle(self.user)
        backup = Path(bundle["output_path"]).read_bytes()
        with zipfile.ZipFile(io.BytesIO(backup)) as archive:
            records = json.loads(archive.read("workspace.json"))
            self.assertEqual(records["uploads"][0]["confirmed_text"], "edited final text")
            entries = {name: archive.read(name) for name in archive.namelist()}
        records["uploads"][0]["image_sha256"] = "a" * 64
        entries["workspace.json"] = json.dumps(records).encode()
        damaged = io.BytesIO()
        with zipfile.ZipFile(damaged, "w") as archive:
            for name, raw in entries.items(): archive.writestr(name, raw)
        status, _ = result(self.web.handle_workspace(self.user, {"action": "restore", "backup_base64": base64.b64encode(damaged.getvalue()).decode()}))
        self.assertEqual(status, 400)
        self.assertIsNotNone(self.web.STORE.get_upload(self.user["id"], expected["id"]))
        status, data = result(self.web.handle_workspace(self.user, {"action": "restore", "backup_base64": base64.b64encode(backup).decode()}))
        self.assertEqual(status, 200, data)
        uploads = self.web.STORE.list_uploads(self.user["id"])
        self.assertEqual(len(uploads), 1)
        self.assertEqual(uploads[0]["purpose"], "ocr_source")
        self.assertEqual(uploads[0]["confirmed_text"], "edited final text")
        self.assertEqual(uploads[0]["image_sha256"], expected["image_sha256"])
        self.assertEqual(Path(uploads[0]["stored_path"]).read_bytes(), self.calls[0])

    def test_single_case_export_includes_same_identity_text_and_image(self):
        _, data = result(self.web.handle_ocr_confirm(self.user, self.confirmation()))
        bundle = self.web.build_case_export_bundle(self.user, self.case)
        with zipfile.ZipFile(bundle["output_path"]) as archive:
            records = json.loads(archive.read("uploads.json"))
            self.assertEqual(records[0]["id"], data["upload"]["id"])
            self.assertEqual(records[0]["confirmed_text"], "edited final text")
            self.assertEqual(archive.read(records[0]["archive_path"]), self.calls[0])

    def test_restore_rejects_non_string_purpose_without_deleting_current_material(self):
        _, data = result(self.web.handle_ocr_confirm(self.user, self.confirmation()))
        bundle = self.web.build_workspace_backup_bundle(self.user)
        with zipfile.ZipFile(bundle["output_path"]) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        records = json.loads(entries["workspace.json"])
        records["uploads"][0]["purpose"] = {}
        entries["workspace.json"] = json.dumps(records).encode()
        damaged = io.BytesIO()
        with zipfile.ZipFile(damaged, "w") as archive:
            for name, raw in entries.items(): archive.writestr(name, raw)
        status, _ = result(self.web.handle_workspace(self.user, {"action": "restore", "backup_base64": base64.b64encode(damaged.getvalue()).decode()}))
        self.assertEqual(status, 400)
        self.assertIsNotNone(self.web.STORE.get_upload(self.user["id"], data["upload"]["id"]))

    def test_file_failure_rolls_back_row_and_does_not_delete_existing_collision(self):
        payload = self.confirmation()
        claims = json.loads(base64.urlsafe_b64decode(payload["receipt"].split(".")[0]))
        folder = self.web.STORE.upload_root / f"user-{self.user['id']}" / f"case-{self.case['id']}"
        folder.mkdir(parents=True)
        target = folder / f"ocr-{claims['confirmation_id']}.webp"
        target.write_bytes(b"existing")
        self.assertEqual(result(self.web.handle_ocr_confirm(self.user, payload))[0], 502)
        self.assertTrue(target.exists())
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_reset_and_prune_remove_image_and_text_together(self):
        self.web.handle_ocr_confirm(self.user, self.confirmation())
        self.web.STORE.prune_workspace_data(self.user["id"], "2999-01-01T00:00:00+00:00")
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.webp")), [])
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.web.handle_ocr_confirm(self.user, self.confirmation())
        self.web.handle_workspace(self.user, {"action": "reset", "confirm_text": "DELETE WORKSPACE"})
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.webp")), [])
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_http_authentication_routing_download_and_bad_requests(self):
        server = self.web.create_server(port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(server.shutdown)
        auth = self.web.STORE.authenticate("ocr_owner", "synthetic-password")
        cookie = "workbench_session=" + auth["token"]
        def request(method, path, body=None, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request(method, path, body=body, headers=headers or {})
                response = connection.getresponse()
                return response.status, dict(response.getheaders()), response.read()
            finally:
                connection.close()
        self.assertEqual(request("POST", "/api/ocr/preview", "{}")[0], 401)
        status, headers, body = request("POST", "/api/ocr/preview", json.dumps(self.payload), {"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        payload = self.confirmation(json.loads(body)["draft"])
        status, _, body = request("POST", "/api/ocr/confirm", json.dumps(payload), {"Cookie": cookie})
        self.assertEqual(status, 200)
        upload = json.loads(body)["upload"]
        status, _, body = request("GET", f"/api/ocr/materials/{upload['id']}", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["upload"]["confirmed_text"], "edited final text")
        status, headers, raw = request("GET", upload["download_url"], headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(raw, self.calls[0])
        self.assertEqual(request("GET", upload["download_url"])[0], 401)
        for raw in (b"[]", b"\xff", b"{"):
            status, _, body = request("POST", "/api/ocr/preview", raw, {"Cookie": cookie})
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["code"], "invalid_request")
        calls_before = len(self.calls)
        uploads_before = self.web.STORE.list_uploads(self.user["id"])
        deeply_nested = b'{"nested":' + b'[' * 100000 + b'0' + b']' * 100000 + b'}'
        for endpoint in ("preview", "confirm"):
            status, _, body = request("POST", "/api/ocr/" + endpoint, deeply_nested, {"Cookie": cookie})
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["code"], "invalid_request")
        self.assertEqual(len(self.calls), calls_before)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), uploads_before)
        for invalid_id in ("9223372036854775808", "9" * 5000):
            with self.subTest(material_id_length=len(invalid_id)):
                status, _, body = request("GET", "/api/ocr/materials/" + invalid_id, headers={"Cookie": cookie})
                self.assertEqual(status, 404)
                self.assertEqual(json.loads(body)["code"], "material_not_found")
        for endpoint in ("preview", "confirm"):
            for invalid_case_id in (9223372036854775808, 10 ** 100, 0, -1):
                with self.subTest(endpoint=endpoint, invalid_case_id=invalid_case_id):
                    invalid_payload = {**(self.payload if endpoint == "preview" else payload), "case_id": invalid_case_id}
                    status, _, body = request("POST", "/api/ocr/" + endpoint, json.dumps(invalid_payload), {"Cookie": cookie})
                    self.assertEqual(status, 404)
                    self.assertEqual(json.loads(body)["code"], "case_not_found")
        self.assertEqual(len(self.calls), calls_before)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), uploads_before)
        status, _, _ = request("POST", "/api/ocr/preview", None, {"Cookie": cookie, "Content-Length": str(6*1024*1024+1)})
        self.assertEqual(status, 413)

    def test_global_capacity_and_delete_racing_confirmation_leave_no_orphan(self):
        capacity = self.web.OCR_SERVICE.capacity
        capacity.acquire(); capacity.acquire()
        try:
            self.assertEqual(result(self.web.handle_ocr_preview(self.user, self.payload))[0], 429)
        finally:
            capacity.release(); capacity.release()
        payload = self.confirmation()
        barrier = threading.Barrier(2)
        def confirm():
            barrier.wait(); return result(self.web.handle_ocr_confirm(self.user, payload))[0]
        def delete():
            barrier.wait(); self.web.STORE.delete_case(self.user["id"], self.case["id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(confirm), pool.submit(delete)
            self.assertIn(first.result(), (200, 404)); second.result()
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.webp")), [])


if __name__ == "__main__":
    unittest.main()
