from pathlib import Path

from django.core.exceptions import ValidationError


MAX_DELIVERABLE_SIZE = 25 * 1024 * 1024
ALLOWED_DELIVERABLE_EXTENSIONS = {".pdf", ".docx", ".pptx", ".zip"}


def validate_deliverable_file(upload):
    extension = Path(upload.name).suffix.lower()
    if extension not in ALLOWED_DELIVERABLE_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_DELIVERABLE_EXTENSIONS))
        raise ValidationError(f"Unsupported file type. Allowed extensions: {allowed}.")
    if upload.size > MAX_DELIVERABLE_SIZE:
        raise ValidationError("Deliverable files must be 25 MB or smaller.")
