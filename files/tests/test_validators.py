"""Unit tests for the validation rules (no storage/network needed)."""

import io

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from files import validators

MB = 1024 * 1024

RULES = {
    "image": {"extensions": ["jpg", "jpeg", "png", "webp"], "max_size": 10 * MB},
    "pdf": {"extensions": ["pdf"], "max_size": 25 * MB},
    "video": {"extensions": ["mp4", "mov"], "max_size": 500 * MB},
}


@override_settings(FILE_CATEGORY_RULES=RULES)
class ValidatorTests(SimpleTestCase):
    def test_extension_maps_to_category(self):
        self.assertEqual(validators.category_for_extension("png"), "image")
        self.assertEqual(validators.category_for_extension("pdf"), "pdf")
        self.assertEqual(validators.category_for_extension("mp4"), "video")
        self.assertIsNone(validators.category_for_extension("exe"))

    def test_disallowed_extension_rejected(self):
        with self.assertRaises(ValidationError):
            validators.validate_extension("malware.exe")

    def test_oversize_rejected(self):
        with self.assertRaises(ValidationError):
            validators.validate_size(11 * MB, "image")

    def test_within_limit_accepted(self):
        # Should not raise.
        validators.validate_size(5 * MB, "image")

    def test_pdf_passes_full_validation(self):
        f = SimpleUploadedFile("doc.pdf", b"%PDF-1.4 fake", content_type="application/pdf")
        category, ext = validators.validate_upload(f)
        self.assertEqual((category, ext), ("pdf", "pdf"))

    def test_fake_image_rejected(self):
        f = SimpleUploadedFile("evil.png", b"not really a png", content_type="image/png")
        with self.assertRaises(ValidationError):
            validators.validate_upload(f)

    def test_real_png_accepted(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buf, format="PNG")
        f = SimpleUploadedFile("ok.png", buf.getvalue(), content_type="image/png")
        category, ext = validators.validate_upload(f)
        self.assertEqual(category, "image")
