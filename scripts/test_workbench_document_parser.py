"""Synthetic document-import tests; no user documents, model calls or credentials."""
import base64
import hashlib
import io
import os
import subprocess
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from PIL import Image
import workbench_document_parser as document_import
from workbench_documents import new_document


def synthetic_pdf(pages, encrypted=False, xfa=False):
    """Minimal, hand-built PDFs; no runtime test-generation dependencies."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    fields = []
    for spec in pages:
        width, height = spec.get("size", (400, 300))
        content = b""
        runs = spec.get("runs", [])
        text = spec.get("text", "") or "".join(run[0] for run in runs)
        font_ref = 3
        if text:
            if text.isascii():
                escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                operand = b"(" + escaped.encode("ascii") + b")"
            else:
                mapping = b"\n".join(b"<" + char.encode("utf-16-be").hex().encode() + b"><" + char.encode("utf-16-be").hex().encode() + b">" for char in sorted(set(text)))
                cmap = b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Synthetic-UCS def /CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange " + str(len(set(text))).encode() + b" beginbfchar\n" + mapping + b"\nendbfchar endcmap CMapName currentdict /CMap defineresource pop end end"
                objects.append(b"<< /Length " + str(len(cmap)).encode() + b" >>\nstream\n" + cmap + b"\nendstream")
                cmap_ref = len(objects)
                objects.append(b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 5 >> /DW 1000 >>")
                cid_ref = len(objects)
                objects.append(b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H /DescendantFonts [" + str(cid_ref).encode() + b" 0 R] /ToUnicode " + str(cmap_ref).encode() + b" 0 R >>")
                font_ref = len(objects)
                operand = b"<" + text.encode("utf-16-be").hex().encode() + b">"
            if not runs:
                content += b"BT /F1 12 Tf 20 200 Td " + operand + b" Tj ET\n"
        resources = b"/Font << /F1 " + str(font_ref).encode() + b" 0 R >>"
        if runs:
            # Separate fonts and deliberately nonvisual object order reproduce
            # the Word-export fallback-font defect without installed fonts.
            objects.append(objects[font_ref - 1].replace(b"STSong-Light", b"MSung-Light"))
            resources = b"/Font << /F1 " + str(font_ref).encode() + b" 0 R /F2 " + str(len(objects)).encode() + b" 0 R >>"
            for run_index, (value, x, y, font, angle) in enumerate(runs):
                operand = (b"(" + value.encode("ascii") + b")" if text.isascii()
                           else b"<" + value.encode("utf-16-be").hex().encode() + b">")
                operator = b" Tj ET\n"
                if run_index in spec.get("run_gaps", {}):
                    split, offset = spec["run_gaps"][run_index]
                    operand = (b"[<" + value[:split].encode("utf-16-be").hex().encode() + b"> "
                               + str(offset).encode() + b" <" + value[split:].encode("utf-16-be").hex().encode() + b">]")
                    operator = b" TJ ET\n"
                matrix = "0 1 -1 0" if angle == 90 else "1 0 0 1"
                content += f"BT /F{font} 12 Tf {matrix} {x} {y} Tm ".encode() + operand + operator
            if spec.get("table"):
                content += b"20 180 240 40 re 140 180 m 140 220 l S\n"
        if spec.get("image"):
            data = zlib.compress(b"\x00\x00\x00\xff\xff\xff" * 2)
            objects.append(b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
            xref = len(objects)
            for _ in range(spec.get("nested", 0)):
                stream = b"q 100 0 0 100 0 0 cm /X Do Q"
                objects.append(b"<< /Type /XObject /Subtype /Form /BBox [0 0 100 100] /Resources << /XObject << /X " + str(xref).encode() + b" 0 R >> >> /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
                xref = len(objects)
            resources += b" /XObject << /X " + str(xref).encode() + b" 0 R >>"
            content += b"q 100 0 0 100 50 50 cm /X Do Q\n"
        if spec.get("vector"):
            content += b"0 0 0 rg 20 20 50 40 re f\n"
        annots = b""
        if "form_value" in spec:
            value = spec["form_value"].encode("ascii")
            drawing = b"BT /F1 14 Tf 0 g 4 14 Td (" + value + b") Tj ET"
            objects.append(b"<< /Type /XObject /Subtype /Form /BBox [0 0 360 40] /Resources << /Font << /F1 3 0 R >> >> /Length " + str(len(drawing)).encode() + b" >>\nstream\n" + drawing + b"\nendstream")
            appearance_ref = str(len(objects)).encode() + b" 0 R"
            objects.append(b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (session_notes) /V (" + value + b") /DA (/F1 14 Tf 0 g) /Rect [20 20 380 60] /F 4 /AP << /N " + appearance_ref + b" >> >>")
            fields.append(str(len(objects)).encode() + b" 0 R")
            annots = b" /Annots [" + fields[-1] + b"]"
        if annotation := spec.get("annotation"):
            subtype = annotation.get("subtype", "FreeText")
            appearance = b""
            if subtype != "Link":
                drawing = b"1 0 0 rg 0 0 180 40 re f"
                objects.append(b"<< /Type /XObject /Subtype /Form /BBox [0 0 180 40] /Length " + str(len(drawing)).encode() + b" >>\nstream\n" + drawing + b"\nendstream")
                appearance = b" /AP << /N " + str(len(objects)).encode() + b" 0 R >>"
            flags = annotation.get("flags", 4)
            objects.append(b"<< /Type /Annot /Subtype /" + subtype.encode() + b" /Rect [20 20 200 60] /F " + str(flags).encode() + appearance + b" >>")
            annots = b" /Annots [" + str(len(objects)).encode() + b" 0 R]"
        stream = zlib.compress(content)
        objects.append(b"<< /Filter /FlateDecode /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        content_ref = len(objects)
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 " + str(width).encode() + b" " + str(height).encode() + b"] /Resources << " + resources + b" >> /Contents " + str(content_ref).encode() + b" 0 R" + annots + b" >>")
        kids.append(str(len(objects)).encode() + b" 0 R")
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count " + str(len(kids)).encode() + b" >>"
    if fields or xfa:
        xfa_entry = b""
        if xfa:
            xml = b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/"><template xmlns="http://www.xfa.org/schema/xfa-template/3.3/"/></xdp:xdp>'
            objects.append(b"<< /Length " + str(len(xml)).encode() + b" >>\nstream\n" + xml + b"\nendstream")
            xfa_entry = b" /XFA " + str(len(objects)).encode() + b" 0 R"
        objects.append(b"<< /Fields [" + b" ".join(fields) + b"] /DR << /Font << /F1 3 0 R >> >> /DA (/F1 14 Tf 0 g)" + xfa_entry + b" >>")
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R /AcroForm " + str(len(objects)).encode() + b" 0 R >>"
    encryption = b""
    if encrypted:
        # Revision 2 security dictionary with nonmatching user/owner values.
        # PDFium must require a password before attempting page/stream reads.
        objects.append(b"<< /Filter /Standard /V 1 /R 2 /Length 40 /O <" + b"11" * 32 + b"> /U <" + b"22" * 32 + b"> /P -4 >>")
        encryption = b" /Encrypt " + str(len(objects)).encode() + b" 0 R /ID [<00112233445566778899aabbccddeeff><00112233445566778899aabbccddeeff>]"
    result = b"%PDF-1.7\n"
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result += str(index).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    start = len(result)
    result += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    result += b"".join(f"{offset:010} 00000 n \n".encode() for offset in offsets[1:])
    return result + b"trailer\n<< /Size " + str(len(objects) + 1).encode() + b" /Root 1 0 R" + encryption + b" >>\nstartxref\n" + str(start).encode() + b"\n%%EOF"


def synthetic_docx(extra=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        package.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>synthetic</w:t></w:r></w:p></w:body></w:document>')
        for name, value in (extra or {}).items():
            package.writestr(name, value)
    return out.getvalue()


class DocumentImportTests(unittest.TestCase):
    """Catch omitted pages/text, accidental OCR skips, unsafe input and resource leaks."""
    def setUp(self):
        self.assertTrue(callable(getattr(document_import, "prepare_document", None)), "bounded document preparation is missing")

    def error(self, raw, filename, code=None, status=None):
        with self.assertRaises(document_import.DocumentError) as caught:
            document_import.prepare_document(raw, filename)
        error = caught.exception
        if code:
            self.assertEqual(error.code, code)
        if status:
            self.assertEqual(error.status, status)
        self.assertNotIn("private-secret", error.message)
        return error

    def test_native_pdf_retains_text_metadata_and_white_readable_preview(self):
        raw = synthetic_pdf([{"text": "First consultation"}])
        result = document_import.prepare_document(raw, "../../private/咨询记录.PDF")
        self.assertEqual(result["filename"], "咨询记录.pdf")
        self.assertEqual(result["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["size_bytes"], len(raw))
        self.assertEqual(result["content_type"], "application/pdf")
        self.assertEqual(result["warnings"], [])
        page = result["pages"][0]
        self.assertEqual(page["text"], "First consultation")
        self.assertEqual((page["page_number"], page["method"], page["requires_ocr"]), (1, "native", False))
        with Image.open(io.BytesIO(base64.b64decode(page["image_base64"], validate=True))) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (page["width"], page["height"]))
            self.assertLessEqual(max(image.size), 2200)
            self.assertLessEqual(image.width * image.height, 5000000)
            self.assertEqual(image.convert("RGB").getpixel((0, 0)), (255, 255, 255))
            self.assertAlmostEqual(image.width / image.height, 4 / 3, places=2)

    def test_blank_scanned_mixed_nested_and_vector_pages_keep_order(self):
        raw = synthetic_pdf([{}, {"image": True}, {"text": "Native and scan", "image": True, "nested": 3}, {"text": "Last"}, {"vector": True}])
        result = document_import.prepare_document(raw, "ordered.pdf")
        self.assertEqual([p["page_number"] for p in result["pages"]], [1, 2, 3, 4, 5])
        self.assertEqual([p["method"] for p in result["pages"]], ["blank", "ocr_required", "ocr_required", "native", "ocr_required"])
        self.assertEqual([p["requires_ocr"] for p in result["pages"]], [False, True, True, False, True])
        self.assertEqual(result["pages"][2]["text"], "Native and scan")
        self.assertTrue(result["warnings"])

    def test_visible_annotation_requires_ocr_but_hidden_annotation_and_plain_link_do_not(self):
        raw = synthetic_pdf([{"text": "Native", "annotation": {"subtype": "FreeText", "flags": 4}},
                             {"text": "Native", "annotation": {"subtype": "FreeText", "flags": 2}},
                             {"text": "Native", "annotation": {"subtype": "Link", "flags": 4}}])
        result = document_import.prepare_document(raw, "annotations.pdf")
        self.assertEqual([page["method"] for page in result["pages"]], ["ocr_required", "native", "native"])
        self.assertEqual([page["requires_ocr"] for page in result["pages"]], [True, False, False])
        self.assertEqual([page["text"] for page in result["pages"]], ["Native"] * 3)

    def test_filled_acroform_value_is_visible_in_ocr_preview(self):
        # Only the widget appearance paints this region: detecting its text
        # catches omission even if annotation classification still requests OCR.
        raw = synthetic_pdf([{"text": "Case intake", "form_value": "IMPORTANT FORM FIELD VALUE"}])
        page = document_import.prepare_document(raw, "filled.pdf")["pages"][0]
        self.assertEqual(page["text"], "Case intake")
        self.assertEqual((page["method"], page["requires_ocr"]), ("ocr_required", True))
        with Image.open(io.BytesIO(base64.b64decode(page["image_base64"]))) as image:
            box = tuple(round(v * scale) for v, scale in zip(
                (20, 240, 380, 280), (image.width / 400, image.height / 300) * 2))
            with image.crop(box).convert("L") as field:
                self.assertGreater(sum(field.histogram()[:128]), 100,
                                   "Filled form text was omitted from the OCR preview")

    def test_xfa_form_rejected_instead_of_returning_incomplete_preview(self):
        self.error(synthetic_pdf([{"text": "Case intake"}], xfa=True),
                   "xfa.pdf", "document_unsupported_form", 400)

    def test_completely_white_image_is_blank_but_nonwhite_scan_requires_ocr(self):
        for color, expected in [("white", ("blank", False)), ("black", ("ocr_required", True))]:
            with self.subTest(color=color):
                image = Image.new("RGB", (100, 100), color)
                try:
                    output = io.BytesIO()
                    image.save(output, format="PDF")
                finally:
                    image.close()
                page = document_import.prepare_document(output.getvalue(), "scan.pdf")["pages"][0]
                self.assertEqual((page["method"], page["requires_ocr"]), expected)

    def test_chinese_native_text_round_trips_without_ocr(self):
        result = document_import.prepare_document(synthetic_pdf([{"text": "咨询记录"}]), "中文.pdf")
        self.assertEqual(result["pages"][0]["text"], "咨询记录")
        self.assertFalse(result["pages"][0]["requires_ocr"])
        self.assertFalse(result["pages"][0]["reading_order_uncertain"])
        self.assertEqual(result["warnings"], [])

    def test_normal_horizontal_paragraphs_do_not_raise_complex_layout_warning(self):
        raw = synthetic_pdf([{"runs": [("咨询记录", 20, 240, 1, 0),
                                       ("第一段 内容正常", 20, 210, 1, 0),
                                       ("第二段 内容正常", 20, 180, 2, 0)]}])
        result = document_import.prepare_document(raw, "paragraphs.pdf")
        page = result["pages"][0]
        self.assertEqual(page["text"], "咨询记录\n第一段 内容正常\n第二段 内容正常")
        self.assertFalse(page["reading_order_adjusted"])
        self.assertFalse(page["reading_order_uncertain"])
        self.assertFalse(page["requires_ocr"])
        self.assertEqual(result["warnings"], [])

    def test_interleaved_fallback_fonts_restore_only_the_tight_horizontal_chinese_line(self):
        # Visual order: 咨询记录测试材料. Content/font order: 咨 材料 询记录测试.
        raw = synthetic_pdf([{"runs": [("咨材料", 20, 240, 1, 0),
                                       ("询记录测试", 32, 240, 2, 0),
                                       ("正文保持原样", 20, 200, 2, 0)], "run_gaps": {0: (1, -5000)}}])
        result = document_import.prepare_document(raw, "mixed-fonts.pdf")
        page = result["pages"][0]
        self.assertEqual(page["text"], "咨询记录测试材料\n正文保持原样")
        self.assertTrue(page["reading_order_adjusted"])
        self.assertFalse(page["reading_order_uncertain"])
        self.assertFalse(page["requires_ocr"])
        self.assertTrue(any("顺序" in warning for warning in result["warnings"]))

    def test_ambiguous_disjoint_cjk_runs_are_preserved_for_manual_review_without_forcing_ocr(self):
        import pypdfium2 as pdfium
        from contextlib import closing
        raw = synthetic_pdf([{"runs": [("左右栏", 20, 200, 1, 0),
                                       ("栏", 32, 200, 2, 0)], "run_gaps": {0: (1, -19000)}}])
        with pdfium.PdfDocument(raw) as pdf, closing(pdf[0]) as page, closing(page.get_textpage()) as textpage:
            original = textpage.get_text_bounded().replace("\r\n", "\n").strip()
        result = document_import.prepare_document(raw, "ambiguous.pdf")
        page = result["pages"][0]
        self.assertEqual(page["text"], original)
        self.assertTrue(page.get("reading_order_uncertain", False))
        self.assertFalse(page["reading_order_adjusted"])
        self.assertFalse(page["requires_ocr"])
        self.assertTrue(any("人工" in warning and "顺序" in warning for warning in result["warnings"]))

    def test_native_columns_tables_rotated_vertical_and_spaced_text_keep_pdfium_order(self):
        import pypdfium2 as pdfium
        from contextlib import closing
        cases = {
            "columns": {"runs": [("左栏首行", 20, 240, 1, 0), ("左栏次行", 20, 220, 1, 0),
                                  ("右栏首行", 240, 240, 2, 0), ("右栏次行", 240, 220, 2, 0)]},
            "table": {"table": True, "runs": [("甲 乙", 32, 200, 1, 0), ("丙 丁", 152, 200, 2, 0)]},
            "rotated": {"runs": [("旋转文字", 120, 80, 1, 90), ("普通中文", 20, 240, 2, 0)]},
            "vertical": {"runs": [("竖", 100, 240, 1, 0), ("排", 100, 224, 1, 0),
                                   ("文", 84, 240, 2, 0), ("字", 84, 224, 2, 0)]},
            "spaced": {"runs": [("咨 材料", 20, 240, 1, 0), ("询记录测试", 32, 240, 2, 0)]},
            "overlap": {"runs": [("咨询", 20, 240, 1, 0), ("记录", 26, 240, 2, 0)]},
        }
        for name, spec in cases.items():
            with self.subTest(name=name):
                raw = synthetic_pdf([spec])
                with pdfium.PdfDocument(raw) as pdf, closing(pdf[0]) as page, closing(page.get_textpage()) as textpage:
                    original = textpage.get_text_bounded().replace("\r\n", "\n").strip()
                result = document_import.prepare_document(raw, name + ".pdf")
                self.assertEqual(result["pages"][0]["text"], original)
                self.assertFalse(result["pages"][0].get("reading_order_adjusted", False))
                self.assertFalse(result["pages"][0]["requires_ocr"])
                if name in {"columns", "table", "rotated", "vertical"}:
                    self.assertTrue(result["pages"][0]["reading_order_uncertain"], "complex geometry must request manual reading-order review")
                    self.assertTrue(any("人工" in warning and "顺序" in warning for warning in result["warnings"]))

    def test_encrypted_pdf_has_explicit_safe_password_error(self):
        self.error(synthetic_pdf([{"text": "private-secret"}], encrypted=True), "encrypted.pdf", "document_encrypted", 400)

    def test_rejects_zero_oversize_unsupported_corrupt_and_renamed_inputs(self):
        cases = [(b"", "x.pdf", "document_size", 413), (b"x" * (8*1024*1024+1), "x.pdf", "document_size", 413),
                 (b"private-secret", "x.pdf", "document_invalid", 400), (b"%PDF-private-secret", "x.pdf", "document_invalid", 400),
                 (synthetic_pdf([{}]), "x.txt", "document_format", 400), (b"<html>private-secret</html>", "x.doc", "document_invalid", 400),
                 (b"{\\rtf1 private-secret}", "x.doc", "document_invalid", 400), (b"not zip", "x.docx", "document_invalid", 400)]
        for raw, name, code, status in cases:
            with self.subTest(name=name, prefix=raw[:8]):
                self.error(raw, name, code, status)

    def test_page_count_rejected_before_returning_partial_result(self):
        self.error(synthetic_pdf([{}] * 13), "large.pdf", "document_pages", 413)

    def test_oversized_page_geometry_is_bounded_without_aspect_distortion(self):
        result = document_import.prepare_document(synthetic_pdf([{"size": (100000, 50000), "vector": True}]), "giant.pdf")
        page = result["pages"][0]
        self.assertLessEqual(max(page["width"], page["height"]), 2200)
        self.assertAlmostEqual(page["width"] / page["height"], 2, places=2)

    def test_total_native_text_limit_rejects_instead_of_truncating(self):
        raw = synthetic_pdf([{"text": "A" * 26000}, {"text": "B" * 26000}])
        self.error(raw, "long.pdf", "document_text", 413)

    def test_preview_total_budget_rejects_instead_of_skipping_page(self):
        with mock.patch.object(document_import, "MAX_DOCUMENT_PREVIEW_BYTES", 1):
            self.error(synthetic_pdf([{}, {}]), "two.pdf", "document_preview_size", 413)

    def test_preview_per_page_budget_rejects_unreadably_small_fallback(self):
        with mock.patch.object(document_import, "MAX_DOCUMENT_PAGE_IMAGE_BYTES", 1):
            self.error(synthetic_pdf([{"text": "Visible"}]), "one.pdf", "document_preview_size", 413)

    def test_word_boundary_receives_exact_original_bytes_and_suffix(self):
        pdf = synthetic_pdf([{"text": "Converted"}])
        inputs = [(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504, "record.doc", ".doc", "application/msword"),
                  (synthetic_docx(), "record.docx", ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]
        for raw, name, suffix, mime in inputs:
            with self.subTest(name=name), mock.patch.object(document_import, "convert_word_to_pdf", return_value=pdf) as convert:
                result = document_import.prepare_document(raw, name)
            self.assertEqual(result["pages"][0]["text"], "Converted")
            self.assertEqual(result["filename"], name)
            self.assertEqual(result["source_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(result["content_type"], mime)
            self.assertTrue(result["warnings"])
            convert.assert_called_once_with(raw, suffix)

    def test_docx_preflight_rejects_bombs_active_external_and_missing_document(self):
        relationship = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="https://private-secret.example/x" TargetMode="External"/></Relationships>'
        cases = [{"word/vbaProject.bin": b"macro"}, {"word/embeddings/oleObject1.bin": b"active"}, {"word/activeX/activeX1.xml": b"active"},
                 {"word/_rels/document.xml.rels": relationship}, {"word/huge.xml": b"x" * (24*1024*1024+1)}, {"../escape.xml": b"escape"}]
        for extra in cases:
            with self.subTest(names=list(extra)), mock.patch.object(document_import, "convert_word_to_pdf", side_effect=AssertionError("must reject before conversion")):
                self.error(synthetic_docx(extra), "bad.docx")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as package:
            package.writestr("wrong.xml", "no document")
        self.error(out.getvalue(), "empty.docx", "document_invalid")

    def test_docx_plain_hyperlink_is_allowed_without_fetching(self):
        rel = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.invalid/" TargetMode="External"/></Relationships>'
        with mock.patch.object(document_import, "convert_word_to_pdf", return_value=synthetic_pdf([{}])):
            self.assertEqual(len(document_import.prepare_document(synthetic_docx({"word/_rels/document.xml.rels": rel}), "safe.docx")["pages"]), 1)

    def test_missing_optional_pdf_dependency_does_not_break_existing_document_api(self):
        import builtins
        real_import = builtins.__import__
        def missing_pdfium(name, *args, **kwargs):
            if name == "pypdfium2":
                raise ImportError("private-secret")
            return real_import(name, *args, **kwargs)
        with mock.patch("builtins.__import__", side_effect=missing_pdfium):
            self.error(synthetic_pdf([{}]), "x.pdf", "document_parser_unavailable", 503)
            self.assertEqual(new_document("synthetic", [])["document_id"], "synthetic")

    def test_missing_converter_is_a_safe_service_error(self):
        with mock.patch.object(document_import, "find_libreoffice", return_value=None):
            with self.assertRaises(document_import.DocumentError) as caught:
                document_import.convert_word_to_pdf(synthetic_docx(), ".docx")
        self.assertEqual((caught.exception.code, caught.exception.status), ("document_converter_unavailable", 503))

    def test_converter_isolated_profile_safe_options_output_and_always_cleanup(self):
        locations = []
        pdf = synthetic_pdf([{"text": "Converted"}])
        class FakeProcess:
            pid = 999999999
            returncode = 0
            def __init__(self, command, **kwargs):
                self.command = command
                self.assertions = (command, kwargs)
                out = Path(command[command.index("--outdir") + 1])
                source = Path(command[-1])
                locations.append(source.parent)
                assert source.read_bytes() == b"original private-secret"
                assert "shell" not in kwargs or kwargs["shell"] is False
                assert any(arg.startswith("-env:UserInstallation=file:") for arg in command)
                profile = source.parent / "profile" / "user" / "registrymodifications.xcu"
                from xml.etree import ElementTree
                root = ElementTree.fromstring(profile.read_bytes())
                properties = {node.attrib['{http://openoffice.org/2001/registry}name']: node.find("value").text for node in root.iter("prop")}
                assert properties["DisableMacrosExecution"] == "true"
                assert properties["DisableActiveContent"] == "true"
                assert properties["Link"] == "2"
                settings = {item.attrib['{http://openoffice.org/2001/registry}path']: {prop.attrib['{http://openoffice.org/2001/registry}name']: prop.find("value").text for prop in item.findall("prop")} for item in root.findall("item")}
                assert settings["/org.openoffice.Office.Writer/Content/Update"]["Link"] == "2"
                assert settings["/org.openoffice.Office.Update/Update"]["Enabled"] == "false"
                assert settings["/org.openoffice.Office.Jobs/Jobs/UpdateCheck/Arguments"]["AutoCheckEnabled"] == "false"
                assert settings["/org.openoffice.Office.ExtensionManager/ExtensionSecurity"]["DisableExtensionInstallation"] == "true"
                assert "--headless" in command and "--norestore" in command
                (out / "source.pdf").write_bytes(pdf)
            def communicate(self, timeout):
                assert timeout == 45
                return b"", b""
        with mock.patch.object(document_import, "find_libreoffice", return_value="synthetic-soffice"), mock.patch.object(document_import.subprocess, "Popen", FakeProcess):
            self.assertEqual(document_import.convert_word_to_pdf(b"original private-secret", ".docx"), pdf)
        self.assertTrue(locations)
        self.assertFalse(locations[0].exists())

    def test_conversion_failure_timeout_and_oversized_output_cleanup(self):
        for mode, code, status in [("failure", "document_conversion_failed", 400), ("timeout", "document_conversion_timeout", 504), ("oversize", "document_conversion_size", 413)]:
            locations = []
            killed = []
            class FakeProcess:
                pid = 999999999
                returncode = 1 if mode == "failure" else 0
                def __init__(self, command, **kwargs):
                    out = Path(command[command.index("--outdir") + 1])
                    locations.append(out.parent)
                    if mode == "oversize":
                        with (out / "source.pdf").open("wb") as stream:
                            stream.truncate(24*1024*1024+1)
                def communicate(self, timeout=None):
                    if mode == "timeout" and not killed:
                        raise subprocess.TimeoutExpired("private-secret", timeout)
                    return b"private-secret", b"private-secret"
                def kill(self):
                    killed.append(True)
                def wait(self, timeout=None):
                    return 1
            with self.subTest(mode=mode), mock.patch.object(document_import, "find_libreoffice", return_value="fake"), mock.patch.object(document_import.subprocess, "Popen", FakeProcess), mock.patch.object(document_import.subprocess, "run", return_value=None):
                with self.assertRaises(document_import.DocumentError) as caught:
                    document_import.convert_word_to_pdf(b"synthetic", ".doc")
            self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
            self.assertNotIn("private-secret", caught.exception.message)
            self.assertFalse(locations[0].exists())
            if mode == "timeout":
                self.assertTrue(killed)

    def test_finder_honors_configured_existing_executable_and_rejects_bad_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "soffice.com"
            executable.write_bytes(b"fixture")
            with mock.patch.dict(os.environ, {"WORKBENCH_LIBREOFFICE": str(executable)}):
                self.assertEqual(document_import.find_libreoffice(), str(executable))
            with mock.patch.dict(os.environ, {"WORKBENCH_LIBREOFFICE": str(executable / "missing")}):
                self.assertNotEqual(document_import.find_libreoffice(), str(executable / "missing"))


if __name__ == "__main__":
    unittest.main()
