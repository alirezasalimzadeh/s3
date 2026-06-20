"""
Upload validation: allowed extensions + per-category size limits.

Rules live in ``settings.FILE_CATEGORY_RULES`` so they can be tuned per
environment without code changes. These helpers are used both as model-field
validators and inside the DRF serializer (so the API returns clean 400s).
"""

import os

from django.conf import settings
from django.core.exceptions import ValidationError


def get_category_rules():
    return settings.FILE_CATEGORY_RULES


def extension_of(filename):
    """Lower-case extension without the dot, e.g. 'photo.JPG' -> 'jpg'."""
    return os.path.splitext(filename or "")[1].lower().lstrip(".")


def category_for_extension(ext):
    """Return the category ('image'/'pdf'/'video') for an extension, or None."""
    for category, rule in get_category_rules().items():
        if ext in rule["extensions"]:
            return category
    return None


def allowed_extensions():
    exts = []
    for rule in get_category_rules().values():
        exts.extend(rule["extensions"])
    return sorted(set(exts))


def validate_extension(filename):
    """Reject files whose extension is not in any allowed category."""
    ext = extension_of(filename)
    if category_for_extension(ext) is None:
        raise ValidationError(
            "Unsupported file type '.%(ext)s'. Allowed: %(allowed)s.",
            params={"ext": ext or "(none)", "allowed": ", ".join(allowed_extensions())},
            code="invalid_extension",
        )
    return ext


def validate_size(size, category):
    """Reject files larger than the category's configured maximum."""
    rule = get_category_rules().get(category)
    if rule is None:
        raise ValidationError("Unknown file category '%s'." % category, code="invalid_category")
    max_size = rule["max_size"]
    if size > max_size:
        raise ValidationError(
            "File is too large (%(size).1f MB). Max for %(cat)s is %(max).0f MB.",
            params={"size": size / (1024 * 1024), "cat": category, "max": max_size / (1024 * 1024)},
            code="file_too_large",
        )


def validate_upload(uploaded_file):
    """Full validation for an uploaded file object.

    Returns the resolved ``(category, extension)``. Raises ``ValidationError``
    on bad extension or oversize. Images are additionally verified with Pillow
    to catch files that lie about their extension.
    """
    ext = validate_extension(uploaded_file.name)
    category = category_for_extension(ext)
    validate_size(uploaded_file.size, category)

    if category == "image":
        _verify_image(uploaded_file)

    return category, ext


def _verify_image(uploaded_file):
    """Confirm an 'image' upload is actually a decodable image."""
    from PIL import Image, UnidentifiedImageError

    try:
        pos = uploaded_file.tell()
    except (OSError, ValueError):
        pos = 0
    try:
        uploaded_file.seek(0)
        Image.open(uploaded_file).verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError(
            "File is not a valid image.", code="invalid_image"
        ) from exc
    finally:
        try:
            uploaded_file.seek(pos)
        except (OSError, ValueError):
            pass


# Field-level validator (used on the model's FileField).
def validate_file_field(file):
    validate_upload(file)
