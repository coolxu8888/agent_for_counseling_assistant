"""Bounded, ephemeral Word/PDF page preparation; no model or persistence calls."""
import base64
import hashlib
import io
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import unicodedata
import zipfile
from contextlib import closing
from ctypes import c_double
from pathlib import Path
from threading import RLock
from xml.etree import ElementTree


# Upload preparation is ephemeral and independent of document persistence.
# No OCR, model call, or upload-store write happens here.
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
MAX_DOCUMENT_PAGES = 12
MAX_DOCUMENT_TEXT_CHARS = 50000
MAX_DOCUMENT_BODY_BYTES = 12 * 1024 * 1024
MAX_DOCUMENT_PAGE_IMAGE_BYTES = 2 * 1024 * 1024
MAX_DOCUMENT_PREVIEW_BYTES = 12 * 1024 * 1024
_MAX_CONVERTED_PDF_BYTES = 24 * 1024 * 1024
_PDFIUM_LOCK = RLock()
_DOCUMENT_MIMES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class DocumentError(ValueError):
    """Safe public error with the same attributes as OcrError."""
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _document_name(filename):
    name = str(filename or "document").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in _DOCUMENT_MIMES:
        raise DocumentError("document_format", "仅支持 DOC、DOCX 或 PDF 文档。")
    stem = re.sub(r"[^\w .-]", "_", name[:-len(suffix)]).strip(" .")[:100] or "document"
    return stem + suffix, suffix


def _safe_package_xml(binary):
    # Reject entities before XML parsing; ElementTree must never resolve document
    # resources or permit compressed XML entity expansion.
    upper = binary.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise DocumentError("document_active_content", "文档包含不支持的活动内容，请另存为普通文档。")
    return ElementTree.fromstring(binary)


def _preflight_docx(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            entries = package.infolist()
            if not entries or len(entries) > 2048 or sum(item.file_size for item in entries) > _MAX_CONVERTED_PDF_BYTES:
                raise DocumentError("document_archive_size", "文档解压后过大，请精简后重试。", 413)
            names = set()
            for item in entries:
                name = item.filename.replace("\\", "/")
                lower = name.lower()
                if (name in names or name.startswith("/") or ":" in name or ".." in name.split("/")
                        or item.flag_bits & 1 or (item.external_attr >> 16) & 0o170000 == 0o120000):
                    raise DocumentError("document_invalid", "无法读取文档，请检查格式或文件是否损坏。")
                names.add(name)
                if item.file_size > 1024 * 1024 and item.file_size > max(item.compress_size, 1) * 200:
                    raise DocumentError("document_archive_size", "文档压缩比例异常，请另存为普通文档。", 413)
                if (any(part in {"embeddings", "activex", "customui"} for part in lower.split("/"))
                        or "vba" in lower or lower.endswith((".exe", ".dll", ".js", ".vbs"))):
                    raise DocumentError("document_active_content", "文档包含宏、嵌入对象或活动内容，请移除后重试。")
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise DocumentError("document_invalid", "不是有效的 DOCX 文档，请检查文件格式。")
            content_types = _safe_package_xml(package.read("[Content_Types].xml"))
            for item in content_types:
                content_type = item.attrib.get("ContentType", "").lower()
                if any(marker in content_type for marker in ("macroenabled", "vbaproject", "oleobject", "activex")):
                    raise DocumentError("document_active_content", "文档包含不支持的活动内容，请移除后重试。")
            document = _safe_package_xml(package.read("word/document.xml"))
            if document.tag != "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document":
                raise DocumentError("document_invalid", "不是有效的 DOCX 文档，请检查文件格式。")
            for element in document.iter():
                if element.tag.rsplit("}", 1)[-1].lower() in {"object", "control", "altchunk"}:
                    raise DocumentError("document_active_content", "文档包含不支持的嵌入内容，请移除后重试。")
            for name in names:
                if not name.lower().endswith(".rels"):
                    continue
                relationships = _safe_package_xml(package.read(name))
                for relation in relationships:
                    external = relation.attrib.get("TargetMode", "").lower() == "external"
                    kind = relation.attrib.get("Type", "")
                    if external and kind != "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink":
                        raise DocumentError("document_external_content", "文档包含外部引用，请移除链接内容后重试。")
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("document_invalid", "无法读取 DOCX 文档，请检查文件是否损坏。") from None


def find_libreoffice():
    """Find a deployed LibreOffice installation, never a Codex runtime cache."""
    configured = os.environ.get("WORKBENCH_LIBREOFFICE", "").strip().strip('"')
    if configured and Path(configured).is_file():
        return str(Path(configured))
    for name in ("soffice", "soffice.com"):
        candidate = shutil.which(name)
        if candidate and Path(candidate).is_file():
            return candidate
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             "C:/Program Files", "C:/Program Files (x86)", "D:/Program Files", "D:/Program Files (x86)"]
    for root in roots:
        if not root:
            continue
        for executable in ("soffice.com", "soffice.exe"):
            candidate = Path(root) / "LibreOffice" / "program" / executable
            if candidate.is_file():
                return str(candidate)
    return None


def _conversion_profile(profile):
    # Defense in depth, not an OS/network sandbox. A unique profile avoids
    # forwarding this request to the user's normal LibreOffice process.
    options = {
        "/org.openoffice.Office.Common/Security/Scripting": {
            "DisableMacrosExecution": "true", "DisableActiveContent": "true", "MacroSecurityLevel": "3"},
        "/org.openoffice.Office.Writer/Content/Update": {"Link": "2", "Field": "false", "Chart": "false"},
        "/org.openoffice.Office.Update/Update": {"Enabled": "false"},
        "/org.openoffice.Office.Jobs/Jobs/UpdateCheck/Arguments": {"AutoCheckEnabled": "false", "AutoDownloadEnabled": "false"},
        "/org.openoffice.Office.ExtensionManager/ExtensionSecurity": {"DisableExtensionInstallation": "true"},
    }
    registry = ElementTree.Element("oor:items", {"xmlns:oor": "http://openoffice.org/2001/registry", "xmlns:xs": "http://www.w3.org/2001/XMLSchema"})
    for path, properties in options.items():
        item = ElementTree.SubElement(registry, "item", {"oor:path": path})
        for name, value in properties.items():
            value_type = "xs:boolean" if value in {"true", "false"} else "xs:int"
            prop = ElementTree.SubElement(item, "prop", {"oor:name": name, "oor:op": "fuse", "oor:type": value_type})
            ElementTree.SubElement(prop, "value").text = value
    user = profile / "user"
    user.mkdir(parents=True)
    (user / "registrymodifications.xcu").write_bytes(ElementTree.tostring(registry, encoding="utf-8", xml_declaration=True))


def _kill_converter_tree(process):
    if os.name == "nt":
        # Kill children before the wrapper, since soffice.com delegates to .bin.
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
        except Exception:
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        process.kill()
    except Exception:
        pass
    try:
        process.communicate(timeout=5)
    except Exception:
        pass


def convert_word_to_pdf(raw, suffix):
    """Convert in a disposable directory; never use shell or the normal profile."""
    if suffix not in {".doc", ".docx"}:
        raise DocumentError("document_format", "仅支持 DOC 或 DOCX 转换。")
    executable = find_libreoffice()
    if not executable:
        raise DocumentError("document_converter_unavailable", "Word 文档转换组件未安装，请联系管理员。", 503)
    try:
        with tempfile.TemporaryDirectory(prefix="workbench-document-") as temporary:
            root = Path(temporary)
            source = root / ("source" + suffix)
            source.write_bytes(raw)
            output = root / "output"
            output.mkdir()
            profile = root / "profile"
            _conversion_profile(profile)
            command = [executable, "-env:UserInstallation=" + profile.as_uri(), "--headless", "--nologo",
                       "--nodefault", "--norestore", "--nofirststartwizard", "--convert-to", "pdf:writer_pdf_Export",
                       "--outdir", str(output), str(source)]
            options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                       "shell": False, "cwd": str(root)}
            if os.name == "nt":
                options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                options["start_new_session"] = True
            process = subprocess.Popen(command, **options)
            try:
                process.communicate(timeout=45)
            except subprocess.TimeoutExpired:
                _kill_converter_tree(process)
                raise DocumentError("document_conversion_timeout", "Word 文档转换超时，请精简文档后重试。", 504) from None
            destination = output / "source.pdf"
            if process.returncode != 0 or not destination.is_file():
                raise DocumentError("document_conversion_failed", "无法转换 Word 文档，请检查文件是否损坏或需要密码。")
            if destination.stat().st_size > _MAX_CONVERTED_PDF_BYTES:
                raise DocumentError("document_conversion_size", "转换后的文档过大，请精简后重试。", 413)
            converted = destination.read_bytes()
            if not converted.startswith(b"%PDF-"):
                raise DocumentError("document_conversion_failed", "Word 文档未能生成有效预览，请另存后重试。")
            return converted
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("document_conversion_failed", "Word 文档转换失败，请稍后重试或另存为 PDF。") from None


def _is_cjk_ideograph(char):
    code = ord(char)
    return (0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF or 0x20000 <= code <= 0x323AF)


def _native_text_with_reading_order(textpage, pdfium):
    """Repair only tightly interleaved horizontal CJK glyphs, never page layout.

    Some Word exports put the start/end of a line in one font object and its
    middle in another. PDFium then emits object order and generated spaces.
    Preserve PDFium's line/column order and explicit spaces. Ambiguous geometry
    remains untouched and gets a manual-review warning, not an OCR obligation.
    """
    def normalized(value):
        return value.replace("\r\n", "\n").replace("\r", "\n").strip()

    original = normalized(textpage.get_text_bounded(errors="replace"))
    if not any(_is_cjk_ideograph(char) for char in original):
        return original, False, False
    raw = pdfium.raw
    try:
        # Unicode scalars retain supplementary CJK. GetTextRange is UCS-2 and
        # its offsets need not match PDFium's internal character indices.
        chars = [chr(raw.FPDFText_GetUnicode(textpage, index)) for index in range(textpage.count_chars())]
        internal = "".join(chars)
        if normalized(internal) != original:
            # Excluded characters, ligature expansion or mappings can break the
            # index correspondence. Do not replace the full-Unicode extraction.
            return original, False, True
        replacements = []
        uncertain = False
        previous_line = None
        vertical_streak = 0
        for line in re.finditer(r"[^\r\n]+", internal):
            indices = [i for i in range(line.start(), line.end()) if not chars[i].isspace()]
            if not indices or not any(_is_cjk_ideograph(chars[i]) for i in indices):
                continue
            glyphs = []
            for index in indices:
                x, y = c_double(), c_double()
                if not raw.FPDFText_GetCharOrigin(textpage, index, x, y):
                    raise ValueError("missing glyph origin")
                box = textpage.get_charbox(index)
                size = raw.FPDFText_GetFontSize(textpage, index)
                angle = raw.FPDFText_GetCharAngle(textpage, index)
                if not all(math.isfinite(value) for value in (*box, x.value, y.value, size, angle)):
                    raise ValueError("invalid glyph geometry")
                glyphs.append((index, x.value, y.value, box, size, angle))
            # Rotated/vertical lines have no left-to-right assumption. Keep
            # their original order; this helper does not flatten their layout.
            sizes = sorted(glyph[4] for glyph in glyphs)
            em = sizes[len(sizes) // 2]
            if (em <= 0 or any(abs(glyph[5]) > 0.01 for glyph in glyphs)
                    or max(glyph[2] for glyph in glyphs) - min(glyph[2] for glyph in glyphs) > max(0.5, em * 0.08)):
                uncertain = True
                continue
            # A return to a higher baseline, widely separated cells, or tightly
            # stacked single glyphs may be columns/tables/vertical writing.
            # Only warn: preserving PDFium order is safer than flattening these.
            ordered = sorted(glyphs, key=lambda glyph: glyph[1])
            baseline = sum(glyph[2] for glyph in glyphs) / len(glyphs)
            tolerance = max(0.5, em * 0.08)
            vertical_streak = 1 if len(glyphs) == 1 else 0
            if previous_line is not None:
                previous_y, previous_x, previous_right, previous_count, previous_streak = previous_line
                if (baseline > previous_y + tolerance
                        or (abs(baseline - previous_y) <= tolerance
                            and ordered[0][3][0] - previous_right > em * 2)):
                    uncertain = True
                if (len(glyphs) == previous_count == 1
                        and abs(ordered[0][1] - previous_x) <= tolerance
                        and em * 0.75 <= previous_y - baseline <= em * 1.5):
                    vertical_streak = previous_streak + 1
            previous_line = (baseline, ordered[0][1], max(glyph[3][2] for glyph in glyphs),
                             len(glyphs), vertical_streak)
            if vertical_streak >= 3 or any(
                    right[3][0] - left[3][2] > em * 2 for left, right in zip(ordered, ordered[1:])):
                uncertain = True
            if len(indices) < 3:
                continue
            if not any(right[1] < left[1] - em * 0.25 for left, right in zip(glyphs, glyphs[1:])):
                continue
            spaces = [i for i in range(line.start(), line.end()) if chars[i].isspace()]
            # A safe candidate starts at the visual left edge and has a font
            # fragment inserted between already-emitted glyphs. Gaps, overlap,
            # explicit whitespace, mixed scripts or unequal sizes are not proof
            # of a single CJK phrase (they can be columns, tables or overlays).
            safe = (all(_is_cjk_ideograph(chars[i]) for i in indices)
                    and spaces and all(raw.FPDFText_IsGenerated(textpage, i) == 1 for i in spaces)
                    and ordered[0][0] == glyphs[0][0]
                    and sizes[0] >= em * 0.9 and sizes[-1] <= em * 1.1
                    and all(glyph[3][2] > glyph[3][0] and glyph[3][3] > glyph[3][1] for glyph in glyphs)
                    and all(em * 0.75 <= right[1] - left[1] <= em * 1.25
                            and right[3][0] >= left[3][2] - em * 0.05
                            for left, right in zip(ordered, ordered[1:])))
            if safe:
                replacements.append((line.start(), line.end(), "".join(chars[glyph[0]] for glyph in ordered)))
            else:
                uncertain = True
        for start, end, replacement in reversed(replacements):
            internal = internal[:start] + replacement + internal[end:]
        return normalized(internal), bool(replacements), uncertain
    except (ValueError, OverflowError, pdfium.PdfiumError):
        # Geometry/mapping is an optional local repair, not a reason to discard
        # readable text or its preview. Manual comparison remains available.
        return original, False, True


def _render_document_pages(raw):
    # Import, construction, inspection, rendering and destruction all stay inside
    # one lock: PDFium is not thread-safe, including across distinct documents.
    with _PDFIUM_LOCK:
        try:
            import pypdfium2 as pdfium
            from PIL import Image, ImageChops
        except ImportError:
            raise DocumentError("document_parser_unavailable", "文档处理组件未安装，请联系管理员。", 503) from None
        try:
            with pdfium.PdfDocument(raw) as pdf:
                if pdfium.raw.FPDF_GetSecurityHandlerRevision(pdf) >= 0:
                    raise DocumentError("document_encrypted", "不支持加密或需要密码的 PDF，请解密后重试。")
                form_type = pdf.get_formtype()
                if form_type not in (pdfium.raw.FORMTYPE_NONE, pdfium.raw.FORMTYPE_ACRO_FORM):
                    raise DocumentError("document_unsupported_form", "不支持此类 PDF 动态表单，请先另存为普通 PDF 后重试。")
                if form_type == pdfium.raw.FORMTYPE_ACRO_FORM:
                    # Widgets render only with a form environment initialized
                    # before page count/handles. No JavaScript platform or host
                    # callbacks: do not execute actions or fetch form resources.
                    pdf.init_forms(config=pdfium.raw.FPDF_FORMFILLINFO(version=2, xfa_disabled=True))
                count = len(pdf)
                if count < 1 or count > MAX_DOCUMENT_PAGES:
                    raise DocumentError("document_pages", "文档需包含 1 至 12 页，请拆分后重试。", 413)
                pages = []
                text_chars = 0
                indexed_text_chars = 0
                preview_bytes = 0
                for index in range(count):
                    with closing(pdf[index]) as page:
                        width, height = page.get_size()
                        if not all(math.isfinite(n) and n > 0 for n in (width, height)):
                            raise DocumentError("document_dimensions", "文档页面尺寸无效，请另存后重试。")
                        with closing(page.get_textpage()) as textpage:
                            # Check before allocating extraction buffers as well as
                            # after Unicode decoding. Never silently truncate.
                            indexed_text_chars += textpage.count_chars()
                            if indexed_text_chars > MAX_DOCUMENT_TEXT_CHARS:
                                raise DocumentError("document_text", "文档文字超过 50000 字符，请拆分后重试。", 413)
                            text, order_adjusted, order_uncertain = _native_text_with_reading_order(textpage, pdfium)
                        text_chars += len(text)
                        if text_chars > MAX_DOCUMENT_TEXT_CHARS:
                            raise DocumentError("document_text", "文档文字超过 50000 字符，请拆分后重试。", 413)
                        image_or_deep_form = any(obj.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE or
                            (obj.type == pdfium.raw.FPDF_PAGEOBJ_FORM and obj.level >= 31)
                            for obj in page.get_objects(max_depth=32))
                        annotation_count = pdfium.raw.FPDFPage_GetAnnotCount(page)
                        if annotation_count < 0:
                            raise DocumentError("document_invalid", "无法读取 PDF 页面批注，请另存后重试。")
                        visible_annotation = False
                        invisible_flags = (pdfium.raw.FPDF_ANNOT_FLAG_INVISIBLE |
                                           pdfium.raw.FPDF_ANNOT_FLAG_HIDDEN |
                                           pdfium.raw.FPDF_ANNOT_FLAG_NOVIEW)
                        for annotation_index in range(annotation_count):
                            annotation = pdfium.raw.FPDFPage_GetAnnot(page, annotation_index)
                            if not annotation:
                                raise DocumentError("document_invalid", "无法读取 PDF 页面批注，请另存后重试。")
                            try:
                                if (pdfium.raw.FPDFAnnot_GetSubtype(annotation) != pdfium.raw.FPDF_ANNOT_LINK and
                                        not pdfium.raw.FPDFAnnot_GetFlags(annotation) & invisible_flags):
                                    visible_annotation = True
                                    break
                            finally:
                                pdfium.raw.FPDFPage_CloseAnnot(annotation)
                        # 2200^2 < 5 million. Keep the aspect ratio, render directly
                        # at bounded dimensions (never allocate native giant pages).
                        scale = min(2.0, 2199.0 / max(width, height))
                        if min(width, height) * scale < 1:
                            raise DocumentError("document_dimensions", "文档页面比例异常，无法生成可读预览。", 413)
                        bitmap = page.render(scale=scale, fill_color=(255, 255, 255, 255))
                        try:
                            image = bitmap.to_pil().convert("RGB")
                        finally:
                            bitmap.close()
                        try:
                            usable_text = any(char != "\ufffd" and not unicodedata.category(char).startswith("C") and not char.isspace() for char in text)
                            blank = not text and not visible_annotation and ImageChops.difference(image, Image.new("RGB", image.size, "white")).getbbox() is None
                            requires_ocr = not blank and (image_or_deep_form or visible_annotation or not usable_text)
                            method = "blank" if blank else ("ocr_required" if requires_ocr else "native")
                            binary = None
                            for options in ({"lossless": True}, {"quality": 95}, {"quality": 85}):
                                buffer = io.BytesIO()
                                image.save(buffer, "WEBP", method=4, **options)
                                candidate = buffer.getvalue()
                                if len(candidate) <= MAX_DOCUMENT_PAGE_IMAGE_BYTES:
                                    binary = candidate
                                    break
                            if binary is None:
                                raise DocumentError("document_preview_size", "文档页面预览过大，无法安全处理，请精简后重试。", 413)
                            preview_bytes += len(binary)
                            if preview_bytes > MAX_DOCUMENT_PREVIEW_BYTES:
                                raise DocumentError("document_preview_size", "文档预览总量过大，请拆分后重试。", 413)
                            pages.append({"page_number": index + 1, "text": text,
                                          "image_base64": base64.b64encode(binary).decode("ascii"),
                                          "width": image.width, "height": image.height,
                                          "reading_order_adjusted": order_adjusted,
                                          "reading_order_uncertain": order_uncertain,
                                          "requires_ocr": requires_ocr, "method": method})
                        finally:
                            image.close()
                return pages
        except DocumentError:
            raise
        except pdfium.PdfiumError as error:
            if error.err_code == pdfium.raw.FPDF_ERR_PASSWORD:
                raise DocumentError("document_encrypted", "不支持加密或需要密码的 PDF，请解密后重试。") from None
            raise DocumentError("document_invalid", "无法读取 PDF 文档，请检查文件是否损坏。") from None
        except Exception:
            raise DocumentError("document_invalid", "无法读取文档或生成预览，请检查文件格式。") from None


def prepare_document(raw, filename):
    """Prepare original-order page comparison without saving or analyzing."""
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_DOCUMENT_BYTES:
        raise DocumentError("document_size", "文档不能为空且不能超过 8 MiB。", 413)
    name, suffix = _document_name(filename)
    if suffix == ".docx":
        _preflight_docx(raw)
    elif suffix == ".doc" and (len(raw) < 512 or not raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")):
        raise DocumentError("document_invalid", "仅支持原生 DOC 文档，不支持改名的 HTML 或 RTF。")
    elif suffix == ".pdf" and not raw.startswith(b"%PDF-"):
        raise DocumentError("document_invalid", "不是有效的 PDF 文档，请检查文件格式。")
    pdf = raw if suffix == ".pdf" else convert_word_to_pdf(raw, suffix)
    if not isinstance(pdf, bytes) or not pdf or len(pdf) > _MAX_CONVERTED_PDF_BYTES:
        raise DocumentError("document_invalid", "无法生成有效的文档预览，请另存后重试。")
    pages = _render_document_pages(pdf)
    warnings = []
    if suffix != ".pdf":
        warnings.append("Word 已在本地转换为页面预览，版式可能与原文不同，请逐页核对。")
    if any(page["reading_order_adjusted"] for page in pages):
        warnings.append("部分中文行已按同一行内的字形位置调整文字顺序，请对照页面预览核对后确认。")
    if any(page["reading_order_uncertain"] for page in pages):
        warnings.append("部分页面的文字顺序无法可靠判断，已保留提取结果；请对照页面预览人工核对并修订后确认。")
    if any(page["requires_ocr"] for page in pages):
        warnings.append("部分页面包含扫描或混合内容，需要逐页识别并人工核对；原生文字仅供对照，识别结果应替换而非重复追加。")
    return {"filename": name, "content_type": _DOCUMENT_MIMES[suffix],
            "source_sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw),
            "pages": pages, "warnings": warnings}
