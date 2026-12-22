import csv
import hashlib
import json
import re
from datetime import UTC, datetime
from io import BytesIO, StringIO
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.config.settings import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.features.public_qr.service import PermanentQR, authorize
from app.utils.datetime import ist_date_range_to_utc_bounds

from .schemas import ReviewSettings, Suggestion


def clean(row):
    if isinstance(row, list):
        return [clean(v) for v in row]
    if isinstance(row, dict):
        return {
            ("id" if k == "_id" else k): clean(v)
            for k, v in row.items()
            if k not in {"scope_id", "fingerprint", "visit_token", "dedupe_key"}
        }
    if isinstance(row, datetime):
        return row.isoformat()
    return row


def cell(value):
    """Do not let exported customer text become spreadsheet formulas."""
    value = str(value or "")
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


class Reviews:
    def __init__(self, db):
        self.db = db
        self.scope = db.name
        self.qr = PermanentQR(db)

    async def allow(self, actor, action="view", owner=False):
        await authorize(self.db, actor, "google_reviews", "feedback", action, owner=owner)

    async def settings(self):
        row = await self.db.google_review_settings.find_one({"_id": self.scope})
        return ReviewSettings.model_validate(
            {k: v for k, v in (row or {}).items() if k in ReviewSettings.model_fields}
        )

    @staticmethod
    def policy(config):
        return config.model_dump(
            include={"privacy_notice", "consent_required", "questions", "show_name", "show_phone"}
        )

    async def save_settings(self, payload, actor):
        await self.allow(actor, "edit", owner=True)
        await self.db.google_review_settings.update_one(
            {"_id": self.scope},
            {
                "$set": payload.model_dump()
                | {"updated_at": datetime.now(UTC), "updated_by": actor.require_id()}
            },
            upsert=True,
        )
        return payload.model_dump()

    async def public_entry(self, identity, campaign_id=None):
        await self.qr.resolve("reviews", identity)
        config = await self.settings()
        if not config.enabled:
            raise NotFoundError("Feedback is currently unavailable.")
        if campaign_id and not await self.db.google_review_campaigns.find_one(
            {"_id": campaign_id, "scope_id": self.scope, "active": True}
        ):
            raise NotFoundError("This campaign is unavailable.")
        token = str(uuid4())
        await self.db.google_review_visits.insert_one(
            {
                "_id": token,
                "scope_id": self.scope,
                "qr_id": identity,
                "campaign_id": campaign_id,
                "created_at": datetime.now(UTC),
                "policy": self.policy(config),
            }
        )
        prompts = (
            await self.db.google_review_suggestions.find(
                {"scope_id": self.scope, "active": True},
                {"prompt": 1, "language": 1, "category": 1, "_id": 0},
            )
            .limit(50)
            .to_list(length=50)
        )
        logo = None
        if config.use_company_logo:
            company = await self.db.company_settings.find_one({"is_deleted": False})
            if company and company.get("logo_s3_key"):
                from app.services.storage.client import generate_presigned_download_url

                logo = generate_presigned_download_url(company["logo_s3_key"], expires_in=600)
        return config.model_dump() | {
            "visit_token": token,
            "suggestions": prompts,
            "logo_url": logo,
        }

    async def visit(self, identity, token):
        await self.qr.resolve("reviews", identity)
        config = await self.settings()
        if not config.enabled:
            raise NotFoundError("Feedback is currently unavailable.")
        visit = await self.db.google_review_visits.find_one(
            {"_id": str(token), "scope_id": self.scope, "qr_id": identity}
        )
        if not visit:
            raise ValidationError("Open the review QR again before submitting.")
        if visit.get("policy") != self.policy(config):
            raise ValidationError(
                "Feedback questions or privacy settings changed. Reload the page before submitting."
            )
        # Entry tickets are short-lived; the permanent QR itself never expires.
        created = visit["created_at"].replace(tzinfo=UTC)
        if (datetime.now(UTC) - created).total_seconds() > 7200:
            raise ValidationError("Your feedback session expired. Open the QR again.")
        return config, visit

    async def submit(self, identity, payload):
        config, visit = await self.visit(identity, payload.visit_token)
        if payload.website:
            raise ValidationError("Unable to accept this submission.")
        if config.consent_required and not payload.consent:
            raise ValidationError("Please confirm the privacy notice before submitting.")
        if (payload.name and not config.show_name) or (payload.phone and not config.show_phone):
            raise ValidationError("These personal information fields are disabled.")
        if len(payload.answers) != len(config.questions):
            raise ValidationError("The questions changed. Reload the feedback page.")
        # One feedback per public visit. No customer authentication identity is created.
        key = str(payload.visit_token)
        fingerprint = hashlib.sha256(
            json.dumps(
                payload.model_dump(mode="json", exclude={"request_key"}), sort_keys=True
            ).encode()
        ).hexdigest()
        data = {
            "_id": key,
            "scope_id": self.scope,
            "qr_id": identity,
            "campaign_id": visit.get("campaign_id"),
            "rating": payload.rating,
            "name": payload.name,
            "phone": payload.phone,
            "comment": payload.comment,
            "answers": list(zip(config.questions, payload.answers, strict=True)),
            "consent": payload.consent,
            "privacy_notice": config.privacy_notice,
            "status": "submitted",
            "created_at": datetime.now(UTC),
            "follow_up_required": False,
            "assignee_id": None,
            "follow_up_status": "not_started",
            "fingerprint": fingerprint,
        }
        try:
            await self.db.google_review_feedback.update_one(
                {"_id": key}, {"$setOnInsert": data}, upsert=True
            )
        except DuplicateKeyError:
            pass
        existing = await self.db.google_review_feedback.find_one(
            {"_id": key, "scope_id": self.scope}
        )
        if existing["fingerprint"] != fingerprint:
            raise ConflictError("Feedback has already been submitted for this session.")
        return {
            "submitted": True,
            "thank_you": config.thank_you,
            "google_review_url": config.google_review_url,
        }

    async def click(self, identity, token):
        config, _ = await self.visit(identity, token)
        if not config.google_review_url:
            raise ValidationError("The business has not configured a Google review link.")
        await self.db.google_review_visits.update_one(
            {"_id": str(token), "scope_id": self.scope}, {"$set": {"google_clicked": True}}
        )
        return {"url": config.google_review_url}

    def query(self, filters):
        query = {"scope_id": self.scope}
        if filters.rating:
            query["rating"] = filters.rating
        if filters.campaign_id:
            query["campaign_id"] = filters.campaign_id
        dates = {}
        lower, upper = ist_date_range_to_utc_bounds(filters.date_from, filters.date_to)
        if lower:
            dates["$gte"] = lower
        if upper:
            dates["$lt"] = upper
        if dates:
            query["created_at"] = dates
        if filters.date_from and filters.date_to and filters.date_to < filters.date_from:
            raise ValidationError("End date must follow start date.")
        if filters.search:
            query["$or"] = [
                {k: {"$regex": re.escape(filters.search), "$options": "i"}}
                for k in ("name", "phone", "comment")
            ]
        return query

    async def listing(self, filters, actor):
        await self.allow(actor)
        query = self.query(filters)
        rows = (
            await self.db.google_review_feedback.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .skip((filters.page - 1) * filters.page_size)
            .limit(filters.page_size)
            .to_list(length=filters.page_size)
        )
        return {
            "items": clean(rows),
            "total": await self.db.google_review_feedback.count_documents(query),
            "page": filters.page,
            "page_size": filters.page_size,
        }

    async def overview(self, filters, actor):
        await self.allow(actor)
        query = self.query(filters)
        distribution = await self.db.google_review_feedback.aggregate(
            [{"$match": query}, {"$group": {"_id": "$rating", "count": {"$sum": 1}}}]
        ).to_list(length=5)
        trends = await self.db.google_review_feedback.aggregate(
            [
                {"$match": query},
                {
                    "$group": {
                        "_id": {
                            "$dateToString": {
                                "format": "%Y-%m-%d",
                                "date": "$created_at",
                                "timezone": get_settings().timezone,
                            }
                        },
                        "count": {"$sum": 1},
                    }
                },
                {"$sort": {"_id": -1}},
                {"$limit": 90},
            ]
        ).to_list(length=90)
        total = sum(r["count"] for r in distribution)
        visit_query = {
            k: v for k, v in query.items() if k in {"scope_id", "campaign_id", "created_at"}
        }
        return {
            "total": total,
            "average": round(sum(r["_id"] * r["count"] for r in distribution) / total, 2)
            if total
            else 0,
            "distribution": {
                str(i): next((r["count"] for r in distribution if r["_id"] == i), 0)
                for i in range(1, 6)
            },
            "trends": clean(trends),
            "scans": await self.db.google_review_visits.count_documents(visit_query),
            "google_clicks": await self.db.google_review_visits.count_documents(
                visit_query | {"google_clicked": True}
            ),
            "recent": (
                await self.listing(filters.model_copy(update={"page": 1, "page_size": 5}), actor)
            )["items"],
        }

    async def manage(self, identity, payload, actor):
        await self.allow(actor, "edit")
        if payload.assignee_id:
            employee = await self.db.employees.find_one(
                {"user_id": payload.assignee_id, "status": "active", "is_deleted": False}
            )
            if not employee:
                raise ValidationError("Select an active CRM employee for follow-up.")
        values = payload.model_dump(exclude={"note"}) | {
            "updated_at": datetime.now(UTC),
            "updated_by": actor.require_id(),
        }
        update = {"$set": values}
        if payload.note:
            update["$push"] = {
                "notes": {
                    "text": payload.note,
                    "actor_id": actor.require_id(),
                    "created_at": datetime.now(UTC),
                }
            }
        result = await self.db.google_review_feedback.find_one_and_update(
            {"_id": identity, "scope_id": self.scope}, update, return_document=ReturnDocument.AFTER
        )
        if not result:
            raise NotFoundError("Feedback not found.")
        return clean(result)

    async def resources(self, kind, actor):
        await self.allow(actor)
        return clean(
            await self.db[f"google_review_{kind}"]
            .find({"scope_id": self.scope})
            .sort("created_at", -1)
            .limit(500)
            .to_list(length=500)
        )

    async def save_resource(self, kind, payload, actor, identity=None):
        await self.allow(actor, "edit", owner=True)
        collection = self.db[f"google_review_{kind}"]
        values = payload.model_dump() | {
            "updated_at": datetime.now(UTC),
            "updated_by": actor.require_id(),
        }
        if kind == "suggestions":
            values["dedupe_key"] = self.suggestion_key(payload)
            duplicate = await collection.find_one(
                {
                    "scope_id": self.scope,
                    "dedupe_key": values["dedupe_key"],
                    "_id": {"$ne": identity},
                }
            )
            if duplicate:
                raise ConflictError("This suggestion already exists.")
        if identity:
            try:
                updated = await collection.find_one_and_update(
                    {"_id": identity, "scope_id": self.scope},
                    {"$set": values},
                    return_document=ReturnDocument.AFTER,
                )
            except DuplicateKeyError:
                raise ConflictError("This suggestion already exists.") from None
            if not updated:
                raise NotFoundError("Entry not found.")
        else:
            # Mongo unique scope/dedupe_key fence prevents concurrent duplicate imports.
            identity = str(uuid4())
            values |= {"_id": identity, "scope_id": self.scope, "created_at": datetime.now(UTC)}
            try:
                await collection.insert_one(values)
            except DuplicateKeyError:
                raise ConflictError("This suggestion already exists.") from None
            updated = values
        return clean(updated)

    def suggestion_key(self, row):
        return hashlib.sha256(
            f"{self.scope}:{row.language.casefold()}:{row.prompt.casefold()}".encode()
        ).hexdigest()

    async def delete_suggestion(self, identity, actor):
        await self.allow(actor, "edit", owner=True)
        await self.db.google_review_suggestions.delete_one(
            {"_id": identity, "scope_id": self.scope}
        )
        return {"deleted": True}

    async def preview(self, filename, content, actor):
        await self.allow(actor, "edit", owner=True)
        if len(content) > 1024 * 1024:
            raise ValidationError("Suggestion files must be at most 1 MB.")
        try:
            if filename.lower().endswith(".csv"):
                rows = list(csv.DictReader(StringIO(content.decode("utf-8-sig"))))
            elif filename.lower().endswith(".xlsx"):
                from zipfile import ZipFile

                with ZipFile(BytesIO(content)) as archive:
                    if sum(i.file_size for i in archive.infolist()) > 8 * 1024 * 1024:
                        raise ValueError("Workbook expands beyond 8 MB")
                from openpyxl import load_workbook

                book = load_workbook(BytesIO(content), read_only=True, data_only=True)
                sheet = book.active
                values = sheet.iter_rows(values_only=True)
                headers = next(values)
                rows = []
                for i, cells in enumerate(values):
                    if i >= 500:
                        raise ValueError("At most 500 rows")
                    rows.append(dict(zip(headers, cells, strict=False)))
                book.close()
            else:
                raise ValueError("Use a UTF-8 CSV or XLSX file")
            if not rows or len(rows) > 500:
                raise ValueError("Provide 1–500 rows")
        except Exception as exc:
            raise ValidationError(
                "Invalid CSV/XLSX. Use prompt, language, category columns and at most 500 rows."
            ) from exc
        valid, errors, duplicates, seen = [], [], [], set()
        for index, row in enumerate(rows, 2):
            try:
                parsed = Suggestion.model_validate(
                    {
                        k: str(v)
                        for k, v in row.items()
                        if k in {"prompt", "language", "category"} and v is not None
                    }
                )
                key = self.suggestion_key(parsed)
                if key in seen or await self.db.google_review_suggestions.find_one(
                    {"dedupe_key": key, "scope_id": self.scope}
                ):
                    duplicates.append(index)
                else:
                    valid.append(parsed.model_dump())
                seen.add(key)
            except (ValueError, TypeError):
                errors.append(
                    {
                        "row": index,
                        "message": "A prompt of 3–500 characters is required; check language/category lengths.",
                    }
                )
        return {"rows": valid, "errors": errors, "duplicate_rows": duplicates, "total": len(rows)}

    async def export(self, filters, actor, format):
        await self.allow(actor, "export")
        query = self.query(filters)
        if await self.db.google_review_feedback.count_documents(query) > 10000:
            raise ValidationError("Narrow the filters to 10,000 or fewer feedback entries.")
        rows = (
            await self.db.google_review_feedback.find(query)
            .sort("created_at", -1)
            .limit(10000)
            .to_list(length=10000)
        )
        headers = [
            "Feedback ID",
            "Rating (CRM)",
            "Name",
            "Phone",
            "Comment",
            "Date",
            "Campaign",
            "Follow-up status",
        ]
        values = [
            [
                cell(r.get(k))
                for k in (
                    "_id",
                    "rating",
                    "name",
                    "phone",
                    "comment",
                    "created_at",
                    "campaign_id",
                    "follow_up_status",
                )
            ]
            for r in rows
        ]
        if format == "csv":
            out = StringIO()
            writer = csv.writer(out)
            writer.writerows([headers, *values])
            return out.getvalue().encode("utf-8-sig"), "text/csv"
        from openpyxl import Workbook

        book = Workbook(write_only=True)
        sheet = book.create_sheet("CRM feedback")
        sheet.append(headers)
        for row in values:
            sheet.append(row)
        binary = BytesIO()
        book.save(binary)
        return (
            binary.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
