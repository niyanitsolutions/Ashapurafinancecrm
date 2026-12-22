"""Permanent, purpose-separated public identities. Business scope is the selected DB.

No tenant identifier is accepted from HTTP. Mongo's unique _id supplies the
generation fence, including before optional secondary indexes are installed.
"""

from datetime import UTC, datetime
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.config.settings import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.features.access_control.permission_engine import PermissionEngine


async def authorize(db, actor, module, resource, action, *, owner=False):
    if actor.role not in {"owner", "employee"} or (owner and actor.role != "owner"):
        raise ForbiddenError("This action is not permitted.")
    if not await PermissionEngine(db).has_permission(
        actor, module=module, resource=resource, action=action
    ):
        raise ForbiddenError("This action is not granted.")


class PermanentQR:
    def __init__(self, db):
        self.db = db
        self.scope = db.name

    def key(self, purpose):
        if purpose not in {"registration", "reviews"}:
            raise ValidationError("Unknown QR purpose.")
        return f"{self.scope}:{purpose}"

    async def generate(self, purpose, actor):
        key = self.key(purpose)
        existing = await self.db.permanent_public_qrs.find_one({"_id": key})
        if existing:
            return existing
        identity = str(uuid4())
        settings = get_settings()
        origin = settings.frontend_base_url.rstrip("/")
        from urllib.parse import urlsplit

        parts = urlsplit(origin)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.query
            or parts.fragment
            or parts.username
            or parts.password
        ):
            raise ValidationError("A valid frontend base URL is required.")
        if parts.scheme != "https" and parts.hostname not in {"localhost", "127.0.0.1"}:
            raise ValidationError("Public QR destinations require HTTPS.")
        if settings.app_env == "production" and (
            parts.scheme != "https" or parts.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise ValidationError(
                "Configure the public HTTPS frontend URL before generating a production QR."
            )
        row = {
            "_id": key,
            "scope_id": self.scope,
            "purpose": purpose,
            "public_id": identity,
            "url": f"{origin}/{'register-qr' if purpose == 'registration' else 'review'}/{identity}",
            "active": True,
            "created_at": datetime.now(UTC),
            "created_by": actor.require_id(),
        }
        try:
            await self.db.permanent_public_qrs.update_one(
                {"_id": key}, {"$setOnInsert": row}, upsert=True
            )
        except DuplicateKeyError:
            pass  # another generator won Mongo's immutable _id fence
        return await self.db.permanent_public_qrs.find_one({"_id": key})

    async def resolve(self, purpose, identity):
        row = await self.db.permanent_public_qrs.find_one(
            {"_id": self.key(purpose), "public_id": identity, "active": True}
        )
        if not row:
            raise NotFoundError("This QR entry is unavailable.")
        return row

    async def toggle(self, purpose, active, actor):
        row = await self.db.permanent_public_qrs.find_one_and_update(
            {"_id": self.key(purpose)},
            {
                "$set": {
                    "active": active,
                    "updated_at": datetime.now(UTC),
                    "updated_by": actor.require_id(),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if not row:
            raise NotFoundError("Generate the common QR first.")
        return row

    async def registration_context(self, identity):
        await self.resolve("registration", identity)
        token = str(uuid4())
        await self.db.qr_registration_entries.insert_one(
            {
                "_id": token,
                "scope_id": self.scope,
                "qr_id": identity,
                "created_at": datetime.now(UTC),
            }
        )
        return token

    async def validate_registration(self, token):
        entry = await self.db.qr_registration_entries.find_one(
            {"_id": token, "scope_id": self.scope}
        )
        if (
            not entry
            or (datetime.now(UTC) - entry["created_at"].replace(tzinfo=UTC)).total_seconds() > 7200
        ):
            raise ValidationError("Invalid QR registration entry. Scan the common QR again.")
        # Disable blocks new scans, not authenticated work already begun through it.
        return entry


def public_qr(row):
    return {key: row[key] for key in ("purpose", "public_id", "url", "active")}
