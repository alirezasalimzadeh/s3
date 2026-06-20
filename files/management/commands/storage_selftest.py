"""
End-to-end storage self-test against the configured backend (MinIO or AWS S3).

Exercises the full real-world cycle and prints a pass/fail report:

    upload (image/pdf/video) -> object present in bucket -> presigned URL (HTTP 200)
    -> Range request (HTTP 206) -> oversize/disallowed rejected -> delete
    -> object gone from bucket (bucket sync verified)

Usage:
    python manage.py storage_selftest
    python manage.py storage_selftest --keep   # don't delete at the end
"""

import io
import urllib.error
import urllib.request

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand

from files import services, validators
from files.models import StoredFile

OKGREEN = "\033[92m"
FAIL = "\033[91m"
BOLD = "\033[1m"
END = "\033[0m"


def _png_bytes(color="blue", size=(16, 16)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _http(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


class Command(BaseCommand):
    help = "Run an end-to-end object-storage self-test (upload/list/sign/stream/delete)."

    def add_arguments(self, parser):
        parser.add_argument("--keep", action="store_true", help="Keep created files.")

    def handle(self, *args, **options):
        self.failures = 0
        User = get_user_model()
        user, _ = User.objects.get_or_create(
            username="selftest", defaults={"email": "selftest@example.com"}
        )

        self.stdout.write(BOLD + "\n== Object storage self-test ==" + END)

        created = []
        fixtures = [
            ("image", "sample.png", _png_bytes(), "image/png", StoredFile.Visibility.PRIVATE),
            ("image", "public.png", _png_bytes("green"), "image/png", StoredFile.Visibility.PUBLIC),
            ("pdf", "sample.pdf", b"%PDF-1.4\n%fake pdf body\n", "application/pdf",
             StoredFile.Visibility.PRIVATE),
            ("video", "sample.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 256,
             "video/mp4", StoredFile.Visibility.PRIVATE),
        ]

        for category, name, data, ctype, visibility in fixtures:
            sf = self._upload(user, name, data, ctype, visibility)
            created.append(sf)
            self._check_in_bucket(sf)
            self._check_url(sf)
            if category == "video":
                self._check_range(sf)

        self._check_rejections(user)

        self.stdout.write(BOLD + "\n-- Listing user's files --" + END)
        for sf in StoredFile.objects.filter(owner=user):
            self.stdout.write(f"  • {sf.original_filename}  [{sf.visibility}]  {sf.size_display()}")

        if not options["keep"]:
            self.stdout.write(BOLD + "\n-- Deleting + verifying bucket sync --" + END)
            for sf in created:
                key_storage = sf.file.storage
                name = sf.file.name
                sf.delete()
                gone = not key_storage.exists(name)
                self._report(f"object removed from bucket: {name}", gone)

        self.stdout.write("")
        if self.failures:
            self.stderr.write(FAIL + BOLD + f"SELF-TEST FAILED: {self.failures} check(s) failed." + END)
            raise SystemExit(1)
        self.stdout.write(OKGREEN + BOLD + "ALL CHECKS PASSED ✔" + END)

    # ---- steps -------------------------------------------------------------
    def _upload(self, user, name, data, ctype, visibility):
        upload = SimpleUploadedFile(name, data, content_type=ctype)
        category, _ = validators.validate_upload(upload)
        sf = StoredFile(
            owner=user,
            original_filename=name,
            content_type=ctype,
            size=upload.size,
            file_category=category,
            visibility=visibility,
        )
        sf.file = upload
        sf.save()
        self._report(f"uploaded {name} ({visibility}) -> bucket {sf.file.storage.bucket_name}", True)
        return sf

    def _check_in_bucket(self, sf):
        self._report(f"present in bucket: {sf.original_filename}", services.object_exists(sf))

    def _check_url(self, sf):
        url = sf.url(download=False)
        status, _, body = _http(url)
        ok = status == 200 and len(body) == sf.size
        kind = "public" if sf.is_public() else "presigned"
        self._report(f"{kind} URL returns 200 ({len(body)} bytes): {sf.original_filename}", ok)

    def _check_range(self, sf):
        url = sf.url(download=False)
        status, headers, body = _http(url, headers={"Range": "bytes=0-15"})
        crange = headers.get("Content-Range") or headers.get("content-range")
        ok = status == 206 and len(body) == 16 and bool(crange)
        self._report(f"Range request -> 206 + Content-Range ({crange})", ok)

    def _check_rejections(self, user):
        self.stdout.write(BOLD + "\n-- Validation (must reject) --" + END)
        bad_ext = SimpleUploadedFile("malware.exe", b"x", content_type="application/octet-stream")
        self._report("disallowed extension rejected", self._rejects(bad_ext))

        big = SimpleUploadedFile("huge.png", _png_bytes(), content_type="image/png")
        big.size = 999 * 1024 * 1024  # pretend it's huge
        self._report("oversize file rejected", self._rejects(big))

    @staticmethod
    def _rejects(upload):
        try:
            validators.validate_upload(upload)
            return False
        except ValidationError:
            return True

    # ---- reporting ---------------------------------------------------------
    def _report(self, label, ok):
        mark = OKGREEN + "PASS" + END if ok else FAIL + "FAIL" + END
        self.stdout.write(f"  [{mark}] {label}")
        if not ok:
            self.failures += 1
