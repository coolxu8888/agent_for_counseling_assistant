"""Private, ephemeral OCR preparation. No image/transcript persistence until confirm."""
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
from contextlib import contextmanager
from datetime import datetime, timezone

from run_model_eval import build_ssl_context, load_deepseek_config

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_BODY_BYTES = 6 * 1024 * 1024
MAX_TEXT_CHARS = 50000
PROMPT = (
    "请逐字转写图片中的全部可见文字，保持原有顺序、分段、标点和数字。"
    "这是文字转写，不是总结或纠错。不要补写原图没有的内容，不要根据常识改写。"
    "看不清的字用[无法辨认]标记。只输出转写文字，不加开头说明或Markdown代码块。"
)


class OcrError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def decode_image(value):
    if not isinstance(value, str) or len(value) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
        raise OcrError("image_size", "图片不能为空且不能超过 4 MiB。", 413)
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, UnicodeError):
        raise OcrError("image_invalid", "图片编码无效。") from None
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise OcrError("image_size", "图片不能为空且不能超过 4 MiB。", 413)
    return raw


def sanitize_image(raw, filename):
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise OcrError("image_size", "图片不能为空且不能超过 4 MiB。", 413)
    # Lazy import keeps unrelated routes usable on installations without Pillow.
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise OcrError("image_unavailable", "图片处理组件未安装，请联系管理员。", 502) from None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise OcrError("image_format", "仅支持 JPG、PNG 或 WebP 静态图片。")
                width, height = source.size
                if max(width, height) > 12000 or width * height > 24000000:
                    raise OcrError("image_dimensions", "图片尺寸过大：最长边 12000 像素，总像素 2400 万以内。", 413)
                if getattr(source, "is_animated", False) or getattr(source, "n_frames", 1) != 1:
                    raise OcrError("image_animated", "不支持动画，请选择一张静态图片。")
                source.load()
                oriented = ImageOps.exif_transpose(source)
                rgba = oriented.convert("RGBA")
                clean = Image.new("RGB", rgba.size, "white")
                clean.paste(rgba, mask=rgba.getchannel("A"))
                output = io.BytesIO()
                clean.save(output, "WEBP", lossless=True, method=4)
                binary = output.getvalue()
                if len(binary) > len(raw):
                    smaller = io.BytesIO()
                    clean.save(smaller, "WEBP", quality=95, method=4)
                    if len(smaller.getvalue()) < len(binary):
                        binary = smaller.getvalue()
                width, height = clean.size
        if len(binary) > MAX_IMAGE_BYTES:
            raise OcrError("image_size", "处理后的图片仍超过 4 MiB，请选择较小图片。", 413)
        name = str(filename or "image").replace("\\", "/").rsplit("/", 1)[-1]
        name = re.sub(r"[^\w .-]", "_", name.rsplit(".", 1)[0]).strip(" .")[:100] or "image"
        return {"bytes": binary, "filename": name + ".webp", "width": width, "height": height,
                "content_type": "image/webp", "size_bytes": len(binary), "original_size_bytes": len(raw)}
    except OcrError:
        raise
    except Exception:
        raise OcrError("image_invalid", "无法读取图片，请检查文件是否损坏或尺寸过大。") from None


def build_payload(raw):
    return {"model": "deepseek-flash", "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": "data:image/webp;base64," + base64.b64encode(raw).decode("ascii"), "detail": "original"}},
    ]}], "thinking": {"type": "disabled"}, "temperature": 0, "max_tokens": 4096, "stream": False}


def parse_response(data):
    try:
        choice = data["choices"][0]
        message = choice["message"]
        text = message["content"]
        if choice["finish_reason"] == "stop" and not message.get("refusal") and isinstance(text, str) and text.strip() and len(text) <= MAX_TEXT_CHARS:
            return text
    except (KeyError, IndexError, TypeError, AttributeError):
        pass
    raise OcrError("upstream_incomplete", "识别未完整返回，请重新尝试或手动输入。", 502)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OcrError("upstream_error", "识别服务暂不可用。", 502)


def request_transcription(raw):
    try:
        config = load_deepseek_config()
        url = urllib.parse.urlsplit(config.base_url)
        if (url.scheme != "https" or url.hostname != "api.deepseek.com" or url.port not in (None, 443)
                or url.username or url.password or url.query or url.fragment or url.path.rstrip("/") not in ("", "/v1")):
            raise OcrError("provider_config", "识别服务配置不可用，请联系管理员。", 502)
        request = urllib.request.Request(config.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(build_payload(raw), ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + config.api_key, "Content-Type": "application/json"}, method="POST")
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=build_ssl_context()))
        with opener.open(request, timeout=max(1, min(90, config.timeout_seconds))) as response:
            body = response.read(1024 * 1024 + 1)
        if len(body) > 1024 * 1024:
            raise OcrError("upstream_error", "识别服务返回异常。", 502)
        return parse_response(json.loads(body.decode("utf-8")))
    except OcrError:
        raise
    except (TimeoutError, socket.timeout):
        raise OcrError("upstream_timeout", "识别超时，请稍后重试。", 504) from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise OcrError("upstream_timeout", "识别超时，请稍后重试。", 504) from None
        raise OcrError("upstream_error", "识别服务暂不可用。", 502) from None
    except Exception:
        raise OcrError("upstream_error", "识别服务暂不可用。", 502) from None


class OcrService:
    """Process-local receipt signing and bounded in-flight provider calls."""
    def __init__(self, provider=None, capacity=2, clock=None):
        self.provider = provider or request_transcription
        self.clock = clock or time.time
        self.secret = secrets.token_bytes(32)
        self.guard = threading.Lock()
        self.busy = set()
        self.capacity = threading.BoundedSemaphore(capacity)

    def require_case(self, store, owner, case_id):
        if (isinstance(case_id, bool) or not isinstance(case_id, int)
                or not 1 <= case_id <= (1 << 63) - 1 or not store.get_case(owner, case_id)):
            raise OcrError("case_not_found", "个案不存在或无法访问。", 404)
        return case_id

    @contextmanager
    def work_slot(self, owner):
        with self.guard:
            if owner in self.busy:
                raise OcrError("ocr_busy", "当前识别尚未结束，请稍候。", 409)
            if not self.capacity.acquire(blocking=False):
                raise OcrError("ocr_capacity", "识别服务繁忙，请稍后重试。", 429)
            self.busy.add(owner)
        try:
            yield
        finally:
            with self.guard:
                self.busy.discard(owner)
                self.capacity.release()

    def preview(self, store, owner, payload):
        case_id = self.require_case(store, owner, payload.get("case_id"))
        with self.work_slot(owner):
            prepared = sanitize_image(decode_image(payload.get("content_base64")), payload.get("filename"))
            try:
                text = self.provider(prepared["bytes"])
            except OcrError:
                raise
            except Exception:
                raise OcrError("upstream_error", "识别服务暂不可用。", 502) from None
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
                raise OcrError("upstream_incomplete", "识别未完整返回，请重新尝试或手动输入。", 502)
            self.require_case(store, owner, case_id)
            expires = int(self.clock()) + 1800
            claims = {"owner": owner, "case": case_id, "sha256": hashlib.sha256(prepared["bytes"]).hexdigest(),
                      "format": "image/webp", "filename": prepared["filename"], "size": prepared["size_bytes"],
                      "confirmation_id": secrets.token_hex(24), "expires": expires}
            encoded = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()).decode()
            signature = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            return {**{k: v for k, v in prepared.items() if k != "bytes"}, "text": text,
                    "image_base64": base64.b64encode(prepared["bytes"]).decode("ascii"),
                    "receipt": encoded + "." + signature,
                    "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat()}

    def confirm(self, store, owner, payload):
        case_id = self.require_case(store, owner, payload.get("case_id"))
        if payload.get("confirm") is not True:
            raise OcrError("confirmation_required", "请检查转写内容后明确确认保存。")
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise OcrError("text_invalid", "确认文本不能为空且不能超过 50000 字符。")
        try:
            receipt = payload.get("receipt")
            if not isinstance(receipt, str) or len(receipt) > 4096:
                raise ValueError()
            encoded, signature = receipt.split(".")
            expected = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError()
            claims = json.loads(base64.b64decode(encoded, altchars=b"-_", validate=True))
            if claims["owner"] != owner or claims["case"] != case_id or claims["expires"] <= self.clock():
                raise ValueError()
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise OcrError("receipt_invalid", "预览凭据已失效或不匹配，请重新识别。", 409) from None
        raw = decode_image(payload.get("image_base64"))
        if hashlib.sha256(raw).hexdigest() != claims["sha256"] or len(raw) != claims["size"]:
            raise OcrError("image_conflict", "图片与预览不一致，请重新识别。", 409)
        return store.store_ocr_upload(owner, case_id, claims["filename"], raw, text, claims["sha256"], claims["confirmation_id"])
