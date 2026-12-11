from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


def validate_upload_size(upload, *, limit=None, label="File"):
    limit = limit or getattr(settings, "MAX_IMAGE_UPLOAD_BYTES", 8 * 1024 * 1024)
    if upload and upload.size > limit:
        raise ValidationError(
            f"{label} is too large. Please choose a file smaller than {limit // (1024 * 1024)} MB."
        )
    return upload


def validate_document_upload(upload):
    allowed_extensions = {"pdf", "doc", "docx", "jpg", "jpeg", "png", "txt"}
    validate_upload_size(
        upload,
        limit=getattr(settings, "MAX_DOCUMENT_UPLOAD_BYTES", 20 * 1024 * 1024),
        label="Document",
    )
    extension = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    if extension not in allowed_extensions:
        raise ValidationError(
            "Only PDF, DOC, DOCX, JPG, JPEG, PNG and TXT documents are supported."
        )

    upload.seek(0)
    header = upload.read(8)
    upload.seek(0)
    signatures = {
        "pdf": header.startswith(b"%PDF-"),
        "doc": header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
        "docx": header.startswith(b"PK\x03\x04"),
        "txt": True,
    }
    if extension in {"jpg", "jpeg", "png"}:
        try:
            with Image.open(upload) as probe:
                if probe.format not in {"JPEG", "PNG"}:
                    raise ValidationError("Upload a valid JPG, JPEG or PNG document.")
                probe.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            raise ValidationError("Upload a valid JPG, JPEG or PNG document.")
        finally:
            upload.seek(0)
    elif not signatures.get(extension, False):
        raise ValidationError("The selected file does not match its declared file type.")
    return upload
