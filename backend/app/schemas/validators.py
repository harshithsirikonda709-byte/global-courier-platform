"""Shared Pydantic validators for input sanitization and format enforcement."""

import re
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator

_PHONE_ALLOWED_RE = re.compile(r"^\+?[0-9\s\-()]+$")


def _normalize_optional_str(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def validate_phone_number(value: str | None) -> str | None:
    """Validate that a phone number contains 7-15 digits and no letters."""
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > 20 or not _PHONE_ALLOWED_RE.fullmatch(cleaned):
        raise ValueError("Phone number must contain only digits (optional leading +) and no letters")
    digits = sum(ch.isdigit() for ch in cleaned)
    if digits < 7 or digits > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits")
    return cleaned


PhoneNumber = Annotated[str, AfterValidator(validate_phone_number)]
OptionalPhoneNumber = Annotated[
    str | None,
    BeforeValidator(_normalize_optional_str),
    AfterValidator(validate_phone_number),
]
