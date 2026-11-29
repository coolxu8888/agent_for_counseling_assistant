"""Stateless document receipts, analysis attachments, and explicit review."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from workbench_document_parser import (
    DocumentError, MAX_DOCUMENT_BYTES, MAX_DOCUMENT_PAGES,
    MAX_DOCUMENT_TEXT_CHARS, prepare_document,
)
from workbench_ocr import OcrError, MAX_IMAGE_BYTES


def _decode(value, limit, code):
    if not isinstance(value, str) or not value or len(value) > ((limit + 2) // 3) * 4:
        raise DocumentError(code, "文件为空或超过大小限制。", 413)
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, UnicodeError):
        raise DocumentError(code, "文件编码无效。") from None
    if not raw or len(raw) > limit:
        raise DocumentError(code, "文件为空或超过大小限制。", 413)
    return raw


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


class DocumentImportService:
    def __init__(self, ocr_service, preparer=prepare_document, clock=None):
        self.ocr_service = ocr_service
        self.preparer = preparer
        self.clock = clock or time.time
        self.secret = secrets.token_bytes(32)

    def _sign(self, claims):
        encoded = base64.urlsafe_b64encode(json.dumps(claims, ensure_ascii=False, sort_keys=True,
                                                     separators=(",", ":")).encode("utf-8")).decode("ascii")
        signature = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        receipt = encoded + "." + signature
        if len(receipt) > 16384:
            raise DocumentError("receipt_size", "预览凭据超过安全上限。", 413)
        return receipt

    def _verify(self, receipt, kind, owner, case_id):
        try:
            if not isinstance(receipt, str) or len(receipt) > 16384:
                raise ValueError()
            encoded, signature = receipt.split(".")
            expected = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError()
            claims = json.loads(base64.b64decode(encoded, altchars=b"-_", validate=True))
            if (not isinstance(claims, dict) or claims.get("schema") != "document-import/v1"
                    or claims.get("kind") != kind or claims.get("owner") != owner
                    or claims.get("case") != case_id or type(claims.get("expires")) is not int
                    or claims["expires"] <= self.clock()):
                raise ValueError()
            return claims
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise DocumentError("receipt_invalid", "预览凭据已失效或不匹配，请重新预览。", 409) from None

    def _case(self, store, owner, case_id):
        return self.ocr_service.require_case(store, owner, case_id)

    def preview(self, store, owner, payload):
        case_id = self._case(store, owner, payload.get("case_id"))
        raw = _decode(payload.get("content_base64"), MAX_DOCUMENT_BYTES, "document_size")
        with self.ocr_service.work_slot(owner):
            prepared = self.preparer(raw, payload.get("filename"))
            self._case(store, owner, case_id)
        expires = int(self.clock()) + 1800
        manifest = []
        for page in prepared["pages"]:
            image = _decode(page["image_base64"], MAX_IMAGE_BYTES, "document_preview_size")
            manifest.append({"page_number": page["page_number"], "image_sha256": _digest(image),
                             "image_size": len(image), "requires_ocr": page["requires_ocr"],
                             "method": page["method"]})
        claims = {"schema": "document-import/v1", "kind": "document", "owner": owner, "case": case_id,
                  "filename": prepared["filename"], "content_type": prepared["content_type"],
                  "size": prepared["size_bytes"], "sha256": prepared["source_sha256"],
                  "confirmation_id": secrets.token_hex(24), "expires": expires, "pages": manifest}
        return {**prepared, "receipt": self._sign(claims),
                "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat()}

    def recognize_page(self, store, owner, payload):
        case_id = self._case(store, owner, payload.get("case_id"))
        claims = self._verify(payload.get("receipt"), "document", owner, case_id)
        page_number = payload.get("page_number")
        if type(page_number) is not int:
            raise DocumentError("page_invalid", "页码无效。")
        page = next((item for item in claims["pages"] if item["page_number"] == page_number), None)
        if not page or not page["requires_ocr"]:
            raise DocumentError("page_invalid", "该页无需识别或页码无效。", 409)
        raw = _decode(payload.get("image_base64"), MAX_IMAGE_BYTES, "image_size")
        if len(raw) != page["image_size"] or _digest(raw) != page["image_sha256"] or not (raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"):
            raise DocumentError("image_conflict", "页面图片与预览不一致。", 409)
        with self.ocr_service.work_slot(owner):
            try:
                text = self.ocr_service.provider(raw)
            except OcrError:
                raise
            except Exception:
                raise OcrError("upstream_error", "识别服务暂不可用。", 502) from None
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_DOCUMENT_TEXT_CHARS:
                raise OcrError("upstream_incomplete", "识别未完整返回，请重新尝试或手动输入。", 502)
            self._case(store, owner, case_id)
        ocr_claims = {"schema": "document-import/v1", "kind": "page-ocr", "owner": owner,
                      "case": case_id, "confirmation_id": claims["confirmation_id"],
                      "page_number": page_number, "image_sha256": page["image_sha256"], "expires": claims["expires"]}
        return {"page_number": page_number, "text": text, "ocr_receipt": self._sign(ocr_claims)}

    def confirm(self, store, owner, payload):
        return self._save(store, owner, payload, review_status="reviewed")

    def attach(self, store, owner, payload):
        return self._save(store, owner, payload, review_status="unreviewed")

    def _save(self, store, owner, payload, *, review_status):
        case_id = self._case(store, owner, payload.get("case_id"))
        if review_status == "reviewed" and payload.get("confirm") is not True:
            raise DocumentError("confirmation_required", "请逐页核对并明确确认保存。")
        if review_status == "unreviewed" and payload.get("use_for_analysis") is not True:
            raise DocumentError("analysis_attachment_required", "请明确将文档导入为本次分析附件。")
        claims = self._verify(payload.get("receipt"), "document", owner, case_id)
        raw = _decode(payload.get("content_base64"), MAX_DOCUMENT_BYTES, "document_size")
        if len(raw) != claims["size"] or _digest(raw) != claims["sha256"]:
            raise DocumentError("document_conflict", "文档与预览不一致，请重新预览。", 409)
        pages = payload.get("pages")
        if not isinstance(pages, list) or len(pages) != len(claims["pages"]):
            raise DocumentError("pages_invalid", "确认页数与预览不一致。")
        final_pages = []
        parts = []
        text_chars = 0
        for source, page in zip(claims["pages"], pages):
            if (not isinstance(page, dict) or type(page.get("page_number")) is not int
                    or page["page_number"] != source["page_number"] or not isinstance(page.get("text"), str)):
                raise DocumentError("pages_invalid", "确认页面与预览不一致。")
            method = source["method"]
            if source["requires_ocr"]:
                ocr_claims = self._verify(page.get("ocr_receipt"), "page-ocr", owner, case_id)
                if (ocr_claims.get("confirmation_id") != claims["confirmation_id"]
                        or ocr_claims.get("page_number") != source["page_number"]
                        or ocr_claims.get("image_sha256") != source["image_sha256"]):
                    raise DocumentError("receipt_invalid", "页面识别凭据与预览不一致。", 409)
                method = "ocr"
            elif page.get("ocr_receipt") is not None:
                raise DocumentError("pages_invalid", "无需识别的页面不能携带识别凭据。")
            text = page["text"]
            text_chars += len(text)
            if text_chars > MAX_DOCUMENT_TEXT_CHARS:
                raise DocumentError("text_invalid", "确认文本不能为空且不能超过 50000 字符。")
            final_pages.append({"page_number": source["page_number"], "method": method, "text": text})
            if text.strip():
                parts.append(f"【第 {source['page_number']} 页】\n{text}")
        confirmed_text = "\n\n".join(parts)
        if not confirmed_text or len(confirmed_text) > MAX_DOCUMENT_TEXT_CHARS:
            raise DocumentError("text_invalid", "确认文本不能为空且不能超过 50000 字符。")
        manifest = {"schema": "document-source/v1", "pages": final_pages, "warnings": [],
                    "review_status": review_status}
        if Path(claims["filename"]).suffix.lower() in {".doc", ".docx"}:
            manifest["warnings"].append("Word 已在本地转换为页面预览，版式可能与原文不同，请逐页核对。")
        if any(item["requires_ocr"] for item in claims["pages"]):
            manifest["warnings"].append("部分页面包含扫描或混合内容，需要逐页识别并人工核对；原生文字仅供对照，识别结果应替换而非重复追加。")
        confirmation_id = claims["confirmation_id"]
        if review_status == "unreviewed":
            # A retry saves the same version once; edits get a separate immutable
            # attachment without consuming the manual confirmation receipt ID.
            version = json.dumps({"receipt_id": confirmation_id, "pages": final_pages},
                                 ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            confirmation_id = _digest(("analysis-attachment/v1:" + version).encode("utf-8"))[:48]
        return store.store_document_upload(owner, case_id, claims["filename"], raw,
                                           claims["content_type"], confirmed_text, claims["sha256"],
                                           confirmation_id, manifest)

    def material(self, store, owner, upload_id):
        if type(upload_id) is not int or not 1 <= upload_id <= (1 << 63) - 1:
            raise DocumentError("material_not_found", "文档材料不存在或无法访问。", 404)
        upload = store.get_upload(owner, upload_id)
        if not upload or upload.get("purpose") != "document_source":
            raise DocumentError("material_not_found", "文档材料不存在或无法访问。", 404)
        self._case(store, owner, upload["case_id"])
        target = Path(upload["stored_path"]).resolve()
        if not target.is_relative_to((store.upload_root / f"user-{owner}").resolve()):
            raise DocumentError("material_not_found", "文档材料不存在或无法访问。", 404)
        try:
            if target.stat().st_size > MAX_DOCUMENT_BYTES:
                raise ValueError()
            raw = target.read_bytes()
        except (OSError, ValueError):
            raise DocumentError("material_unavailable", "原件暂不可用，请下载已保存文件核对。", 503) from None
        if len(raw) != upload["size_bytes"] or _digest(raw) != upload["source_sha256"]:
            raise DocumentError("material_conflict", "原件校验失败，请下载已保存文件核对。", 409)
        with self.ocr_service.work_slot(owner):
            prepared = self.preparer(raw, upload["original_name"])
            self._case(store, owner, upload["case_id"])
        manifest = json.loads(upload["source_manifest"])
        saved_pages = manifest["pages"]
        if len(prepared["pages"]) != len(saved_pages) or any(
                preview["page_number"] != saved["page_number"]
                for preview, saved in zip(prepared["pages"], saved_pages)):
            raise DocumentError("material_layout_changed", "当前页面预览与保存时分页不同，请下载原件核对；已保存文字未改变。", 409)
        pages = [{**preview, "text": saved["text"], "method": saved["method"], "requires_ocr": False,
                  "saved_text": saved["text"], "saved_method": saved["method"]}
                 for preview, saved in zip(prepared["pages"], saved_pages)]
        return {"upload": upload, "pages": pages, "warnings": prepared["warnings"]}
