"""Isolated document-import service and route tests; synthetic files only."""
import base64
import hashlib
import json
import unittest
import zipfile
import threading
import http.client
import io
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from test_workbench_document_parser import synthetic_pdf
from web_browser_acceptance import synthetic_fixture


def encoded(raw):
    return base64.b64encode(raw).decode("ascii")


def unpack(response):
    return response[0], json.loads(response[2])


class DocumentImportWebTests(unittest.TestCase):
    def setUp(self):
        self.fixture = synthetic_fixture()
        self.web, self.root = self.fixture.__enter__()
        self.addCleanup(self.fixture.__exit__, None, None, None)
        self.assertTrue(Path(self.web._INITIAL_STORE_DB_PATH).is_relative_to(self.root))
        self.assertTrue(Path(self.web.STORE.db_path).is_relative_to(self.root))
        self.assertTrue(Path(self.web.STORE.upload_root).is_relative_to(self.root))
        self.user = self.web.STORE.create_user("doc_owner", "synthetic-password")
        self.other = self.web.STORE.create_user("doc_other", "synthetic-password")
        self.case = self.web.STORE.create_case(self.user["id"], "Synthetic document")
        self.raw = synthetic_pdf([{"text": "First consultation"}])
        self.payload = {"case_id": self.case["id"], "filename": "notes.pdf", "content_base64": encoded(self.raw)}

    def confirmation(self, raw=None):
        raw = raw or self.raw
        draft = unpack(self.web.handle_document_import_preview(self.user, {**self.payload, "content_base64": encoded(raw)}))[1]["draft"]
        return {"case_id": self.case["id"], "receipt": draft["receipt"], "content_base64": encoded(raw),
                "confirm": True, "pages": [{"page_number": page["page_number"], "text": "Reviewed"}
                                          for page in draft["pages"]]}

    def test_blank_page_whitespace_cannot_bypass_saved_text_budget(self):
        confirmation = self.confirmation(synthetic_pdf([{"text": "Native"}, {}]))
        confirmation["pages"][1]["text"] = " " * 50001
        status, body = unpack(self.web.handle_document_import_confirm(self.user, confirmation))
        self.assertEqual(status, 400, body)
        self.assertEqual(body["code"], "text_invalid")
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_attachment_replay_revisions_and_manual_review_are_distinct(self):
        confirmation = self.confirmation()
        attachment = {key: value for key, value in confirmation.items() if key != "confirm"}
        attachment["use_for_analysis"] = True
        def forbidden(*args):
            raise AssertionError("Saving an attachment cannot parse or call OCR")
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "preparer", forbidden), patch.object(self.web.OCR_SERVICE, "provider", forbidden):
            status, body = unpack(self.web.handle_document_import_attach(self.user, attachment))
            self.assertEqual(status, 200, body)
            first = body["upload"]
            self.assertEqual(first["purpose"], "document_source")
            self.assertEqual(first["confirmed_text"], "【第 1 页】\nReviewed")
            self.assertEqual(first["source_manifest"]["review_status"], "unreviewed")
            with ThreadPoolExecutor(max_workers=3) as pool:
                replays = list(pool.map(lambda _: unpack(self.web.handle_document_import_attach(self.user, attachment)), range(3)))
            self.assertEqual([status for status, _ in replays], [200] * 3)
            self.assertEqual([body["upload"] for _, body in replays], [first] * 3)
            revised = {**attachment, "pages": [{"page_number": 1, "text": "Revised draft"}]}
            status, body = unpack(self.web.handle_document_import_attach(self.user, revised))
            self.assertEqual(status, 200, body)
            self.assertNotEqual(body["upload"]["id"], first["id"])
            self.assertEqual(body["upload"]["source_manifest"]["review_status"], "unreviewed")
            reviewed = unpack(self.web.handle_document_import_confirm(self.user, confirmation))[1]["upload"]
            self.assertNotEqual(reviewed["id"], first["id"])
            self.assertEqual(reviewed["source_manifest"]["review_status"], "reviewed")
            self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, confirmation))[1]["upload"], reviewed)
        saved = self.web.STORE.get_upload(self.user["id"], first["id"])
        self.assertEqual(saved["confirmed_text"], first["confirmed_text"])
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), self.raw)
        self.assertEqual(len(self.web.STORE.list_uploads(self.user["id"])), 3)

    def test_attachment_requires_intent_and_preserves_receipt_and_scan_guards(self):
        confirmation = self.confirmation()
        attachment = {key: value for key, value in confirmation.items() if key != "confirm"}
        attachment["use_for_analysis"] = True
        for delta, expected in [({"use_for_analysis": False, "confirm": True}, "analysis_attachment_required"),
                                ({"receipt": attachment["receipt"] + "x"}, "receipt_invalid"),
                                ({"content_base64": encoded(b"%PDF-other")}, "document_conflict"),
                                ({"pages": [{"page_number": 2, "text": "Draft"}]}, "pages_invalid"),
                                ({"pages": [{"page_number": 1, "text": " " * 50001}]}, "text_invalid")]:
            with self.subTest(expected=expected):
                status, body = unpack(self.web.handle_document_import_attach(self.user, {**attachment, **delta}))
                self.assertGreaterEqual(status, 400)
                self.assertEqual(body["code"], expected)
        self.assertEqual(unpack(self.web.handle_document_import_attach(self.other, attachment))[0], 404)
        other_case = self.web.STORE.create_case(self.other["id"], "Other document")
        self.assertEqual(unpack(self.web.handle_document_import_attach(self.other, {**attachment, "case_id": other_case["id"]}))[1]["code"], "receipt_invalid")
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "clock", return_value=99999999999):
            self.assertEqual(unpack(self.web.handle_document_import_attach(self.user, attachment))[1]["code"], "receipt_invalid")
        with patch("workbench_store.os.fsync", side_effect=OSError("synthetic fsync failure")):
            status, body = unpack(self.web.handle_document_import_attach(self.user, attachment))
        self.assertEqual((status, body["code"]), (502, "save_failed"))
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.pdf")), [])
        raw = synthetic_pdf([{"image": True}, {"image": True}])
        draft = unpack(self.web.handle_document_import_preview(self.user, {**self.payload, "content_base64": encoded(raw)}))[1]["draft"]
        scanned = {**attachment, "receipt": draft["receipt"], "content_base64": encoded(raw),
                   "pages": [{"page_number": 1, "text": "Scan one"}, {"page_number": 2, "text": "Scan two"}]}
        self.assertEqual(unpack(self.web.handle_document_import_attach(self.user, scanned))[1]["code"], "receipt_invalid")
        self.web.OCR_SERVICE.provider = lambda image: "Synthetic recognition"
        for index, page in enumerate(draft["pages"]):
            result = unpack(self.web.handle_document_import_recognize_page(self.user, {
                "case_id": self.case["id"], "receipt": draft["receipt"], "page_number": page["page_number"],
                "image_base64": page["image_base64"]}))[1]["page"]
            scanned["pages"][index]["ocr_receipt"] = result["ocr_receipt"]
        swapped = {**scanned, "pages": [{**scanned["pages"][0], "ocr_receipt": scanned["pages"][1]["ocr_receipt"]}, scanned["pages"][1]]}
        self.assertEqual(unpack(self.web.handle_document_import_attach(self.user, swapped))[1]["code"], "receipt_invalid")
        status, body = unpack(self.web.handle_document_import_attach(self.user, {**scanned, "confirm": True}))
        self.assertEqual(status, 200, body)
        self.assertEqual(body["upload"]["source_manifest"]["review_status"], "unreviewed")
        self.assertEqual([page["method"] for page in body["upload"]["source_manifest"]["pages"]], ["ocr", "ocr"])

    def test_attachment_review_status_survives_backup_and_legacy_defaults_reviewed(self):
        confirmation = self.confirmation()
        attachment = {key: value for key, value in confirmation.items() if key != "confirm"}
        status, body = unpack(self.web.handle_document_import_attach(self.user, {**attachment, "use_for_analysis": True}))
        self.assertEqual(status, 200, body)
        upload = body["upload"]
        original = self.web.STORE.get_upload(self.user["id"], upload["id"])
        manifest = json.loads(original["source_manifest"])
        legacy_manifest = {key: value for key, value in manifest.items() if key != "review_status"}
        legacy = {**original, "source_manifest": json.dumps(legacy_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))}
        self.web.validate_backup_document_source(legacy, self.raw)
        self.assertEqual(self.web.serialize_document_upload(legacy)["source_manifest"]["review_status"], "reviewed")
        for value in (None, "automatic", [], True):
            invalid = {**manifest, "review_status": value}
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.web.validate_backup_document_source({**original, "source_manifest": json.dumps(invalid, ensure_ascii=False, sort_keys=True, separators=(",", ":"))}, self.raw)
        self.web.build_workspace_backup_bundle(self.user)
        backup = next(self.web.RUN_ROOT.rglob("workspace-backup-*.zip"))
        outside_run = self.root / "attachment-restore-input.zip"
        outside_run.write_bytes(backup.read_bytes())
        self.web.restore_workspace_backup_bundle(self.user, outside_run)
        restored = self.web.STORE.list_uploads(self.user["id"])
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["source_manifest"], original["source_manifest"])
        status, body = unpack(self.web.handle_document_import_material(self.user, restored[0]["id"]))
        self.assertEqual(status, 200, body)
        self.assertEqual(body["upload"]["source_manifest"]["review_status"], "unreviewed")
        self.assertEqual(body["pages"][0]["text"], "Reviewed")

    def test_native_word_attachment_keeps_original_without_claiming_review(self):
        source = io.BytesIO()
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("word/document.xml", "<document>Synthetic Word</document>")
        raw = source.getvalue()
        prepared = self.web.DOCUMENT_IMPORT_SERVICE.preparer(self.raw, "notes.pdf")
        prepared.update(filename="notes.docx", content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        size_bytes=len(raw), source_sha256=hashlib.sha256(raw).hexdigest())
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "preparer", return_value=prepared):
            draft = unpack(self.web.handle_document_import_preview(self.user, {
                **self.payload, "filename": "notes.docx", "content_base64": encoded(raw)}))[1]["draft"]
        status, body = unpack(self.web.handle_document_import_attach(self.user, {
            "case_id": self.case["id"], "receipt": draft["receipt"], "content_base64": encoded(raw),
            "use_for_analysis": True, "pages": [{"page_number": 1, "text": "Word parsed text"}]}))
        self.assertEqual(status, 200, body)
        upload = body["upload"]
        self.assertEqual(upload["source_manifest"]["review_status"], "unreviewed")
        self.assertEqual(upload["source_manifest"]["pages"][0]["method"], "native")
        self.assertEqual(len(upload["source_manifest"]["warnings"]), 1)
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), raw)
        self.web.validate_backup_document_source(saved, raw)

    def test_duplicate_content_length_is_rejected_before_reading(self):
        headers = Message()
        headers.add_header("Content-Length", "2")
        headers.add_header("Content-Length", "3")
        stream = io.BytesIO(b"{}")
        with self.assertRaises(self.web.OcrError) as caught:
            self.web.read_ocr_json_body(SimpleNamespace(headers=headers, rfile=stream), 12 * 1024 * 1024)
        self.assertEqual(caught.exception.code, "invalid_request")
        self.assertEqual(stream.tell(), 0)

    def test_parallel_confirmation_is_idempotent_without_reparsing(self):
        confirmation = self.confirmation()
        def forbidden(*args):
            raise AssertionError("Confirmation must not parse or call the provider")
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "preparer", forbidden), patch.object(self.web.OCR_SERVICE, "provider", forbidden):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: unpack(self.web.handle_document_import_confirm(self.user, confirmation)), range(4)))
        self.assertEqual([status for status, _ in results], [200] * 4)
        self.assertEqual(len({body["upload"]["id"] for _, body in results}), 1)
        self.assertEqual(len(self.web.STORE.list_uploads(self.user["id"])), 1)
        self.assertEqual(len(list(self.web.STORE.upload_root.rglob("*.pdf"))), 1)

    def test_save_failure_rolls_back_own_file_and_preserves_existing_collision(self):
        confirmation = self.confirmation()
        with patch("workbench_store.os.fsync", side_effect=OSError("synthetic fsync failure")):
            status, body = unpack(self.web.handle_document_import_confirm(self.user, confirmation))
        self.assertEqual((status, body["code"]), (502, "save_failed"))
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.pdf")), [])
        claims = json.loads(base64.urlsafe_b64decode(confirmation["receipt"].split(".")[0]))
        folder = self.web.STORE.upload_root / f"user-{self.user['id']}" / f"case-{self.case['id']}"
        target = folder / f"document-{claims['confirmation_id']}.pdf"
        target.write_bytes(b"existing unrelated collision")
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, confirmation))[0], 502)
        self.assertEqual(target.read_bytes(), b"existing unrelated collision")
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_case_deleted_during_preparation_or_provider_cannot_leave_material(self):
        service = self.web.DOCUMENT_IMPORT_SERVICE
        original = service.preparer
        def delete_after_prepare(raw, filename):
            result = original(raw, filename)
            self.web.STORE.delete_case(self.user["id"], self.case["id"])
            return result
        with patch.object(service, "preparer", delete_after_prepare):
            self.assertEqual(unpack(self.web.handle_document_import_preview(self.user, self.payload))[0], 404)
        self.case = self.web.STORE.create_case(self.user["id"], "Delete during OCR")
        raw = synthetic_pdf([{"image": True}])
        payload = {**self.payload, "case_id": self.case["id"], "content_base64": encoded(raw)}
        draft = unpack(self.web.handle_document_import_preview(self.user, payload))[1]["draft"]
        def delete_after_ocr(image):
            self.web.STORE.delete_case(self.user["id"], self.case["id"])
            return "draft"
        self.web.OCR_SERVICE.provider = delete_after_ocr
        response = self.web.handle_document_import_recognize_page(self.user, {
            "case_id": self.case["id"], "receipt": draft["receipt"], "page_number": 1,
            "image_base64": draft["pages"][0]["image_base64"]})
        self.assertEqual(unpack(response)[0], 404)
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertEqual(list(self.web.STORE.upload_root.rglob("*.pdf")), [])

    def test_missing_reopen_parser_keeps_download_and_saved_text(self):
        upload = unpack(self.web.handle_document_import_confirm(self.user, self.confirmation()))[1]["upload"]
        failure = self.web.DocumentError("document_parser_unavailable", "Synthetic unavailable parser", 503)
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "preparer", side_effect=failure):
            status, body = unpack(self.web.handle_document_import_material(self.user, upload["id"]))
        self.assertEqual((status, body["code"]), (503, "document_parser_unavailable"))
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        self.assertEqual(saved["confirmed_text"], "【第 1 页】\nReviewed")
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), self.raw)

    def test_backup_document_metadata_tampering_is_rejected_without_conversion(self):
        upload = unpack(self.web.handle_document_import_confirm(self.user, self.confirmation()))[1]["upload"]
        original = self.web.STORE.get_upload(self.user["id"], upload["id"])
        invalid = [{"source_sha256": "a" * 64}, {"content_type": "image/webp"},
                   {"confirmation_id": "bad"}, {"image_sha256": "a" * 64},
                   {"confirmed_text": "not the saved page text"}]
        for field, value in (("page_number", True), ("page_number", 2), ("method", "ocr_required"),
                             ("method", []), ("text", None)):
            manifest = json.loads(original["source_manifest"])
            manifest["pages"][0][field] = value
            invalid.append({"source_manifest": json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))})
        def forbidden(*args):
            raise AssertionError("Restore validation cannot run conversion or OCR")
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "preparer", forbidden), patch.object(self.web.OCR_SERVICE, "provider", forbidden):
            self.web.validate_backup_document_source(original, self.raw)
            for delta in invalid:
                with self.subTest(delta=delta), self.assertRaises(ValueError):
                    self.web.validate_backup_document_source({**original, **delta}, self.raw)
        self.assertEqual(Path(original["stored_path"]).read_bytes(), self.raw)

    def test_native_preview_is_ephemeral_and_confirm_keeps_exact_source_and_page_text(self):
        self.assertTrue(hasattr(self.web, "handle_document_import_preview"), "Document preview route is missing")
        calls = []
        self.web.OCR_SERVICE.provider = lambda raw: calls.append(raw) or "unwanted OCR"
        status, body = unpack(self.web.handle_document_import_preview(self.user, self.payload))
        self.assertEqual(status, 200, body)
        draft = body["draft"]
        self.assertEqual(draft["pages"][0]["text"], "First consultation")
        self.assertFalse(draft["pages"][0]["requires_ocr"])
        self.assertEqual(calls, [])
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        confirmed = {"case_id": self.case["id"], "receipt": draft["receipt"],
                     "content_base64": encoded(self.raw), "confirm": True,
                     "pages": [{"page_number": 1, "text": "Human-corrected text"}]}
        status, body = unpack(self.web.handle_document_import_confirm(self.user, confirmed))
        self.assertEqual(status, 200, body)
        upload = body["upload"]
        self.assertEqual(upload["confirmed_text"], "【第 1 页】\nHuman-corrected text")
        self.assertEqual(upload["purpose"], "document_source")
        self.assertEqual(upload["source_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(upload["source_manifest"]["pages"], [{"page_number": 1, "method": "native", "text": "Human-corrected text"}])
        self.assertNotIn("template_ref", upload)
        self.assertNotIn("stored_path", upload)
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), self.raw)
        self.assertEqual(calls, [])

    def test_scanned_page_requires_explicit_recognition_and_reopen_uses_saved_text(self):
        raw = synthetic_pdf([{"text": "Native"}, {"image": True}])
        payload = {"case_id": self.case["id"], "filename": "mixed.pdf", "content_base64": encoded(raw)}
        calls = []
        self.web.OCR_SERVICE.provider = lambda image: calls.append(image) or "machine draft"
        status, body = unpack(self.web.handle_document_import_preview(self.user, payload))
        self.assertEqual(status, 200, body)
        draft = body["draft"]
        self.assertEqual([page["requires_ocr"] for page in draft["pages"]], [False, True])
        self.assertEqual(calls, [])
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"],
                   "content_base64": encoded(raw), "confirm": True,
                   "pages": [{"page_number": 1, "text": "Edited native"},
                             {"page_number": 2, "text": "Edited scan"}]}
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, confirm))[0], 409)
        recognition = {"case_id": self.case["id"], "receipt": draft["receipt"], "page_number": 2,
                       "image_base64": draft["pages"][1]["image_base64"]}
        status, body = unpack(self.web.handle_document_import_recognize_page(self.user, recognition))
        self.assertEqual(status, 200, body)
        self.assertEqual(body["page"]["text"], "machine draft")
        self.assertEqual(len(calls), 1)
        confirm["pages"][1]["ocr_receipt"] = body["page"]["ocr_receipt"]
        status, body = unpack(self.web.handle_document_import_confirm(self.user, confirm))
        self.assertEqual(status, 200, body)
        upload = body["upload"]
        self.assertEqual(upload["confirmed_text"], "【第 1 页】\nEdited native\n\n【第 2 页】\nEdited scan")
        self.assertEqual([page["method"] for page in upload["source_manifest"]["pages"]], ["native", "ocr"])
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["upload"], upload)
        changed = {**confirm, "pages": [confirm["pages"][0], {**confirm["pages"][1], "text": "Different"}]}
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, changed))[1]["code"], "confirmation_conflict")
        status, body = unpack(self.web.handle_document_import_material(self.user, upload["id"]))
        self.assertEqual(status, 200, body)
        self.assertEqual([page["saved_text"] for page in body["pages"]], ["Edited native", "Edited scan"])
        self.assertEqual([page["saved_method"] for page in body["pages"]], ["native", "ocr"])
        self.assertEqual([page["text"] for page in body["pages"]], ["Edited native", "Edited scan"])
        self.assertEqual([page["method"] for page in body["pages"]], ["native", "ocr"])
        self.assertEqual([page["requires_ocr"] for page in body["pages"]], [False, False])
        self.assertEqual(len(calls), 1)
        self.assertEqual(unpack(self.web.handle_document_import_material(self.other, upload["id"]))[0], 404)

    def test_document_material_is_never_a_template(self):
        draft = unpack(self.web.handle_document_import_preview(self.user, self.payload))[1]["draft"]
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"],
                   "content_base64": encoded(self.raw), "confirm": True,
                   "pages": [{"page_number": 1, "text": "text"}]}
        upload = unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["upload"]
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        with self.assertRaises(ValueError):
            self.web.resolve_template_path(user_id=self.user["id"], template_ref=f"upload:{upload['id']}")
        with self.assertRaises(ValueError):
            self.web.resolve_template_path(saved["stored_path"], user_id=self.user["id"])

    def test_backup_restore_preserves_document_and_rejects_manifest_tampering(self):
        draft = unpack(self.web.handle_document_import_preview(self.user, self.payload))[1]["draft"]
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"],
                   "content_base64": encoded(self.raw), "confirm": True,
                   "pages": [{"page_number": 1, "text": "Saved correction"}]}
        upload = unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["upload"]
        self.web.build_workspace_backup_bundle(self.user)
        backup = next(self.web.RUN_ROOT.rglob("workspace-backup-*.zip"))
        with zipfile.ZipFile(backup) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            workspace = json.loads(archive.read("workspace.json"))
            self.assertEqual(workspace["uploads"][0]["source_sha256"], hashlib.sha256(self.raw).hexdigest())
            self.assertEqual(workspace["uploads"][0]["source_manifest"],
                             json.dumps(upload["source_manifest"], ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            self.web.validate_workspace_backup_archive(archive, manifest, workspace)
            workspace["uploads"][0]["source_manifest"] = json.dumps({"schema": "document-source/v1", "pages": [], "warnings": []})
            with self.assertRaises(ValueError):
                self.web.validate_workspace_backup_archive(archive, manifest, workspace)
        outside_run = self.root / "restore-input.zip"
        outside_run.write_bytes(backup.read_bytes())
        self.web.restore_workspace_backup_bundle(self.user, outside_run)
        restored = self.web.STORE.list_uploads(self.user["id"])
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["confirmed_text"], upload["confirmed_text"])
        self.assertEqual(restored[0]["source_sha256"], upload["source_sha256"])
        self.assertEqual(Path(restored[0]["stored_path"]).read_bytes(), self.raw)

    def test_receipt_source_page_owner_and_expiry_are_enforced(self):
        draft = unpack(self.web.handle_document_import_preview(self.user, self.payload))[1]["draft"]
        original = {"case_id": self.case["id"], "receipt": draft["receipt"],
                    "content_base64": encoded(self.raw), "confirm": True,
                    "pages": [{"page_number": 1, "text": "Reviewed"}]}
        changes = [({"receipt": draft["receipt"] + "x"}, "receipt_invalid"),
                   ({"content_base64": encoded(b"%PDF-other")}, "document_conflict"),
                   ({"pages": [{"page_number": 2, "text": "Reviewed"}]}, "pages_invalid"),
                   ({"confirm": False}, "confirmation_required"),
                   ({"pages": [{"page_number": 1, "text": " "}]}, "text_invalid")]
        for delta, expected in changes:
            with self.subTest(expected=expected):
                status, body = unpack(self.web.handle_document_import_confirm(self.user, {**original, **delta}))
                self.assertGreaterEqual(status, 400)
                self.assertEqual(body["code"], expected)
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.other, original))[0], 404)
        with patch.object(self.web.DOCUMENT_IMPORT_SERVICE, "clock", return_value=99999999999):
            self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, original))[1]["code"], "receipt_invalid")
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])

    def test_ocr_receipt_page_image_and_provider_failure_are_enforced(self):
        raw = synthetic_pdf([{"image": True}, {"image": True}])
        draft = unpack(self.web.handle_document_import_preview(self.user, {**self.payload, "content_base64": encoded(raw)}))[1]["draft"]
        request = {"case_id": self.case["id"], "receipt": draft["receipt"], "page_number": 1,
                   "image_base64": draft["pages"][0]["image_base64"]}
        self.web.OCR_SERVICE.provider = lambda image: "recognized"
        status, body = unpack(self.web.handle_document_import_recognize_page(self.user, request))
        self.assertEqual(status, 200, body)
        receipt = body["page"]["ocr_receipt"]
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"], "content_base64": encoded(raw),
                   "confirm": True, "pages": [{"page_number": 1, "text": "A", "ocr_receipt": receipt},
                                              {"page_number": 2, "text": "B", "ocr_receipt": receipt}]}
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["code"], "receipt_invalid")
        self.assertEqual(unpack(self.web.handle_document_import_recognize_page(self.user, {**request, "image_base64": encoded(b"RIFFbad-WEBP")}))[1]["code"], "image_conflict")
        self.web.OCR_SERVICE.provider = lambda image: " "
        self.assertEqual(unpack(self.web.handle_document_import_recognize_page(self.user, request))[1]["code"], "upstream_incomplete")
        self.web.OCR_SERVICE.provider = lambda image: (_ for _ in ()).throw(RuntimeError("private provider detail"))
        status, body = unpack(self.web.handle_document_import_recognize_page(self.user, request))
        self.assertEqual(status, 502)
        self.assertNotIn("private", json.dumps(body))

    def test_same_owner_and_global_capacity_guard_document_previews(self):
        service = self.web.DOCUMENT_IMPORT_SERVICE
        original = service.preparer
        entered = threading.Event()
        release = threading.Event()
        def slow(raw, filename):
            entered.set()
            release.wait(4)
            return original(raw, filename)
        service.preparer = slow
        worker = threading.Thread(target=lambda: self.web.handle_document_import_preview(self.user, self.payload))
        worker.start()
        try:
            self.assertTrue(entered.wait(4))
            self.assertEqual(unpack(self.web.handle_document_import_preview(self.user, self.payload))[1]["code"], "ocr_busy")
            self.web.OCR_SERVICE.capacity.acquire()
            try:
                self.assertEqual(unpack(self.web.handle_document_import_preview(self.other, {**self.payload, "case_id": self.web.STORE.create_case(self.other["id"], "Other")["id"]}))[1]["code"], "ocr_capacity")
            finally:
                self.web.OCR_SERVICE.capacity.release()
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())

    def test_http_auth_length_routes_and_owner_scoped_original_download(self):
        server = self.web.create_server(port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        auth = self.web.STORE.authenticate("doc_owner", "synthetic-password")
        cookie = "workbench_session=" + auth["token"]
        def request(method, path, body=None, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                conn.request(method, path, body=body, headers=headers or {})
                response = conn.getresponse()
                return response.status, dict(response.getheaders()), response.read()
            finally:
                conn.close()
        status, headers, raw = request("POST", "/api/documents/attach", b"{}")
        self.assertEqual(status, 401, raw)
        self.assertEqual(json.loads(raw).get("code"), "authentication_required")
        for endpoint in ("preview", "recognize-page", "confirm"):
            status, headers, _ = request("POST", "/api/documents/" + endpoint, None, {"Content-Length": "99999999"})
            self.assertEqual(status, 401)
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        status, headers, _ = request("GET", "/api/documents/materials/1")
        self.assertEqual(status, 401)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(request("POST", "/api/documents/preview", None,
                                 {"Cookie": cookie, "Content-Length": str(12 * 1024 * 1024 + 1)})[0], 413)
        for bad in (b"[]", b"{", b"\xff"):
            status, headers, raw = request("POST", "/api/documents/preview", bad, {"Cookie": cookie})
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw)["code"], "invalid_request")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        status, headers, raw = request("POST", "/api/documents/preview", json.dumps(self.payload), {"Cookie": cookie})
        self.assertEqual(status, 200, raw)
        draft = json.loads(raw)["draft"]
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"],
                   "content_base64": encoded(self.raw), "confirm": True,
                   "pages": [{"page_number": 1, "text": "Saved"}]}
        attachment = {key: value for key, value in confirm.items() if key != "confirm"}
        status, headers, raw = request("POST", "/api/documents/attach",
                                       json.dumps({**attachment, "use_for_analysis": True}), {"Cookie": cookie})
        self.assertEqual(status, 200, raw)
        attached = json.loads(raw)["upload"]
        self.assertEqual(attached["source_manifest"]["review_status"], "unreviewed")
        self.assertEqual(headers["Cache-Control"], "no-store")
        status, _, raw = request("POST", "/api/documents/confirm", json.dumps(confirm), {"Cookie": cookie})
        self.assertEqual(status, 200, raw)
        upload = json.loads(raw)["upload"]
        self.assertNotEqual(upload["id"], attached["id"])
        self.assertEqual(upload["source_manifest"]["review_status"], "reviewed")
        status, _, raw = request("GET", "/api/documents/materials/" + str(upload["id"]), headers={"Cookie": cookie})
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["pages"][0]["text"], "Saved")
        status, headers, raw = request("GET", upload["download_url"], headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(raw, self.raw)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(request("GET", upload["download_url"])[0], 401)

    def test_reopen_page_count_change_rejects_comparison_but_retains_original(self):
        draft = unpack(self.web.handle_document_import_preview(self.user, self.payload))[1]["draft"]
        confirm = {"case_id": self.case["id"], "receipt": draft["receipt"], "content_base64": encoded(self.raw),
                   "confirm": True, "pages": [{"page_number": 1, "text": "Saved correction"}]}
        upload = unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["upload"]
        service = self.web.DOCUMENT_IMPORT_SERVICE
        original = service.preparer
        def changed_layout(raw, name):
            result = original(raw, name)
            result["pages"].append({**result["pages"][0], "page_number": 2})
            return result
        with patch.object(service, "preparer", changed_layout):
            status, body = unpack(self.web.handle_document_import_material(self.user, upload["id"]))
        self.assertEqual((status, body["code"]), (409, "material_layout_changed"))
        saved = self.web.STORE.get_upload(self.user["id"], upload["id"])
        self.assertEqual(saved["confirmed_text"], upload["confirmed_text"])
        self.assertEqual(Path(saved["stored_path"]).read_bytes(), self.raw)

    def test_case_delete_reset_prune_and_duplicate_filename_export_are_safe(self):
        def create_one(case_id):
            payload = {**self.payload, "case_id": case_id}
            draft = unpack(self.web.handle_document_import_preview(self.user, payload))[1]["draft"]
            confirm = {"case_id": case_id, "receipt": draft["receipt"], "content_base64": encoded(self.raw),
                       "confirm": True, "pages": [{"page_number": 1, "text": "Reviewed"}]}
            return unpack(self.web.handle_document_import_confirm(self.user, confirm))[1]["upload"], confirm
        first, _ = create_one(self.case["id"])
        second, _ = create_one(self.case["id"])
        export = self.web.build_case_export_bundle(self.user, self.case)
        bundle = Path(export["output_path"])
        with zipfile.ZipFile(bundle) as archive:
            names = [name for name in archive.namelist() if name.startswith("uploads/") and name.endswith("notes.pdf")]
            self.assertEqual(len(names), 2)
            self.assertEqual(len(set(names)), 2)
        self.web.STORE.delete_case(self.user["id"], self.case["id"])
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertFalse(any(self.web.STORE.upload_root.rglob("*.pdf")))
        self.assertEqual(unpack(self.web.handle_document_import_material(self.user, first["id"]))[0], 404)
        fresh_case = self.web.STORE.create_case(self.user["id"], "Fresh")
        _, stale = create_one(fresh_case["id"])
        self.web.STORE.delete_case(self.user["id"], fresh_case["id"])
        self.assertEqual(unpack(self.web.handle_document_import_confirm(self.user, stale))[0], 404)
        fresh_case = self.web.STORE.create_case(self.user["id"], "Reset")
        create_one(fresh_case["id"])
        self.web.STORE.prune_workspace_data(self.user["id"], "2999-01-01T00:00:00+00:00")
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertFalse(any(self.web.STORE.upload_root.rglob("*.pdf")))
        create_one(fresh_case["id"])
        self.web.handle_workspace(self.user, {"action": "reset", "confirm_text": "DELETE WORKSPACE"})
        self.assertEqual(self.web.STORE.list_uploads(self.user["id"]), [])
        self.assertFalse(any(self.web.STORE.upload_root.rglob("*.pdf")))


if __name__ == "__main__":
    unittest.main()
