from django.conf import settings
from django.core.exceptions import ValidationError


def validate_upload_size(upload):
    limit = getattr(settings, "MAX_IMAGE_UPLOAD_BYTES", 8 * 1024 * 1024)
    if upload and upload.size > limit:
        raise ValidationError(
            f"Image is too large. Please choose a file smaller than {limit // (1024 * 1024)} MB."
        )
    return upload
