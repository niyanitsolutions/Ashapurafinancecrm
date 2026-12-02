"""DOB-only validation; application APIs retain date-only ISO strings."""

import re
from datetime import date
from typing import Any

from app.utils.datetime import now_ist


def is_dob_field(field: Any) -> bool:
    return bool(
        re.search(r"(^|_)dob($|_)", field.key, re.IGNORECASE)
        or re.search(r"\bdob\b", field.label, re.IGNORECASE)
        or re.search(r"date[ _-]*of[ _-]*birth|birth[ _-]*date", f"{field.key} {field.label}", re.IGNORECASE)
    )


def dob_error(value: Any) -> str | None:
    # Locale strings belong exclusively to the input UI, never the API/storage contract.
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return "Date of Birth must be a valid date in YYYY-MM-DD API format."
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return "Date of Birth must be a valid calendar date."
    if parsed > now_ist().date():
        return "Date of Birth cannot be in the future."
    return None
