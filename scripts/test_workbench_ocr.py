"""Synthetic image/provider tests; never load the workbench or credentials."""
import base64
import builtins
import importlib.util
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, PngImagePlugin


def sample_image(mode="RGB", size=(80, 40), fmt="PNG", **kwargs):
    image = Image.new(mode, size, (0, 0, 0, 0) if mode == "RGBA" else "white")
    out = io.BytesIO()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()


class OcrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if importlib.util.find_spec("workbench_ocr"):
            import workbench_ocr
            cls.ocr = workbench_ocr

    def setUp(self):
        self.assertTrue(hasattr(self, "ocr"), "OCR image and provider implementation is missing")

    def test_sanitizes_dimensions_metadata_and_transparency(self):
        meta = PngImagePlugin.PngInfo()
        meta.add_text("private-note", "must disappear")
        result = self.ocr.sanitize_image(sample_image("RGBA", pnginfo=meta), "../../note.png")
        with Image.open(io.BytesIO(result["bytes"])) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (80, 40))
            self.assertEqual(image.convert("RGB").getpixel((0, 0)), (255, 255, 255))
            self.assertFalse(image.getexif())
            self.assertNotIn("private-note", image.info)
        self.assertNotIn("/", result["filename"])

    def test_exif_orientation_applied_without_resizing(self):
        exif = Image.Exif(); exif[274] = 6; exif[315] = "private"
        result = self.ocr.sanitize_image(sample_image(size=(60, 30), fmt="JPEG", exif=exif), "scan.jpg")
        self.assertEqual((result["width"], result["height"]), (30, 60))
        with Image.open(io.BytesIO(result["bytes"])) as image:
            self.assertFalse(image.getexif())

    def test_rejects_bad_unsupported_animated_and_oversized_images(self):
        frames = [Image.new("RGB", (10, 10), color) for color in ("red", "blue")]
        animated = io.BytesIO(); frames[0].save(animated, "WEBP", save_all=True, append_images=frames[1:])
        inputs = [b"private corrupt file", sample_image(fmt="GIF"), animated.getvalue(), b"x" * (4*1024*1024+1), sample_image(size=(12001, 1))]
        for raw in inputs:
            with self.subTest(size=len(raw)), self.assertRaises(self.ocr.OcrError):
                self.ocr.sanitize_image(raw, "test.png")

    def test_payload_and_complete_response_only(self):
        raw = self.ocr.sanitize_image(sample_image(), "x.png")["bytes"]
        payload = self.ocr.build_payload(raw)
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["temperature"], 0)
        self.assertEqual(payload["max_tokens"], 4096)
        image = payload["messages"][0]["content"][1]["image_url"]
        self.assertEqual(image["detail"], "original")
        self.assertEqual(base64.b64decode(image["url"].split(",")[1]), raw)
        good = {"choices": [{"finish_reason": "stop", "message": {"content": "draft"}}]}
        self.assertEqual(self.ocr.parse_response(good), "draft")
        for bad in ({}, [], {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]}, {"choices": [{"finish_reason": "stop", "message": {"content": "", "refusal": "refused"}}]}):
            with self.subTest(bad=bad), self.assertRaises(self.ocr.OcrError):
                self.ocr.parse_response(bad)

    def test_provider_secure_request_and_safe_failure(self):
        config = SimpleNamespace(api_key="synthetic-secret", base_url="https://api.deepseek.com/v1", timeout_seconds=900)
        captured = []
        class Opener:
            def open(self, request, timeout):
                captured.append((request, timeout))
                return io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}')
        with patch.object(self.ocr, "load_deepseek_config", return_value=config), patch.object(self.ocr.urllib.request, "build_opener", return_value=Opener()):
            self.assertEqual(self.ocr.request_transcription(b"webp"), "ok")
        self.assertEqual(captured[0][0].full_url, "https://api.deepseek.com/v1/chat/completions")
        self.assertLessEqual(captured[0][1], 90)
        for endpoint in ("http://api.deepseek.com", "https://evil.test", "https://api.deepseek.com@evil.test", "https://api.deepseek.com/path"):
            config.base_url = endpoint
            with patch.object(self.ocr, "load_deepseek_config", return_value=config), self.assertRaises(self.ocr.OcrError) as caught:
                self.ocr.request_transcription(b"webp")
            self.assertNotIn("secret", str(caught.exception))

    def test_optional_image_dependency_and_pixel_cap_fail_safely(self):
        real_import = builtins.__import__
        def missing_pillow(name, *args, **kwargs):
            if name == "PIL":
                raise ImportError("private environment path")
            return real_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=missing_pillow), self.assertRaises(self.ocr.OcrError) as error:
            self.ocr.sanitize_image(b"image", "test.png")
        self.assertEqual(error.exception.code, "image_unavailable")
        self.assertNotIn("private", str(error.exception))
        with self.assertRaises(self.ocr.OcrError) as error:
            self.ocr.sanitize_image(sample_image(size=(5000, 5000)), "test.png")
        self.assertEqual(error.exception.status, 413)

    def test_transport_timeout_redirect_and_malformed_responses_are_safe(self):
        import urllib.error
        config = SimpleNamespace(api_key="synthetic-secret", base_url="https://api.deepseek.com", timeout_seconds=5)
        class Opener:
            def __init__(self, output): self.output = output
            def open(self, *args, **kwargs):
                if isinstance(self.output, Exception): raise self.output
                return io.BytesIO(self.output)
        for output, status in ((TimeoutError("private"), 504), (urllib.error.URLError(TimeoutError("private")), 504), (b"secret non-json", 502), (b"x"*(1024*1024+1), 502)):
            with self.subTest(status=status), patch.object(self.ocr, "load_deepseek_config", return_value=config), patch.object(self.ocr.urllib.request, "build_opener", return_value=Opener(output)), self.assertRaises(self.ocr.OcrError) as error:
                self.ocr.request_transcription(b"webp")
            self.assertEqual(error.exception.status, status)
            self.assertNotIn("private", str(error.exception))
        with self.assertRaises(self.ocr.OcrError):
            self.ocr.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.test")


if __name__ == "__main__":
    unittest.main()
