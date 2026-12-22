"""Versioned Partner KYC with private encrypted storage and Owner-only review.

Application documents cannot be reused as KYC records: they require an Application
and expose staff review paths. These records belong solely to a Partner or agreement.
"""

import asyncio
import hashlib
import io
import json
import logging
import re
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import fitz
from PIL import Image
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.config.storage import get_storage_config
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.features.auth.models import User
from app.features.customer.field_validation import (
    is_field_visible,
    normalize_field_value,
    validate_field_value,
)
from app.features.customer.models import FormFieldDefinition
from app.features.referral_partner_management.kyc_schemas import (
    KycConfiguration,
    KycField,
    KycPublish,
    KycReview,
    KycSubmit,
)
from app.security.encryption import decrypt, decrypt_bytes, encrypt, encrypt_bytes
from app.services.storage.client import get_s3_client
from app.shared.audit_log import AuditLog
from app.utils.datetime import ensure_utc, utc_now
from app.utils.helpers import to_object_id

logger = logging.getLogger(__name__)

FILE_TYPES = {"file", "image", "pdf", "signature"}


def field_error(key, message):
    return ValidationError(message, details={"field_errors": {key: message}})


async def audit(db, session, actor, event, **metadata):
    entry = AuditLog(event_type=event, user_id=actor.require_id(), metadata=metadata)
    await db.audit_logs.insert_one(entry.model_dump(by_alias=True, exclude={"id"}), session=session)


async def notify(db, session, user_id, title, message, entity_id):
    # Use the existing notifications collection and recipient/read-state contract.
    await db.notifications.insert_one({
        "recipient_user_id": user_id, "notification_type": "partner_event", "category": "system",
        "title": title, "message": message, "entity_type": "partner", "entity_id": entity_id,
        "status": "unread", "read_at": None, "created_at": utc_now(), "updated_at": utc_now(),
        "is_deleted": False, "version": 1,
    }, session=session)


def public_row(row, exclude=()):
    if row is None:
        return None
    return {("id" if key == "_id" else key): (str(value) if key == "_id" else value)
            for key, value in row.items() if key not in {"answers_encrypted", "s3_key", "s3_version_id", *exclude}}


def baseline_current(row):
    baseline = (row or {}).get("approved_baseline") or {}
    return baseline.get("status") == "approved" and (not baseline.get("retention_until") or ensure_utc(baseline["retention_until"]) > utc_now())


def field_definition(field: KycField) -> FormFieldDefinition:
    kind = {"email": "text", "mobile": "text", "dropdown": "select", "radio": "select", "address": "textarea"}.get(field.field_type, field.field_type)
    validation = field.validation
    if field.field_type in {"email", "mobile"} and validation is None:
        from app.features.customer.models import FieldValidation

        validation = FieldValidation(format=field.field_type)
    return FormFieldDefinition(
        key=field.key, label=field.label, field_type=kind, required=field.required,
        options=field.options or None, visible_when=field.visible_when, validation=validation,
    )


def visible(field: KycField, answers):
    if field.hidden:
        return False
    # Visibility evaluation is shared with product forms; file fields have no scalar type.
    probe = FormFieldDefinition(key=field.key, label=field.label, field_type="text", visible_when=field.visible_when)
    return is_field_visible(probe, answers)


def pdf_structure(source: str) -> str:
    """Inspect PDF syntax, excluding literal/hex strings and comments (not metadata text)."""
    result = []
    index = 0
    while index < len(source):
        char = source[index]
        if char == "(":
            depth = 1
            index += 1
            while index < len(source) and depth:
                if source[index] == "\\":
                    index += 2
                    continue
                if source[index] == "(":
                    depth += 1
                elif source[index] == ")":
                    depth -= 1
                index += 1
            result.append(" ")
        elif char == "%":
            end = source.find("\n", index)
            index = len(source) if end == -1 else end + 1
        elif char == "<" and source[index:index + 2] != "<<":
            end = source.find(">", index)
            index = len(source) if end == -1 else end + 1
            result.append(" ")
        elif source[index:index + 2] == "<<":
            result.append("<<")
            index += 2
        else:
            result.append(char)
            index += 1
    return re.sub(r"#([0-9a-fA-F]{2})", lambda match: chr(int(match[1], 16)), "".join(result))


def validate_file(data: bytes, claimed_type: str, password: str | None, *, agreement=False):
    """Decode rather than trusting extension/MIME; strip image metadata/PDF passwords."""
    if data.startswith(b"%PDF-"):
        if claimed_type != "application/pdf":
            raise ValidationError("File MIME does not match its content.")
        try:
            with fitz.open(stream=data, filetype="pdf") as document:
                if document.is_repaired:
                    raise ValidationError("Malformed PDF document. Export a fresh PDF and retry.")
                if document.needs_pass and (not password or not document.authenticate(password)):
                    raise ValidationError("A valid PDF password is required.")
                if not 1 <= document.page_count <= 30:
                    raise ValidationError("Upload a PDF with between 1 and 30 pages.")
                # Inspect decompressed object dictionaries too; raw-byte scanning
                # alone misses actions hidden in compressed object streams.
                for xref in range(1, document.xref_length()):
                    if re.search(r"/(?:JavaScript|JS|Launch|EmbeddedFile|RichMedia|XFA)\b|/S\s*/(?:GoToR|GoToE|SubmitForm|ImportData|Rendition)\b", pdf_structure(document.xref_object(xref))):
                        raise ValidationError("Active or embedded PDF content is not accepted.")
                for page in document:
                    for link in page.get_links():
                        if link.get("kind") not in {fitz.LINK_GOTO, fitz.LINK_NAMED} and (link.get("kind") != fitz.LINK_URI or urlsplit(link.get("uri", "")).scheme.lower() not in {"https", "http", "mailto"}):
                            raise ValidationError("Unsafe PDF links and actions are not accepted.")
                        # Scanner and editor PDFs can contain ordinary navigation links.
                        # Keep their printed text, but store no clickable actions.
                        page.delete_link(link)
                # Preserve annotation/widget appearances without retaining their actions.
                document.bake(annots=True, widgets=True)
                document.xref_set_key(document.pdf_catalog(), "OpenAction", "null")
                for xref in range(1, document.xref_length()):
                    if "AA" in document.xref_get_keys(xref):
                        document.xref_set_key(xref, "AA", "null")
                return document.tobytes(encryption=fitz.PDF_ENCRYPT_NONE, garbage=4, deflate=True), "application/pdf"
        except (fitz.FileDataError, RuntimeError, ValueError) as exc:
            raise ValidationError("Invalid PDF document.") from exc
    try:
        with Image.open(io.BytesIO(data)) as picture:
            detected = {"JPEG": "image/jpeg", "PNG": "image/png"}.get(picture.format)
            if not detected or detected != claimed_type or picture.width * picture.height > 20_000_000:
                raise ValidationError("Upload a valid JPEG or PNG image under 20 megapixels.")
            picture.load()
            output = io.BytesIO()
            rgba = picture.convert("RGBA")
            flattened = Image.new("RGB", picture.size, "white")
            flattened.paste(rgba, mask=rgba.getchannel("A"))
            flattened.save(output, format="JPEG" if detected == "image/jpeg" else "PNG")
            return output.getvalue(), detected
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("Invalid image file.") from exc


class PartnerKycService:
    def __init__(self, db):
        self.db = db

    async def archive_approved(self, row, actor, session):
        """Automatically preserve legacy approved values lacking an immutable snapshot."""
        if not row.get("answers_encrypted"):
            return
        existing = await self.db.partner_kyc_submissions.find_one({"partner_id": row["partner_id"], "answers_encrypted": row["answers_encrypted"], "form_version_id": row.get("form_version_id")}, session=session)
        if existing:
            return
        metadata = []
        for document_id in row.get("document_ids", {}).values():
            document = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "partner_id": row["partner_id"]}, session=session)
            if document:
                metadata.append(public_row(document))
        snapshot = {key: value for key, value in row.items() if key not in {"_id", "approved_baseline"}}
        number = await self.db.partner_kyc_submissions.count_documents({"partner_id": row["partner_id"]}, session=session)
        snapshot.update(compatibility_snapshot=True, approved_revision=row["version"], submission_number=number + 1, submitted_at=row.get("submitted_at") or row.get("reviewed_at") or row.get("created_at") or utc_now(), document_metadata=metadata)
        await self.db.partner_kyc_submissions.insert_one(snapshot, session=session)
        await audit(self.db, session, actor, "partner_kyc_approved_baseline_archived", partner_id=row["partner_id"], approved_revision=row["version"])

    async def begin_update(self, actor, version):
        """Keep an encrypted approved baseline while the existing form edits a candidate."""
        async with await self.db.client.start_session() as session, session.start_transaction():
            partner = await self.partner(actor, session=session)
            pid = str(partner["_id"])
            row = await self.db.partner_kyc.find_one({"partner_id": pid, "version": version, "status": "approved"}, session=session)
            if not row or partner["approval_status"] == "deactivated":
                raise ConflictError("Approved KYC changed. Reload before starting an update.")
            if row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now():
                raise ConflictError("Expired KYC requires renewal.")
            await self.archive_approved(row, actor, session)
            baseline = {key: value for key, value in row.items() if key not in {"_id", "approved_baseline"}}
            result = await self.db.partner_kyc.update_one({"_id": row["_id"], "version": version, "status": "approved"}, {"$set": {"approved_baseline": baseline, "status": "pending", "has_draft_changes": True, "updated_at": utc_now()}, "$inc": {"version": 1}}, session=session)
            if result.modified_count != 1:
                raise ConflictError("KYC changed concurrently.")
            await audit(self.db, session, actor, "partner_kyc_update_started", partner_id=pid, approved_revision=version)
        return await self.get(actor)

    async def partner(self, actor: User, partner_id: str | None = None, *, session=None):
        if actor.role not in {"owner", "referral_partner"}:
            raise ForbiddenError("Partner KYC is restricted to the Partner and Owner.")
        query: dict[str, Any] = {"is_deleted": False}
        if actor.role == "owner":
            if not partner_id:
                raise ValidationError("Select a Partner.")
            query["_id"] = to_object_id(partner_id)
        else:
            query["user_id"] = actor.require_id()
            if partner_id:
                query["_id"] = to_object_id(partner_id)
        row = await self.db.referral_partners.find_one(query, session=session)
        if not row:
            raise NotFoundError("Partner not found.")
        return row

    async def configuration(self, version_id=None, *, session=None):
        query = {"_id": to_object_id(version_id)} if version_id else {"published": True}
        row = await self.db.partner_kyc_forms.find_one(query, sort=[("form_version", -1)], session=session)
        if not row:
            raise ConflictError("The Owner must publish a Partner KYC form and agreements first.")
        from app.features.referral_partner_management.kyc_schemas import default_fields

        fields = list(row["fields"])
        if not any(item["key"] == "upi_id" for item in fields):
            upi = next(item for item in default_fields() if item.key == "upi_id")
            fields.append(upi.model_dump())
        return {**row, "fields": fields}

    async def publish(self, config: KycConfiguration, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can publish Partner KYC configuration.")
        if not config.retention_policy_approved:
            raise ValidationError("Approve the retention policy before publishing.")
        if config.agreement_required and not config.agreement_ids:
            raise ValidationError("Upload a valid agreement PDF before publishing when agreement is required.")
        if not config.agreement_required:
            config = config.model_copy(update={"agreement_ids": []})
        # Older callers remain compatible; the Owner UI supplies both fields.
        request_key = str(config.request_key) if isinstance(config, KycPublish) and config.request_key else None
        expected = config.base_form_version_id if isinstance(config, KycPublish) else None
        check_base = isinstance(config, KycPublish) and "base_form_version_id" in config.model_fields_set
        data = config.model_dump(exclude={"request_key", "base_form_version_id"})
        fingerprint = hashlib.sha256(json.dumps({"configuration": data, "base": expected}, sort_keys=True).encode()).hexdigest()
        phase = "receipt_lookup"

        async def receipt_result(session=None):
            if request_key:
                prior = await self.db.partner_kyc_publish_requests.find_one({"_id": request_key}, session=session)
                if prior:
                    if prior["fingerprint"] != fingerprint or prior["actor_id"] != actor.require_id():
                        raise ConflictError("This publish request key was already used for different configuration. Start a new publish operation.")
                    return public_row(await self.configuration(prior["form_id"], session=session))
            return None

        async def persist(session):
            nonlocal phase
            phase = "receipt_lookup"
            prior = await receipt_result(session)
            if prior is not None:
                return prior
            active = await self.db.partner_kyc_forms.find_one({"published": True}, sort=[("form_version", -1)], session=session)
            if check_base and expected != (str(active["_id"]) if active else None):
                raise ConflictError("A newer KYC configuration was published. Load the current version, review your changes, and publish again.")
            agreement_filenames = {}
            for document_id in config.agreement_ids:
                document = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "kind": "agreement", "content_type": "application/pdf", "is_deleted": False}, session=session)
                if not document or document.get("purged_at"):
                    raise ValidationError("An agreement document is unavailable.")
                agreement_filenames[document_id] = document.get("filename", "Agreement PDF")
            # Reconcile a missing/stale counter without touching immutable versions.
            latest = await self.db.partner_kyc_forms.find_one({}, sort=[("form_version", -1)], session=session)
            phase = "version_counter"
            await self.db.counters.update_one({"_id": "partner_kyc_form"}, {"$max": {"seq": latest["form_version"] if latest else 0}}, upsert=True, session=session)
            sequence = await self.db.counters.find_one_and_update({"_id": "partner_kyc_form"}, {"$inc": {"seq": 1}}, return_document=ReturnDocument.AFTER, session=session)
            row = {**data, "agreement_filenames": agreement_filenames, "published": True, "form_version": sequence["seq"], "created_at": utc_now(), "created_by": actor.require_id()}
            phase = "immutable_version"
            result = await self.db.partner_kyc_forms.insert_one(row, session=session)
            if request_key:
                phase = "publish_receipt"
                await self.db.partner_kyc_publish_requests.insert_one({"_id": request_key, "fingerprint": fingerprint, "actor_id": actor.require_id(), "form_id": str(result.inserted_id)}, session=session)
            if config.agreement_ids:
                await self.db.partner_agreement_notification_jobs.insert_one({"_id": str(result.inserted_id), "form_version_id": str(result.inserted_id), "last_partner_id": None, "status": "pending", "created_at": utc_now()}, session=session)
            phase = "publication_audit"
            await audit(self.db, session, actor, "partner_kyc_form_published", form_id=str(result.inserted_id), form_version=sequence["seq"])
            phase = "commit"
            return public_row(row)

        from app.features.referral_partner_management.kyc_publish_transaction import (
            publish_transaction,
        )

        # Retry commit on the same transaction; receipts recover later transport retries.
        try:
            completed = await receipt_result()
            if completed is not None:
                return completed
            async with await self.db.client.start_session() as session:
                return await publish_transaction(session, persist)
        except DuplicateKeyError as exc:
            fields = sorted((exc.details or {}).get("keyPattern", {}).keys())
            logger.warning("partner_kyc_publish_constraint operation=%s phase=%s code=%s fields=%s", request_key, phase, exc.code, fields)
            # Do not label a persistent unique-index failure as an active publisher.
            # No document values/keys (which can contain private data) are disclosed.
            raise ConflictError(
                "KYC publication was blocked by a database uniqueness constraint. The draft is preserved; review the conflicting index before retrying.",
                details={"retry_same_request": False, "database_code": exc.code, "conflicting_fields": fields},
            ) from exc
        except PyMongoError as exc:
            code = getattr(exc, "code", None)
            logger.warning("partner_kyc_publish_database_error operation=%s phase=%s code=%s error_type=%s", request_key, phase, code, type(exc).__name__)
            if request_key and exc.has_error_label("UnknownTransactionCommitResult"):
                try:
                    confirmed = await receipt_result()
                    if confirmed is not None:
                        return confirmed
                except PyMongoError:
                    pass  # Outcome remains unknown; retain the original operation key.
            if exc.has_error_label("TransientTransactionError") or exc.has_error_label("UnknownTransactionCommitResult"):
                raise ConflictError(
                    "KYC publication could not yet be confirmed. Retry this same publish operation; the saved receipt prevents duplicate versions.",
                    details={"retry_same_request": True, "database_code": code},
                ) from exc
            raise AppError("KYC publication failed. The draft is preserved; retry after the database issue is resolved.", details={"retry_same_request": False, "database_code": code}) from exc

    async def draft_slots(self, pid, state, *, session=None):
        draft = await self.db.partner_kyc_drafts.find_one({"_id": pid}, session=session)
        if draft is not None:
            return draft
        # Compatibility for uploads made before persistent draft slots existed.
        # Infer the same latest pending replacement the prior UI recovered, without
        # rewriting historical upload or submission records.
        if state and state["status"] not in {"pending", "rejected", "reupload_required"}:
            return {"document_ids": {}}
        rows = await self.db.partner_kyc_documents.find({"partner_id": pid, "kind": "kyc", "review_status": "pending", "is_deleted": False}, session=session).sort([("created_at", -1), ("_id", -1)]).to_list(None)
        if not rows:
            return {"document_ids": {}}
        form = await self.configuration((state or {}).get("form_version_id"), session=session)
        fields = {item["key"]: item for item in form["fields"]}
        slots = {}
        current = (state or {}).get("document_ids", {})
        for document in rows:
            key = document["field_key"]
            field = fields.get(key)
            if key in slots or not field or document.get("form_version_id") != str(form["_id"]) or document.get("purged_at"):
                continue
            if document.get("retention_until") and ensure_utc(document["retention_until"]) <= utc_now():
                continue
            if document["content_type"] not in field["allowed_types"] or document.get("file_size_bytes", 0) > field["max_size_mb"] * 1024 * 1024:
                continue
            if current.get(key) != str(document["_id"]) and (not current.get(key) or document.get("replaces_document_id") == current[key]):
                slots[key] = str(document["_id"])
        return {"document_ids": slots}

    async def get(self, actor, partner_id=None):
        partner = await self.partner(actor, partner_id)
        row = await self.db.partner_kyc.find_one({"partner_id": str(partner["_id"])})
        result = public_row(row, exclude={"approved_baseline"}) if row else {"version": 1, "status": "pending", "document_ids": {}, "accepted_agreement_ids": []}
        baseline = (row or {}).get("approved_baseline")
        result["has_approved_baseline"] = bool(baseline)
        result["approved_baseline_current"] = bool(baseline_current(row))
        expired = row and row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now()
        result["answers"] = json.loads(decrypt(row["answers_encrypted"])) if row and row.get("answers_encrypted") and not expired else {}
        if expired:
            result.update(status="pending", document_ids={}, required_document_ids=[])
        if result["answers"].get("account_number"):
            result["answers"]["account_number"] = "****" + result["answers"]["account_number"][-4:]
            result["answers"]["confirm_account_number"] = result["answers"]["account_number"]
        if result["answers"].get("pan_number"):
            result["answers"]["pan_number"] = "*****" + result["answers"]["pan_number"][-5:]
        result["identity"] = {key: partner.get(key) for key in ("full_name", "mobile", "email")}
        result["account_status"] = partner["approval_status"]
        result["partner_id"] = str(partner["_id"])
        pid = str(partner["_id"])
        latest = await self.db.partner_kyc_submissions.find_one({"partner_id": pid}, sort=[("submitted_at", -1), ("_id", -1)])
        draft = await self.draft_slots(pid, row)
        result["submission_number"] = await self.db.partner_kyc_submissions.count_documents({"partner_id": pid})
        result["submission_id"] = str(latest["_id"]) if latest else None
        result["submitted_document_ids"] = row.get("document_ids", {}) if row and row["status"] == "approved" else (latest or {}).get("document_ids", {})
        draft_ids = (draft or {}).get("document_ids", {})
        draft_rows = await self.db.partner_kyc_documents.find({"partner_id": pid, "_id": {"$in": [to_object_id(value) for value in draft_ids.values()]}, "is_deleted": False}).to_list(100)
        valid_drafts = {str(document["_id"]) for document in draft_rows if not document.get("purged_at") and (not document.get("retention_until") or ensure_utc(document["retention_until"]) > utc_now())}
        result["draft_document_ids"] = {key: value for key, value in draft_ids.items() if value in valid_drafts}
        if actor.role == "owner":
            result["document_ids"] = result["submitted_document_ids"]
            if not latest:
                result["form_version_id"] = None
                result["answers"] = {}
        else:
            result["document_ids"] = {**result.get("document_ids", {}), **result["draft_document_ids"]}
        current_ids = list(result.get("document_ids", {}).values())
        documents = await self.db.partner_kyc_documents.find({"partner_id": pid, "_id": {"$in": [to_object_id(value) for value in current_ids]}, "is_deleted": False}).to_list(100)
        result["documents"] = [public_row(document) for document in documents]
        submitted_ids = list(result["submitted_document_ids"].values())
        submitted = await self.db.partner_kyc_documents.find({"partner_id": pid, "_id": {"$in": [to_object_id(value) for value in submitted_ids]}, "is_deleted": False}).to_list(100)
        result["submitted_documents"] = [public_row(document) for document in submitted]
        if actor.role == "owner" and latest and result["status"] != "approved":
            result["form_version_id"] = latest["form_version_id"]
            result["answers"] = json.loads(decrypt(latest["answers_encrypted"])) if latest.get("answers_encrypted") and not expired else {}
            for key in ("account_number", "confirm_account_number"):
                if result["answers"].get(key):
                    result["answers"][key] = "****" + result["answers"][key][-4:]
            if result["answers"].get("pan_number"):
                result["answers"]["pan_number"] = "*****" + result["answers"]["pan_number"][-5:]
        history = await self.db.audit_logs.find({"metadata.partner_id": str(partner["_id"]), "event_type": {"$regex": "^partner_kyc"}}).sort("created_at", -1).limit(100).to_list(100)
        if baseline:
            baseline_expired = baseline.get("retention_until") and ensure_utc(baseline["retention_until"]) <= utc_now()
            before = json.loads(decrypt(baseline["answers_encrypted"])) if baseline.get("answers_encrypted") and not baseline_expired else {}
            after = json.loads(decrypt(row["answers_encrypted"]))
            def masked(key, value):
                if value is None:
                    return None
                if key in {"account_number", "confirm_account_number", "pan_number", "aadhaar_number"}:
                    return "****" + str(value)[-4:]
                return value
            result["changed_fields"] = [{"key": key, "before": masked(key, before.get(key)), "after": masked(key, after.get(key))} for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)]
            result["changed_documents"] = [key for key in sorted(set(baseline.get("document_ids", {})) | set(row.get("document_ids", {}))) if baseline.get("document_ids", {}).get(key) != row.get("document_ids", {}).get(key)]
        result["history"] = [public_row(event) for event in history]
        if row:
            form = await self.configuration(row["form_version_id"])
            answers = json.loads(decrypt(row["answers_encrypted"])) if row.get("answers_encrypted") and not expired else {}
            required = [KycField.model_validate(item) for item in form["fields"] if item["required"]]
            required = [field for field in required if visible(field, answers)]
            filled = sum(bool(result.get("document_ids", {}).get(field.key)) if field.field_type in FILE_TYPES else answers.get(field.key) is not None and answers.get(field.key) != "" and answers.get(field.key) is not False for field in required)
            result["completion_percentage"] = round(100 * filled / len(required)) if required else 100
        else:
            result["completion_percentage"] = 0
        return result

    async def submission_view(self, snapshot, number):
        """Project immutable submission metadata plus append-only review evidence."""
        pid = snapshot["partner_id"]
        result = public_row(snapshot)
        result["submission_number"] = snapshot.get("submission_number", number)
        if "document_metadata" in snapshot:
            documents = [dict(item) for item in snapshot["document_metadata"]]
        else:
            rows = await self.db.partner_kyc_documents.find({"partner_id": pid, "_id": {"$in": [to_object_id(value) for value in snapshot.get("document_ids", {}).values()]}}).to_list(100)
            documents = [{**public_row(item), "review_status": "pending", "review_reason": "", "reviewed_at": None, "reviewed_by": None} for item in rows]
        later = await self.db.partner_kyc_submissions.find_one({"partner_id": pid, "submitted_at": {"$gt": snapshot["submitted_at"]}}, sort=[("submitted_at", 1)])
        query = {"metadata.partner_id": pid, "event_type": {"$in": ["partner_kyc_document_reviewed", "partner_kyc_reviewed"]}, "$or": [{"metadata.submission_id": str(snapshot["_id"])}, {"metadata.submission_id": {"$exists": False}}]}
        if later:
            query["created_at"] = {"$lt": later["submitted_at"]}
        async for event in self.db.audit_logs.find(query).sort([("created_at", 1), ("_id", 1)]):
            metadata = event["metadata"]
            if event["event_type"] == "partner_kyc_document_reviewed":
                for document in documents:
                    if document["id"] == metadata["document_id"]:
                        document.update(review_status=metadata.get("review_status", {"approve": "approved", "reject": "rejected", "reupload_required": "reupload_required"}[metadata["action"]]), review_reason=metadata.get("reason", ""), reviewed_at=event["created_at"], reviewed_by=event.get("user_id"))
                if metadata["action"] != "approve" and event["created_at"] >= snapshot["submitted_at"]:
                    result["status"] = "reupload_required"
            elif event["created_at"] >= snapshot["submitted_at"]:
                result.update(status=metadata["status"], review_reason=metadata.get("reason", ""), reviewed_at=event["created_at"], reviewed_by=event.get("user_id"))
        result["documents"] = documents
        result.pop("document_metadata", None)
        return result

    async def sensitive_review_values(self, partner_id, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can reveal KYC review values.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            await self.partner(actor, partner_id, session=session)
            row = await self.db.partner_kyc_submissions.find_one({"partner_id": partner_id}, sort=[("submitted_at", -1), ("_id", -1)], session=session)
            if not row or not row.get("answers_encrypted") or row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now():
                raise NotFoundError("KYC has not been submitted.")
            answers = json.loads(decrypt(row["answers_encrypted"]))
            await audit(self.db, session, actor, "partner_kyc_sensitive_review_accessed", partner_id=partner_id)
        return {key: answers.get(key) for key in ("account_number", "pan_number")}

    async def save(self, payload: KycSubmit, actor, *, submit: bool):
        async with await self.db.client.start_session() as session, session.start_transaction():
            partner = await self.partner(actor, session=session)
            pid = str(partner["_id"])
            if partner["approval_status"] == "deactivated":
                raise ForbiddenError("This Partner account is suspended.")
            old = await self.db.partner_kyc.find_one({"partner_id": pid}, session=session)
            expired = old and old.get("retention_until") and ensure_utc(old["retention_until"]) <= utc_now()
            if old and (old["version"] != payload.version or not expired and old["status"] not in {"pending", "reupload_required", "rejected"}):
                raise ConflictError("KYC changed or is locked for review. Reload before editing.")
            if not old and payload.version != 1:
                raise ConflictError("Reload the KYC form.")
            if submit:
                # Serialize the active-version check with configuration publication.
                await self.db.counters.update_one({"_id": "partner_kyc_form"}, {"$inc": {"submission_fence": 1}}, upsert=True, session=session)
                active = await self.configuration(session=session)
                if str(active["_id"]) != payload.form_version_id:
                    raise ConflictError("A new KYC configuration is available. Review and apply the updated form before submitting.")
            form = await self.configuration(payload.form_version_id, session=session)
            answers = dict(payload.answers)
            from app.features.referral_partner_management.upi import normalize_upi

            if submit or answers.get("upi_id"):
                try:
                    answers["upi_id"] = normalize_upi(answers.get("upi_id"))
                except ValidationError as exc:
                    raise field_error("upi_id", exc.message) from exc
            prior = json.loads(decrypt(old["answers_encrypted"])) if old and old.get("answers_encrypted") and not expired else {}
            for key in ("account_number", "pan_number"):
                if str(answers.get(key, "")).startswith("*"):
                    answers[key] = prior.get(key)
                    if key == "account_number":
                        answers["confirm_account_number"] = prior.get(key)
            for key in ("full_name", "mobile"):
                if answers.get(key, partner[key]) != partner[key]:
                    raise ValidationError("Account name and mobile cannot be changed through KYC.")
                answers[key] = partner[key]
            if partner.get("email"):
                if answers.get("email", partner["email"]) != partner["email"]:
                    raise ValidationError("Existing account email cannot be overwritten through KYC.")
                answers["email"] = partner["email"]
            if answers.get("same_address"):
                answers["permanent_address"] = answers.get("current_address")
            if len(json.dumps(answers)) > 50_000:
                raise ValidationError("KYC answers are too large.")
            fields = [KycField.model_validate(field) for field in form["fields"]]
            allowed = {field.key for field in fields}
            if set(answers) - allowed or set(payload.document_ids) - allowed:
                raise ValidationError("KYC contains unknown fields.")
            required_documents = []
            for field in fields:
                if not visible(field, answers):
                    continue
                if field.field_type in FILE_TYPES:
                    document_id = payload.document_ids.get(field.key)
                    document = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "partner_id": pid, "field_key": field.key, "kind": "kyc", "is_deleted": False}, session=session) if document_id else None
                    if document and document.get("form_version_id") != payload.form_version_id:
                        source = await self.configuration(document["form_version_id"], session=session)
                        source_field = next((item for item in source["fields"] if item["key"] == field.key), None)
                        if (not source_field or source_field["field_type"] != field.field_type
                                or document["content_type"] not in field.allowed_types
                                or document.get("file_size_bytes", 0) > field.max_size_mb * 1024 * 1024
                                or field.field_type in {"image", "signature"} and not document["content_type"].startswith("image/")
                                or field.field_type == "pdf" and document["content_type"] != "application/pdf"):
                            document = None
                    if document_id and (not document or document.get("purged_at") or document.get("retention_until") and ensure_utc(document["retention_until"]) <= utc_now()):
                        raise field_error(field.key, f"Invalid or incompatible document: {field.label}. Upload a replacement.")
                    if submit and field.required and (not document or document["review_status"] in {"rejected", "reupload_required"}):
                        raise field_error(field.key, f"Upload {field.label} before submitting.")
                    if field.required and document:
                        required_documents.append(document_id)
                elif submit or answers.get(field.key) not in (None, ""):
                    value = answers.get(field.key)
                    if field.field_type == "checkbox" and value is not None and type(value) is not bool:
                        raise field_error(field.key, f"{field.label} must be an explicit checkbox choice.")
                    if value is not None and not isinstance(value, (str, int, float, bool)):
                        raise field_error(field.key, f"Invalid value for {field.label}.")
                    if value not in (None, "") and field.field_type == "number":
                        try:
                            if not Decimal(str(value)).is_finite():
                                raise InvalidOperation
                        except InvalidOperation as exc:
                            raise field_error(field.key, f"{field.label} must be a finite number.") from exc
                    if value not in (None, "") and field.field_type == "date":
                        try:
                            date.fromisoformat(str(value))
                        except ValueError as exc:
                            raise field_error(field.key, f"{field.label} must be a valid date.") from exc
                    definition = field_definition(field)
                    answers[field.key] = normalize_field_value(definition, answers.get(field.key))
                    error = validate_field_value(definition, answers.get(field.key))
                    if error:
                        raise field_error(field.key, error)
            if submit:
                if not re.fullmatch(r"\d{9,18}", str(answers.get("account_number", ""))) or answers.get("account_number") != answers.get("confirm_account_number"):
                    raise field_error("confirm_account_number", "Bank account numbers must match and contain 9 to 18 digits.")
                if form["aadhaar_format"] != "either" and answers.get("aadhaar_type") != form["aadhaar_format"]:
                    raise field_error("aadhaar_type", "Use the Owner-configured Aadhaar document format.")
                if answers.get("consent") is not True:
                    raise field_error("consent", "Informed consent is required.")
                if set(payload.accepted_agreement_ids) != set(form["agreement_ids"]):
                    raise field_error("agreements", "Accept every agreement for this form version.")
                for document_id in form["agreement_ids"]:
                    if not await self.db.partner_agreement_views.find_one({"partner_id": pid, "document_id": document_id}, session=session):
                        raise field_error("agreements", "Open each agreement before accepting it.")
            # Upload slots and submission share a transaction fence, preventing a
            # simultaneous replacement from silently attaching the wrong file.
            draft = await self.db.partner_kyc_drafts.find_one({"_id": pid}, session=session)
            for field_key, document_id in (draft or {}).get("document_ids", {}).items():
                if field_key in payload.document_ids and payload.document_ids[field_key] != document_id:
                    raise ConflictError("A newer draft upload exists. Reload before submitting.")
            count = await self.db.partner_kyc_submissions.count_documents({"partner_id": pid}, session=session)
            status = "submitted" if submit else (old["status"] if old and old["status"] in {"rejected", "reupload_required"} else "pending")
            now = utc_now()
            data = {
                "partner_id": pid, "status": status, "version": payload.version + 1,
                "form_version_id": payload.form_version_id, "form_version": form["form_version"],
                "answers_encrypted": encrypt(json.dumps(answers)), "document_ids": payload.document_ids,
                "required_document_ids": required_documents, "accepted_agreement_ids": payload.accepted_agreement_ids,
                "updated_at": now, "submitted_at": now if submit else (old or {}).get("submitted_at"),
                "retention_until": now + timedelta(days=form["retention_days"]),
                "retention_purged_at": None,
            }
            data["has_draft_changes"] = not submit
            if submit:
                data.update(review_reason="", reviewed_at=None, reviewed_by=None, verified_fields=[])
                data["submitted_document_ids"] = payload.document_ids
                data["submission_number"] = count + 1
            if old:
                result = await self.db.partner_kyc.update_one({"_id": old["_id"], "version": payload.version}, {"$set": data}, session=session)
                if result.modified_count != 1:
                    raise ConflictError("KYC changed concurrently.")
            else:
                await self.db.partner_kyc.insert_one({**data, "created_at": now, "is_deleted": False}, session=session)
            await self.db.referral_partners.update_one({"_id": partner["_id"]}, {"$set": {"kyc_status": "approved" if baseline_current(old) else status, "updated_at": now}, "$inc": {"version": 1}}, session=session)
            if submit:
                document_metadata = []
                for document_id in payload.document_ids.values():
                    document = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "partner_id": pid}, session=session)
                    if count and document_id in (old or {}).get("submitted_document_ids", (old or {}).get("document_ids", {})).values():
                        await self.db.partner_kyc_documents.update_one({"_id": document["_id"]}, {"$inc": {"version": 1}}, session=session)
                        document["version"] += 1
                    document_metadata.append({**public_row(document), "label": next((field.label for field in fields if field.key == document["field_key"]), document["field_key"])})
                await self.db.partner_kyc_drafts.update_one({"_id": pid}, {"$set": {"document_ids": {}}, "$inc": {"revision": 1}}, upsert=True, session=session)
                snapshot = {**data, "document_metadata": document_metadata, "submitted_by": actor.require_id(), "accepted_at": now, "retention_until": now + timedelta(days=form["retention_days"])}
                await self.db.partner_kyc_submissions.insert_one(snapshot, session=session)
                await self.db.partner_agreement_acceptances.insert_one({"partner_id": pid, "form_version_id": payload.form_version_id, "agreement_ids": payload.accepted_agreement_ids, "accepted_by": actor.require_id(), "accepted_at": now, "consent": True}, session=session)
                owners = await self.db.users.find({"role": "owner", "status": "active", "is_deleted": False}, session=session).limit(100).to_list(100)
                for owner in owners:
                    await notify(self.db, session, str(owner["_id"]), "Partner KYC submitted", "A Partner KYC submission is ready for review.", pid)
            await audit(self.db, session, actor, "partner_kyc_submitted" if submit else "partner_kyc_saved", partner_id=pid, form_version_id=payload.form_version_id, revision=data["version"])
        return await self.get(actor)

    async def upload(self, actor, upload, field_key, form_version_id=None, password=None, *, agreement=False, consent=False):
        if agreement:
            if actor.role != "owner":
                raise ForbiddenError("Only Owners can upload agreements.")
            partner = None
            field = KycField(key="agreement", label="Agreement", field_type="pdf", allowed_types=["application/pdf"])
        else:
            if consent is not True:
                raise ValidationError("Informed consent is required before uploading personal KYC documents.")
            partner = await self.partner(actor)
            state = await self.db.partner_kyc.find_one({"partner_id": str(partner["_id"])})
            expired = state and state.get("retention_until") and ensure_utc(state["retention_until"]) <= utc_now()
            if partner["approval_status"] == "deactivated" or (state and not expired and state["status"] not in {"pending", "reupload_required", "rejected"}):
                raise ConflictError("KYC is locked or the account is suspended.")
            form = await self.configuration(form_version_id)
            field = next((KycField.model_validate(item) for item in form["fields"] if item["key"] == field_key), None)
            if not field or field.hidden or field.field_type not in FILE_TYPES:
                raise ValidationError("This field does not accept uploads.")
        original = await upload.read(field.max_size_mb * 1024 * 1024 + 1)
        if not original or len(original) > field.max_size_mb * 1024 * 1024:
            raise ValidationError(f"Upload a file up to {field.max_size_mb} MB.")
        claimed_type = upload.content_type
        if claimed_type in {None, "", "application/octet-stream"}:
            claimed_type = "application/pdf" if original.startswith(b"%PDF-") else "image/png" if original.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if original.startswith(b"\xff\xd8\xff") else None
        if claimed_type not in field.allowed_types:
            raise ValidationError("This file type is not allowed.")
        if field.field_type in {"image", "signature"} and claimed_type not in {"image/png", "image/jpeg"}:
            raise ValidationError("This field requires an image.")
        if field.field_type == "pdf" and claimed_type != "application/pdf":
            raise ValidationError("This field requires a PDF.")
        if claimed_type == "application/pdf" and not (upload.filename or "").lower().endswith(".pdf"):
            raise ValidationError("PDF uploads must use the .pdf extension.")
        content, mime = await asyncio.to_thread(validate_file, original, claimed_type, password, agreement=agreement)
        if len(content) > field.max_size_mb * 1024 * 1024:
            raise ValidationError("Processed document exceeds the file limit.")
        key = f"partner-private/{str(partner['_id']) if partner else 'agreements'}/{secrets.token_hex(24)}.enc"
        client = get_s3_client()
        bucket = get_storage_config().bucket_name
        stored = await asyncio.to_thread(client.put_object, Bucket=bucket, Key=key, Body=encrypt_bytes(content), ContentType="application/octet-stream", ServerSideEncryption="AES256")
        row = {"partner_id": str(partner["_id"]) if partner else None, "kind": "agreement" if agreement else "kyc", "field_key": field_key,
               "filename": (upload.filename or "document").replace("\\", "/").split("/")[-1][:255],
               "form_version_id": form_version_id, "s3_key": key, "content_type": mime, "file_size_bytes": len(content),
               "review_status": "pending", "version": 1, "is_deleted": False, "created_at": utc_now(), "created_by": actor.require_id()}
        if stored and stored.get("VersionId"):
            row["s3_version_id"] = stored["VersionId"]
        if not agreement:
            row["retention_until"] = utc_now() + timedelta(days=form["retention_days"])
        if not agreement and state:
            row["replaces_document_id"] = (state.get("document_ids") or {}).get(field_key)
        try:
            async with await self.db.client.start_session() as session, session.start_transaction():
                if not agreement:
                    fresh_partner = await self.partner(actor, session=session)
                    fresh = await self.db.partner_kyc.find_one({"partner_id": row["partner_id"]}, session=session)
                    fresh_expired = fresh and fresh.get("retention_until") and ensure_utc(fresh["retention_until"]) <= utc_now()
                    if fresh_partner["approval_status"] == "deactivated" or (fresh and not fresh_expired and fresh["status"] not in {"pending", "reupload_required", "rejected"}):
                        raise ConflictError("KYC changed while uploading. Reload before replacing documents.")
                if not agreement and fresh:
                    fence = await self.db.partner_kyc.update_one({"_id": fresh["_id"], "version": fresh["version"], "status": fresh["status"]}, {"$inc": {"upload_revision": 1}}, session=session)
                    if fence.modified_count != 1:
                        raise ConflictError("KYC changed while uploading. Reload before continuing.")
                result = await self.db.partner_kyc_documents.insert_one(row, session=session)
                if not agreement:
                    slots = await self.draft_slots(row["partner_id"], fresh, session=session)
                    await self.db.partner_kyc_drafts.update_one({"_id": row["partner_id"]}, {"$set": {"document_ids": {**slots.get("document_ids", {}), field_key: str(result.inserted_id)}}, "$inc": {"revision": 1}}, upsert=True, session=session)
                await audit(self.db, session, actor, "partner_kyc_document_uploaded", partner_id=row["partner_id"], document_id=str(result.inserted_id), field_key=field_key)
        except Exception:
            deletion = {"Bucket": bucket, "Key": key}
            if row.get("s3_version_id"):
                deletion["VersionId"] = row["s3_version_id"]
            await asyncio.to_thread(client.delete_object, **deletion)
            raise
        return public_row(row)

    async def terms(self, actor):
        partner = await self.partner(actor)
        form = await self.configuration()
        records = await self.db.partner_agreement_acceptances.find({"partner_id": str(partner["_id"])}).sort("accepted_at", -1).limit(100).to_list(100)
        accepted = {document_id for record in records for document_id in record["agreement_ids"]}
        return {"form_version_id": str(form["_id"]), "agreement_ids": form["agreement_ids"], "accepted_agreement_ids": sorted(accepted.intersection(form["agreement_ids"])), "retention_policy": form["retention_policy"]}

    async def accept_terms(self, payload, actor):
        async with await self.db.client.start_session() as session, session.start_transaction():
            partner = await self.partner(actor, session=session)
            form = await self.configuration(session=session)
            if str(form["_id"]) != payload.form_version_id or set(payload.agreement_ids) != set(form["agreement_ids"]):
                raise ConflictError("The agreements changed. Reload before accepting.")
            for document_id in form["agreement_ids"]:
                if not await self.db.partner_agreement_views.find_one({"partner_id": str(partner["_id"]), "document_id": document_id}, session=session):
                    raise ValidationError("Open every agreement before accepting.")
            await self.db.partner_agreement_acceptances.insert_one({"partner_id": str(partner["_id"]), "form_version_id": payload.form_version_id, "agreement_ids": payload.agreement_ids, "accepted_at": utc_now(), "accepted_by": actor.require_id(), "consent": True}, session=session)
            await audit(self.db, session, actor, "partner_kyc_agreements_accepted", partner_id=str(partner["_id"]), form_version_id=payload.form_version_id, agreement_ids=payload.agreement_ids)
        return await self.terms(actor)

    async def download(self, document_id, actor):
        row = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "is_deleted": False})
        if not row:
            raise NotFoundError("Document not found.")
        if row.get("purged_at") or row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now():
            raise NotFoundError("Document retention has expired. A new KYC submission is required.")
        partner = None
        if actor.role != "owner":
            partner = await self.partner(actor, row["partner_id"] if row["kind"] != "agreement" else None)
            if row["kind"] == "agreement":
                own = await self.db.partner_kyc.find_one({"partner_id": str(partner["_id"])})
                active = await self.configuration()
                permitted = set(active["agreement_ids"])
                if own:
                    pinned = await self.configuration(own["form_version_id"])
                    permitted.update(pinned["agreement_ids"])
                if document_id not in permitted:
                    raise NotFoundError("Agreement is not applicable to this Partner.")
        storage_request = {"Bucket": get_storage_config().bucket_name, "Key": row["s3_key"]}
        if row.get("s3_version_id"):
            storage_request["VersionId"] = row["s3_version_id"]
        response = await asyncio.to_thread(get_s3_client().get_object, **storage_request)
        encrypted = await asyncio.to_thread(response["Body"].read, 15 * 1024 * 1024)
        content = decrypt_bytes(encrypted)
        async with await self.db.client.start_session() as session, session.start_transaction():
            await audit(self.db, session, actor, "partner_kyc_document_accessed", partner_id=row["partner_id"], document_id=document_id)
            if partner and row["kind"] == "agreement":
                await self.db.partner_agreement_views.update_one({"partner_id": str(partner["_id"]), "document_id": document_id}, {"$set": {"viewed_at": utc_now(), "user_id": actor.require_id()}}, upsert=True, session=session)
        return content, row["content_type"]

    async def review_document(self, document_id, request, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can review KYC documents.")
        if request.action != "approve" and (len(request.reason.strip()) < 3 or not any(char.isalnum() for char in request.reason)):
            raise ValidationError("A rejection or re-upload reason is required.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            row = await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "kind": "kyc", "is_deleted": False, "version": request.version}, session=session)
            if not row:
                raise ConflictError("Document changed or is unavailable.")
            state = await self.db.partner_kyc.find_one({"partner_id": row["partner_id"], "status": {"$in": ["submitted", "under_review", "reupload_required"]}}, session=session)
            latest = await self.db.partner_kyc_submissions.find_one({"partner_id": row["partner_id"]}, sort=[("submitted_at", -1), ("_id", -1)], session=session)
            if not state or not latest or document_id not in latest["document_ids"].values() or (request.submission_id and request.submission_id != str(latest["_id"])):
                raise ConflictError("Only documents in the current submitted KYC may be reviewed.")
            status = {"approve": "approved", "reject": "rejected", "reupload_required": "reupload_required"}[request.action]
            changed = await self.db.partner_kyc_documents.update_one({"_id": row["_id"], "version": request.version}, {"$set": {"review_status": status, "review_reason": request.reason, "reviewed_by": actor.require_id(), "reviewed_at": utc_now()}, "$inc": {"version": 1}}, session=session)
            if changed.modified_count != 1:
                raise ConflictError("Document review changed. Reload before reviewing.")
            fence = await self.db.partner_kyc.update_one({"_id": state["_id"], "version": state["version"]}, {"$inc": {"review_revision": 1}}, session=session)
            if fence.modified_count != 1:
                raise ConflictError("KYC changed while reviewing. Reload before continuing.")
            if request.action != "approve":
                await self.db.partner_kyc.update_one({"_id": state["_id"]}, {"$set": {"status": "reupload_required"}, "$inc": {"version": 1}}, session=session)
                await self.db.referral_partners.update_one({"_id": to_object_id(row["partner_id"])}, {"$set": {"kyc_status": "reupload_required"}, "$inc": {"version": 1}}, session=session)
                partner = await self.partner(actor, row["partner_id"], session=session)
                await notify(self.db, session, partner["user_id"], "KYC document needs attention", request.reason, row["partner_id"])
            await audit(self.db, session, actor, "partner_kyc_document_reviewed", partner_id=row["partner_id"], document_id=document_id, action=request.action, reason=request.reason, submission_id=str(latest["_id"]), reviewed_by=actor.require_id(), review_status=status)
        return {"document_id": document_id, "review_status": status, "version": row["version"] + 1, "review_reason": request.reason, "reviewed_by": actor.require_id(), "reviewed_at": utc_now()}

    async def review(self, partner_id, request: KycReview, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can review KYC.")
        if request.action in {"reject", "reupload_required"} and not request.reason.strip():
            raise ValidationError("A rejection or re-upload reason is required.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            partner = await self.partner(actor, partner_id, session=session)
            row = await self.db.partner_kyc.find_one({"partner_id": partner_id, "version": request.version, "status": {"$in": ["submitted", "under_review", "reupload_required"]}}, session=session)
            if not row:
                raise ConflictError("KYC changed or is not submitted for review.")
            if row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now():
                raise ValidationError("Expired KYC requires a new submission.")
            if request.action == "approve":
                draft = await self.db.partner_kyc_drafts.find_one({"_id": partner_id}, session=session)
                if row.get("has_draft_changes") or (draft or {}).get("document_ids"):
                    raise ValidationError("The Partner has draft corrections. Request submission before completing KYC approval.")
                form = await self.configuration(row["form_version_id"], session=session)
                answers = json.loads(decrypt(row["answers_encrypted"]))
                required = {item["key"] for item in form["fields"] if item["required"] and item["field_type"] not in FILE_TYPES and visible(KycField.model_validate(item), answers)}
                if not answers.get("upi_id"):
                    # Already-submitted historical KYC remains reviewable; every
                    # new final submission is validated above and contains UPI.
                    required.discard("upi_id")
                retained_verified = set()
                if row.get("approved_baseline"):
                    baseline = row["approved_baseline"]
                    prior_answers = json.loads(decrypt(baseline["answers_encrypted"])) if baseline.get("answers_encrypted") else {}
                    retained_verified = {key for key in baseline.get("verified_fields", []) if prior_answers.get(key) == answers.get(key)}
                if not required.issubset(set(request.verified_fields) | retained_verified):
                    raise ValidationError("Verify every required KYC field before approving.")
                for document_id in row["required_document_ids"]:
                    if not await self.db.partner_kyc_documents.find_one({"_id": to_object_id(document_id), "partner_id": partner_id, "review_status": "approved"}, session=session):
                        raise ValidationError("Every required document must be approved first.")
                if set(row["accepted_agreement_ids"]) != set(form["agreement_ids"]):
                    raise ValidationError("Agreement acceptance is incomplete.")
            status = {"approve": "approved", "reject": "rejected"}.get(request.action, request.action)
            changes = {"status": status, "review_reason": request.reason, "reviewed_at": utc_now(), "reviewed_by": actor.require_id(), "verified_fields": sorted(set(request.verified_fields) | (retained_verified if request.action == "approve" else set()))}
            baseline = row.get("approved_baseline")
            if baseline and request.action == "reject":
                changes = {key: value for key, value in baseline.items() if key not in {"version", "partner_id", "created_at"}}
                changes.update(status="approved", review_reason="Update rejected: " + request.reason, updated_at=utc_now())
            update = {"$set": changes, "$inc": {"version": 1}}
            if baseline and request.action in {"reject", "approve"}:
                update["$unset"] = {"approved_baseline": "", "upi_verified_at": "", "upi_verified_value_digest": ""}
                if request.action == "reject" and not baseline.get("answers_encrypted"):
                    update["$unset"]["answers_encrypted"] = ""
            result = await self.db.partner_kyc.update_one({"_id": row["_id"], "version": request.version}, update, session=session)
            if result.modified_count != 1:
                raise ConflictError("KYC changed concurrently.")
            effective_status = "approved" if request.action == "approve" or baseline_current(row) else ("pending" if baseline and request.action == "reject" else status)
            await self.db.referral_partners.update_one({"_id": partner["_id"]}, {"$set": {"kyc_status": effective_status, "updated_at": utc_now()}, "$inc": {"version": 1}}, session=session)
            await audit(self.db, session, actor, "partner_kyc_reviewed", partner_id=partner_id, status=status, reason=request.reason, form_version_id=row["form_version_id"], submission_id=str((await self.db.partner_kyc_submissions.find_one({"partner_id": partner_id}, sort=[("submitted_at", -1), ("_id", -1)], session=session))["_id"]), reviewed_by=actor.require_id())
            await notify(self.db, session, partner["user_id"], "Partner KYC updated", f"KYC status: {status}. {request.reason}", partner_id)
        return await self.get(actor, partner_id)
