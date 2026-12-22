"""Profile-pending direct PIN registrations reuse canonical loan draft/submission."""

from pydantic import ValidationError as InputError

from app.core.exceptions import ValidationError
from app.features.customer.schemas import CompleteProfileRequest
from app.security.encryption import decrypt, encrypt

ALIASES = {
    "full_name": ("full_name", "full_name_as_per_pan_card", "applicant_name_as_per_pan_card"),
    "email": ("email", "email_address", "personal_email_id", "email_id", "personal_official_email_id"),
    "date_of_birth": ("date_of_birth", "dob"),
    "gender": ("gender",),
    "pan_number": ("pan_number", "pan", "pan_card_number"),
    "aadhaar_number": ("aadhaar_number", "aadhaar", "aadhaar_card_number"),
    "line1": ("address_line_1", "address_line1", "current_residential_address_with_pin_code"),
    "line2": ("address_line_2", "address_line2"),
    "city": ("city",),
    "state": ("state",),
    "pincode": ("pincode", "pin_code"),
    "country": ("country",),
}
SENSITIVE = ("pan_number", "aadhaar_number")


def integrated(application):
    return (
        application.submission_source in {"customer_portal", "qr_customer", "partner_link"}
        and application.product_category == "loan"
        and not application.lead_id
    )


def save_pending(old, values):
    result = dict(old or {})
    for key in ALIASES:
        value = values.get(key)
        if value not in (None, ""):
            if not isinstance(value, str):
                raise ValidationError("Check the application profile details.")
            result[key] = encrypt(value) if key in SENSITIVE else value
        elif key not in SENSITIVE:
            result.pop(key, None)
    return result


def public_pending(application):
    if not integrated(application) or application.customer_id:
        return None
    values = application.pending_profile or {}
    return {
        **{k: v for k, v in values.items() if k not in SENSITIVE},
        **{f"has_{k}": bool(values.get(k)) for k in SENSITIVE},
    }


def profile(application, schema, supplied):
    from app.features.customer.field_validation import is_field_visible

    values = dict(application.pending_profile or {})
    for key in SENSITIVE:
        if values.get(key):
            values[key] = decrypt(values[key])
    # Submitted product fields win only when explicitly present in the stored,
    # visible schema; co-applicant/labels/arbitrary input never supply identity.
    fields = {field.key: field for field in schema.fields if not field.hidden}
    for target, aliases in ALIASES.items():
        for alias in aliases:
            if alias in fields and is_field_visible(fields[alias], application.form_data):
                value = application.form_data.get(alias)
                if value not in (None, ""):
                    values[target] = value
                    break
    if supplied:
        for key, value in supplied.model_dump(exclude_none=True).items():
            if key not in values and value not in (None, ""):
                values[key] = value
    if not str(values.get("full_name", "")).strip():
        raise ValidationError("Full Name is required in your application details.")
    if isinstance(values.get("gender"), str) and values["gender"].casefold() in {"male", "female", "other"}:
        values["gender"] = values["gender"].casefold()
    address = {
        key: values.pop(key)
        for key in ("line1", "line2", "city", "state", "pincode", "country")
        if values.get(key)
    }
    if address:
        # Existing profile setup permits unknown address components as empty text.
        # Keep a supplied residential address verbatim; never guess its city/PIN.
        for component in ("line1", "city", "state", "pincode"):
            address.setdefault(component, "")
        values["address"] = address
    try:
        return CompleteProfileRequest.model_validate(values)
    except InputError as exc:
        # Never return validation input values containing PAN/Aadhaar.
        fields = ", ".join(sorted({str(error["loc"][0]) for error in exc.errors()}))
        raise ValidationError(f"Check the application profile fields: {fields}.") from None
