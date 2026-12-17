"""Structural VPA validation; never evidence of beneficiary ownership."""

import re

from app.core.exceptions import ValidationError

VPA_PATTERN = r"[a-z0-9][a-z0-9._-]*@[a-z0-9][a-z0-9.-]*"
VPA_MAX_LENGTH = 255


def normalize_upi(value):
    if not isinstance(value, str):
        raise ValidationError("Enter a UPI ID such as name@bank or mobilenumber@bank.")
    normalized = value.strip().lower()
    if len(normalized) > VPA_MAX_LENGTH or not re.fullmatch(VPA_PATTERN, normalized):
        raise ValidationError(
            "Enter a valid UPI ID with one @, a name or number and provider handle, without spaces (maximum 255 characters)."
        )
    return normalized
