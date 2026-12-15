"""Shared input validation helpers."""

from juiceflow.utils.errors import ValidationError


def validate_nonempty(value: str, label: str, *, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be text")
    normalized = value.strip()
    if not normalized:
        raise ValidationError(f"{label} is required")
    if len(normalized) > max_length:
        raise ValidationError(f"{label} must be {max_length} characters or fewer")
    return normalized


def validate_optional_text(value: str | None, label: str, *, max_length: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be text")
    normalized = value.strip()
    if len(normalized) > max_length:
        raise ValidationError(f"{label} must be {max_length} characters or fewer")
    return normalized
