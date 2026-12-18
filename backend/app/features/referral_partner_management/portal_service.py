"""Partner-originated referrals use canonical Customer and Application services.

Attribution lives on Applications, not another Customer/Application collection.
The existing referral_leads unique lead_id relationship remains untouched for
historical referrals. Claim rows are concurrency fences, not customer records.
"""

import asyncio
import hashlib
import json
import logging
import secrets
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pymongo import ReturnDocument
from pymongo.errors import OperationFailure, PyMongoError

from app.config.storage import get_storage_config
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.auth.models import User
from app.features.auth.repository import UserRepository
from app.features.customer.models import Application
from app.features.customer.schemas import (
    CompleteProfileRequest,
    ConfirmDocumentRequest,
    SubmitApplicationRequest,
    UpdateApplicationRequest,
)
from app.features.customer.service import CustomerService
from app.features.leads.auto_assignment import AutoAssignment
from app.features.referral_partner_management.kyc import (
    PartnerKycService,
    audit,
    notify,
    public_row,
)
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.security.encryption import decrypt, encrypt
from app.security.password import hash_password
from app.services.storage.client import get_s3_client
from app.shared.customer_identity import normalized_name
from app.utils.datetime import ensure_utc, utc_now
from app.utils.helpers import to_object_id


class PartnerSettings(BaseModel):
    version: int = Field(ge=1)
    submission_mode: Literal["partner_review_required", "direct_to_afs"]
    allowed_product_ids: list[str] = Field(default_factory=list, max_length=100)
    restrictions: str = Field(default="", max_length=1000)
    referral_activity_blocked: bool = False
    link_lifetime_days: int = Field(default=7, ge=1, le=30)


class PartnerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    business_name: str | None = Field(default=None, max_length=200)
    reason: str = Field(min_length=3, max_length=1000)


class ManualReferral(BaseModel):
    request_key: UUID
    full_name: str = Field(min_length=1, max_length=200)
    mobile: str = Field(pattern=r"^[6-9]\d{9}$")
    email: EmailStr | None = None
    product_id: str
    customer_consent: bool
    date_of_birth: str | None = None
    form_data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("full_name")
    @classmethod
    def nonblank_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Customer name is required.")
        return value


class ReferralEdit(BaseModel):
    version: int = Field(ge=1)
    form_data: dict[str, Any]


class ReferralAction(BaseModel):
    version: int = Field(ge=1)
    action: Literal["review", "submit_to_afs"]


class LinkRequest(BaseModel):
    product_id: str


class LinkLifecycle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["expire", "reactivate", "delete"]
    version: int = Field(ge=0)


class LinkClaim(BaseModel):
    request_key: UUID
    customer_consent: bool


class AttributionCorrection(BaseModel):
    version: int = Field(ge=1)
    partner_id: str
    reason: str = Field(min_length=3, max_length=1000)
    customer_authorization_confirmed: Literal[True]
    preserve_existing_financial_history: Literal[True]


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def partner_application_view(row, *, include_form=False):
    """Explicit external DTO: never serialize Owner correction history or staff IDs."""
    fields = {"id", "application_code", "customer_id", "product_category", "product_id", "form_definition_id", "version", "status", "submitted_at", "created_at", "updated_at", "partner_attribution"}
    if include_form:
        fields.add("form_data")
    data = public_row(row)
    result = {key: value for key, value in data.items() if key in fields}
    result["partner_attribution"] = {key: value for key, value in data["partner_attribution"].items() if key in {"partner_id", "referral_id", "origin", "submission_mode", "state", "created_at", "released_at", "customer_submitted_at", "reviewed_at"}}
    return result


class PartnerPortalService:
    def __init__(self, db, redis=None):
        self.db = db
        self.redis = redis

    async def record_referral_exception(self, actor, request_key, *, product_id=None, mobile=None, token=None):
        """Record a failed attempt after its creation transaction rolled back.

        No customer details are returned to the referring Partner. Resolution
        retains the original application unless the Owner separately corrects it.
        """
        partner = await self.db.referral_partners.find_one({"user_id": actor.require_id(), "is_deleted": False}) if actor.role == "referral_partner" else None
        if token:
            link = await self.db.partner_customer_links.find_one({"token_hash": token_digest(token)})
            if link:
                partner = await self.db.referral_partners.find_one({"_id": to_object_id(link["partner_id"])})
                product_id = link["product_id"]
        if not partner:
            return
        user = await UserRepository(self.db).find_by_mobile(mobile, include_deleted=True) if mobile else actor
        exception_id = token_digest(f"referral:{actor.require_id()}:{request_key}")
        async with await self.db.client.start_session() as session, session.start_transaction():
            result = await self.db.partner_exceptions.update_one({"_id": exception_id}, {"$setOnInsert": {"kind": "referral_duplicate", "partner_id": str(partner["_id"]), "product_id": product_id, "existing_user_id": user.require_id() if user else None, "request_key": str(request_key), "status": "open", "created_at": utc_now(), "is_deleted": False}}, upsert=True, session=session)
            if result.upserted_id:
                await audit(self.db, session, actor, "partner_duplicate_referral_review_required", partner_id=str(partner["_id"]), exception_id=exception_id)
                owners = await self.db.users.find({"role": "owner", "status": "active", "is_deleted": False}, {"_id": 1}, session=session).to_list(None)
                for owner in owners:
                    await notify(self.db, session, str(owner["_id"]), "Duplicate Partner referral needs review", "An attempted referral was rejected. Existing identity, application and attribution were preserved.", str(partner["_id"]))

    async def eligible(self, actor, product_id=None, *, reserve=True):
        from app.features.referral_partner_management.service import (
            ReferralPartnerManagementService,
        )

        if actor is None or actor.role != "referral_partner" or actor.status != "active" or actor.must_change_password:
            raise ForbiddenError("An active Partner session with a changed password is required.")
        partner = await ReferralPartnerManagementService(self.db)._require_active_partner(actor)
        row = await self.db.referral_partners.find_one({"_id": to_object_id(partner.require_id()), "is_deleted": False})
        if row.get("referral_activity_blocked"):
            raise ForbiddenError("New referral activity is restricted by the Owner.")
        if product_id and row.get("allowed_product_ids") and product_id not in row["allowed_product_ids"]:
            raise ForbiddenError("This product is not available to your Partner account.")
        if product_id and not await self.db.loan_products.find_one({"_id": to_object_id(product_id), "status": "active", "is_deleted": False}):
            raise ValidationError("The selected loan product is unavailable.")
        if product_id:
            from app.features.referral_partner_management.finance import PartnerFinance

            # Serialize submission against rule publishing/replacement. Reads and
            # existing-referral detail remain independent of current coverage.
            if reserve and isinstance(self.db, PartnerSessionDB):
                await self.db.partner_financial_fences.update_one(
                    {"_id": "rules"}, {"$inc": {"revision": 1}}, upsert=True
                )
            if not await PartnerFinance(self.db).matching_rule(str(partner.require_id()), product_id, utc_now()):
                raise ValidationError("Commission rule is not configured for this product. Please contact the Owner.")
        if reserve and isinstance(self.db, PartnerSessionDB):
            touched = await self.db.referral_partners.update_one({"_id": row["_id"], "is_deleted": False, "approval_status": "active", "kyc_status": "approved", "referral_activity_blocked": {"$ne": True}}, {"$inc": {"activity_revision": 1}})
            if touched.modified_count != 1:
                raise ForbiddenError("Partner eligibility changed. Reload before continuing.")
        return row

    async def settings(self, partner_id, payload: PartnerSettings, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can configure Partner referral settings.")
        data = payload.model_dump(exclude={"version"})
        async with await self.db.client.start_session() as session, session.start_transaction():
            for product_id in payload.allowed_product_ids:
                if not await self.db.loan_products.find_one({"_id": to_object_id(product_id), "is_deleted": False, "status": "active"}, session=session):
                    raise ValidationError("An assigned loan product is unavailable.")
            row = await self.db.referral_partners.find_one_and_update({"_id": to_object_id(partner_id), "version": payload.version, "is_deleted": False}, {"$set": {**data, "updated_at": utc_now(), "updated_by": actor.require_id()}, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER, session=session)
            if not row:
                raise ConflictError("Partner changed. Reload before saving settings.")
            await audit(self.db, session, actor, "partner_settings_updated", partner_id=partner_id, submission_mode=payload.submission_mode)
        return public_row(row)

    async def update_profile(self, partner_id, payload: PartnerProfileUpdate, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can edit Partner account details.")
        if not payload.full_name.strip() or len(payload.reason.strip()) < 3:
            raise ValidationError("A Partner name and meaningful edit reason are required.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(self.db, session)
            prior = await db.referral_partners.find_one({"_id": to_object_id(partner_id), "is_deleted": False})
            if not prior:
                raise NotFoundError("Partner not found.")
            identity_changed = prior["full_name"] != payload.full_name.strip() or prior.get("email") != payload.email
            updates = {"full_name": payload.full_name.strip(), "email": payload.email, "business_name": payload.business_name, "updated_at": utc_now(), "updated_by": actor.require_id()}
            if identity_changed:
                updates["kyc_status"] = "pending"
                await db.partner_kyc.update_one({"partner_id": partner_id}, {"$set": {"status": "pending", "review_reason": "Owner updated Partner identity details; fresh KYC review required."}, "$inc": {"version": 1}})
            row = await db.referral_partners.find_one_and_update({"_id": prior["_id"], "version": payload.version}, {"$set": updates, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER)
            if not row:
                raise ConflictError("Partner changed. Reload before editing account details.")
            await audit(db, session, actor, "partner_profile_updated", partner_id=partner_id, reason=payload.reason.strip(), kyc_review_required=identity_changed, previous={key: prior.get(key) for key in ("full_name", "email", "business_name")}, changed={key: updates[key] for key in ("full_name", "email", "business_name")})
            await notify(db, session, prior["user_id"], "Partner profile updated", "Your Owner updated permitted account details. Complete fresh KYC review if identity details changed.", partner_id)
        return public_row(row)

    async def correct_attribution(self, application_id, payload: AttributionCorrection, actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can authorize attribution corrections.")
        if len(payload.reason.strip()) < 3:
            raise ValidationError("A meaningful correction reason is required.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(self.db, session)
            application = await db.applications.find_one({"_id": to_object_id(application_id), "is_deleted": False})
            if not application or not application.get("partner_attribution"):
                raise NotFoundError("Attributed application not found.")
            previous = application["partner_attribution"]
            partner = await db.referral_partners.find_one({"_id": to_object_id(payload.partner_id), "is_deleted": False, "approval_status": "active", "kyc_status": "approved"})
            if not partner or payload.partner_id == previous["partner_id"]:
                raise ValidationError("Select a different active, KYC-approved Partner.")
            correction = {"previous": previous, "new_partner_id": payload.partner_id, "reason": payload.reason.strip(), "authorized_by": actor.require_id(), "authorized_at": utc_now(), "customer_authorization_confirmed": True, "existing_financial_entries_preserved": True}
            result = await db.applications.update_one({"_id": application["_id"], "version": payload.version}, {"$set": {"partner_attribution.partner_id": payload.partner_id, "updated_at": utc_now(), "updated_by": actor.require_id()}, "$push": {"partner_attribution_history": correction}, "$inc": {"version": 1}})
            if result.modified_count != 1:
                raise ConflictError("Application changed. Reload before correcting attribution.")
            await audit(db, session, actor, "partner_attribution_corrected", application_id=application_id, **correction)
        return {"application_id": application_id, "previous_partner_id": previous["partner_id"], "partner_id": payload.partner_id, "financial_history_preserved": True}

    async def _existing_application(self, user_id, product_id, request_key, partner_id, fingerprint=None, origin=None):
        prior = await self.db.applications.find_one({"partner_attribution.request_key": request_key, "is_deleted": False, "$or": [{"user_id": user_id}, {"partner_attribution.partner_id": partner_id}]})
        if prior:
            if (prior["user_id"] != user_id or prior["product_id"] != product_id or prior["partner_attribution"]["partner_id"] != partner_id
                    or origin and prior["partner_attribution"].get("origin") != origin
                    or fingerprint and prior["partner_attribution"].get("request_fingerprint") not in {None, fingerprint}):
                raise ConflictError("This referral request is unavailable. Contact AFS for review.")
            return Application.model_validate(prior)
        cursor = self.db.applications.find({"user_id": user_id, "product_id": product_id, "is_deleted": False, "partner_attribution.partner_id": {"$ne": partner_id}}, {"_id": 1}).sort("created_at", -1)
        batch = []

        async def check_batch(ids):
            closed = {row["application_id"] async for row in self.db.application_workflows.find({"application_id": {"$in": ids}, "is_deleted": False, "current_status": {"$in": ["disbursed", "rejected", "policy_issued"]}}, {"application_id": 1})}
            if any(application_id not in closed for application_id in ids):
                raise ConflictError("This customer/application requires AFS attribution review. No existing record was changed.")
        async for existing in cursor:
            batch.append(str(existing["_id"]))
            if len(batch) == 100:
                await check_batch(batch)
                batch = []
        if batch:
            await check_batch(batch)
        return None

    async def _create(self, actor, customer_user, customer, product_id, request_key, attribution, data):
        db = self.db
        partner_id = attribution["partner_id"]
        fingerprint = attribution.get("request_fingerprint")
        prior = await self._existing_application(customer_user.require_id(), product_id, request_key, partner_id, fingerprint, attribution["origin"])
        if prior:
            return prior
        # A request receipt is independent of the number of intentional applications.
        request_fence = token_digest(f"request:{partner_id}:{request_key}")
        await db.partner_referral_claims.update_one({"_id": request_fence}, {"$inc": {"revision": 1}}, upsert=True)
        # Every Partner request for this Customer/product touches the same fence.
        fence = token_digest(f"{customer_user.require_id()}:{product_id}")
        await db.partner_referral_claims.find_one_and_update({"_id": fence}, {"$inc": {"revision": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
        prior = await self._existing_application(customer_user.require_id(), product_id, request_key, partner_id, fingerprint, attribution["origin"])
        if prior:
            return prior
        customer_service = CustomerService(db, self.redis)
        form = await customer_service.get_form_definition("loan", product_id)
        attribution = {**attribution, "referral_id": str(uuid4()), "request_key": request_key, "created_at": utc_now(), "released_at": None, "state": "draft"}
        application = await customer_service._create_application(
            user_id=customer_user.require_id(), customer_id=customer.require_id() if customer else None, lead_id=None,
            product_category="loan", product_id=product_id, form_definition=form, actor=actor,
            request_key=request_key, partner_attribution=attribution,
        )
        application = await customer_service.update_application(application.require_id(), UpdateApplicationRequest(form_data=data), actor, _authorized_application=application)
        # Draft intake uses the existing allocator; referral review/status is unchanged.
        await db.applications.update_one({"_id": to_object_id(application.require_id())}, {"$set": {"auto_assignment_eligible": True, "assignment_pending": await AutoAssignment(db).pending_on_intake()}})
        await AutoAssignment(db).assign("applications", application.require_id(), actor)
        session = db.session if isinstance(db, PartnerSessionDB) else None
        await audit(db, session, actor, "partner_referral_created", partner_id=partner_id, application_id=application.require_id(), referral_id=attribution["referral_id"], origin=attribution["origin"], submission_mode=attribution["submission_mode"])
        row = await db.applications.find_one({"_id": to_object_id(application.require_id())})
        return Application.model_validate(row)

    async def manual(self, payload: ManualReferral, actor):
        from app.features.customer.assisted_pin import birth_date, initialize

        dob = birth_date(payload.date_of_birth)
        if not payload.customer_consent:
            raise ValidationError("Confirm the customer's authorization before recording their details.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            service = PartnerPortalService(bound, self.redis)
            partner = await service.eligible(actor, payload.product_id)
            users = UserRepository(bound)
            user = await users.find_by_mobile(payload.mobile, include_deleted=True)
            if user and (user.is_deleted or user.role != "customer"):
                raise ConflictError("This identity requires AFS review. No identity was changed.")
            if not user:
                # Same posture as the existing staff-assisted Customer workflow:
                # private random credential, unverified mobile, secure recovery required.
                user = User(mobile=payload.mobile, role="customer", password_hash=hash_password(secrets.token_urlsafe(24)), is_mobile_verified=False, must_change_password=True, created_by=actor.require_id())
                user_id = await users.insert(user)
                user = await users.find_by_id(user_id)
            canonical = CustomerService(bound, self.redis)
            customer = await canonical.get_own_customer(user)
            if customer and normalized_name(customer.full_name) != normalized_name(payload.full_name):
                raise ConflictError("This identity requires AFS review. No customer details were disclosed or changed.")
            if not customer:
                customer = await canonical._create_customer_from_profile(CompleteProfileRequest(full_name=payload.full_name, email=payload.email, date_of_birth=dob), user, converted_from_lead_id=None)
            application = await service._create(actor, user, customer, payload.product_id, str(payload.request_key), {
                "partner_id": str(partner["_id"]), "origin": "manual", "submission_mode": "partner_review_required", "customer_authorized": True,
                "request_fingerprint": hashlib.sha256(json.dumps(payload.model_dump(mode="json", exclude={"request_key"}), sort_keys=True).encode()).hexdigest(),
            }, payload.form_data)
            await initialize(bound, user.require_id(), customer.require_id(), dob or customer.date_of_birth, actor, application.require_id())
        return partner_application_view(application.model_dump(by_alias=True), include_form=True)

    async def link(self, payload: LinkRequest, actor):
        token = secrets.token_urlsafe(32)
        async with await self.db.client.start_session() as session, session.start_transaction():
            partner = await PartnerPortalService(PartnerSessionDB(self.db, session), self.redis).eligible(actor, payload.product_id)
            row = {"partner_id": str(partner["_id"]), "product_id": payload.product_id, "token_hash": token_digest(token), "token_encrypted": encrypt(token), "lifecycle_version": 0, "submission_mode": partner.get("submission_mode", "partner_review_required"), "created_at": utc_now(), "expires_at": utc_now() + timedelta(days=partner.get("link_lifetime_days", 7)), "status": "active", "used_by": None, "application_id": None, "is_deleted": False}
            result = await self.db.partner_customer_links.insert_one(row, session=session)
            await audit(self.db, session, actor, "partner_link_created", partner_id=row["partner_id"], link_id=str(result.inserted_id), product_id=payload.product_id, submission_mode=row["submission_mode"])
        return self.link_view(await self.db.partner_customer_links.find_one({"_id": result.inserted_id}))

    def link_view(self, row):
        result = public_row(row, exclude={"token_hash", "token_encrypted", "used_by", "application_id"})
        result["lifecycle_version"] = row.get("lifecycle_version", 0)
        result["status"] = ("deleted" if row.get("is_deleted") else "expired" if ensure_utc(row["expires_at"]) <= utc_now() or row["status"] == "expired" else "inactive" if row["status"] == "revoked" else "active" if row["status"] in {"active", "used"} else "inactive")
        result["path"] = None
        if row.get("token_encrypted") and not row.get("is_deleted"):
            try:
                token = decrypt(row["token_encrypted"])
                if token_digest(token) == row["token_hash"]:
                    result["path"] = "/partner-apply/" + token
            except Exception:  # noqa: BLE001 - malformed optional recovery metadata must not expose secrets
                result["path"] = None
        return result

    async def manage_link(self, link_id, payload, actor):
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            service = PartnerPortalService(bound, self.redis)
            partner = await service.eligible(actor)
            row = await bound.partner_customer_links.find_one({"_id": to_object_id(link_id), "partner_id": str(partner["_id"])})
            if not row:
                raise NotFoundError("Referral link not found.")
            if row.get("lifecycle_version", 0) != payload.version:
                raise ConflictError("Link changed. Refresh before trying again.")
            if row.get("is_deleted"):
                if payload.action == "delete":
                    return service.link_view(row)
                raise ConflictError("Deleted links cannot be reactivated. Generate a new link.")
            if row["status"] == "revoked" and payload.action != "delete":
                raise ConflictError("This link was revoked by the Owner and cannot be changed here.")
            if payload.action == "reactivate":
                await service.eligible(actor, row["product_id"])
                if ensure_utc(row["expires_at"]) <= utc_now():
                    raise ConflictError("The original validity period has ended. Generate a new link.")
                status = "active"
            else:
                status = "deleted" if payload.action == "delete" else "expired"
            updates = {"status": status, "updated_at": utc_now(), "updated_by": actor.require_id()}
            if payload.action == "delete":
                updates.update(is_deleted=True, deleted_at=utc_now(), deleted_by=actor.require_id())
            row = await bound.partner_customer_links.find_one_and_update({"_id": row["_id"]}, {"$set": updates, "$inc": {"lifecycle_version": 1}}, return_document=ReturnDocument.AFTER)
            await audit(bound, session, actor, "partner_link_" + payload.action, link_id=link_id, partner_id=str(partner["_id"]))
            return service.link_view(row)

    async def load_link(self, token):
        if not token or len(token) > 100:
            raise NotFoundError("Referral link is unavailable or expired.")
        row = await self.db.partner_customer_links.find_one({"token_hash": token_digest(token), "is_deleted": False})
        if not row or row["status"] not in {"active", "used"} or ensure_utc(row["expires_at"]) <= utc_now():
            raise NotFoundError("Referral link is unavailable or expired.")
        partner = await self.db.referral_partners.find_one({"_id": to_object_id(row["partner_id"]), "is_deleted": False})
        if not partner:
            raise NotFoundError("Referral link is unavailable or expired.")
        try:
            user = await UserRepository(self.db).find_by_id(partner["user_id"])
            await self.eligible(user, reserve=False)
        except (ForbiddenError, ValidationError, NotFoundError):
            raise NotFoundError("Referral link is unavailable or expired.") from None
        # Preserve an understandable coverage error without modifying the link.
        await self.eligible(user, row["product_id"], reserve=False)
        return row

    async def claim(self, token, payload: LinkClaim, actor):
        if actor.role != "customer":
            raise ForbiddenError("Log in with the Customer account for this referral.")
        if payload.customer_consent is not True:
            raise ValidationError("Consent to share this application with the referring Partner is required.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            service = PartnerPortalService(bound, self.redis)
            row = await service.load_link(token)
            partner_row = await bound.referral_partners.find_one({"_id": to_object_id(row["partner_id"])})
            partner_user = await UserRepository(bound).find_by_id(partner_row["user_id"])
            await service.eligible(partner_user, row["product_id"])
            # A shared write fence serializes claims against expiry/deletion.
            await bound.partner_customer_links.update_one({"_id": row["_id"]}, {"$inc": {"claim_revision": 1}, "$set": {"last_used_at": utc_now()}})
            canonical = CustomerService(bound, self.redis)
            customer = await canonical.get_own_customer(actor)
            application = await service._create(actor, actor, customer, row["product_id"], str(payload.request_key), {"partner_id": row["partner_id"], "origin": "link", "link_id": str(row["_id"]), "submission_mode": row["submission_mode"], "customer_authorized": payload.customer_consent, "customer_consent_at": utc_now(), "request_fingerprint": token_digest(f"link:{actor.require_id()}:{row['partner_id']}:{row['_id']}")}, {})
            if application.partner_attribution.get("link_id") != str(row["_id"]):
                raise ConflictError("This application has an existing referral context and requires AFS review.")
        return {"application_id": application.require_id()}

    async def own_application(self, application_id, actor):
        row = await self.db.applications.find_one({"_id": to_object_id(application_id), "is_deleted": False})
        if not row or not row.get("partner_attribution"):
            raise NotFoundError("Referral not found.")
        partner = await PartnerKycService(self.db).partner(actor)
        if row["partner_attribution"]["partner_id"] != str(partner["_id"]):
            raise NotFoundError("Referral not found.")
        return Application.model_validate(row)

    async def edit(self, application_id, payload: ReferralEdit, actor):
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            application = await PartnerPortalService(bound, self.redis).own_application(application_id, actor)
            await PartnerPortalService(bound, self.redis).eligible(actor)
            if application.partner_attribution["state"] != "draft" or application.status != "draft":
                raise ConflictError("Only draft referrals may be edited.")
            if application.version != payload.version:
                raise ConflictError("Referral changed. Reload before editing.")
            await CustomerService(bound, self.redis).update_application(application_id, UpdateApplicationRequest(form_data=payload.form_data), actor, _authorized_application=application)
            await audit(bound, session, actor, "partner_referral_updated", partner_id=application.partner_attribution["partner_id"], application_id=application_id)
        return partner_application_view((await self.own_application(application_id, actor)).model_dump(by_alias=True), include_form=True)

    async def customer_submission_updates(self, application, actor):
        attribution = application.partner_attribution
        partner = await self.db.referral_partners.find_one({"_id": to_object_id(attribution["partner_id"]), "is_deleted": False})
        if not partner:
            raise ConflictError("The referral requires AFS review.")
        user = await UserRepository(self.db).find_by_id(partner["user_id"])
        await self.eligible(user, application.product_id)
        direct = attribution["submission_mode"] == "direct_to_afs" and attribution["origin"] == "link"
        now = utc_now()
        session = self.db.session if isinstance(self.db, PartnerSessionDB) else None
        await audit(self.db, session, actor, "partner_customer_application_submitted", partner_id=str(partner["_id"]), application_id=application.require_id(), submission_mode=attribution["submission_mode"])
        await notify(self.db, session, user.require_id(), "Customer referral submitted", "A Customer application was submitted through your referral link.", str(partner["_id"]))
        if direct:
            owners = await self.db.users.find({"role": "owner", "status": "active", "is_deleted": False}, {"_id": 1}).to_list(None)
            for owner in owners:
                await notify(self.db, session, str(owner["_id"]), "Partner referral entered AFS", "A Customer link application entered Document Collection through its snapshotted Direct to AFS mode.", str(partner["_id"]))
        return {"partner_attribution.state": "submitted_to_afs" if direct else "partner_review", "partner_attribution.customer_submitted_at": now,
                **({"partner_attribution.released_at": now, "auto_assignment_eligible": True, "assignment_pending": await AutoAssignment(self.db).pending_on_intake()} if direct else {})}

    async def action(self, application_id, payload: ReferralAction, actor):
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            service = PartnerPortalService(bound, self.redis)
            application = await service.own_application(application_id, actor)
            await service.eligible(actor)
            attribution = application.partner_attribution
            if attribution["state"] == "submitted_to_afs":
                return partner_application_view(application.model_dump(by_alias=True), include_form=True)
            if payload.action == "submit_to_afs":
                await service.eligible(actor, application.product_id)
            if application.version != payload.version:
                raise ConflictError("Referral changed. Reload before submitting.")
            if (payload.action == "submit_to_afs" and attribution["state"] != "partner_review"
                    and not (attribution.get("origin") == "manual" and attribution["state"] == "draft")):
                raise ValidationError("Review the referral before submitting it to AFS.")
            changes = {"partner_attribution.state": "partner_review"}
            if payload.action == "submit_to_afs":
                changes.update({"partner_attribution.state": "submitted_to_afs", "partner_attribution.released_at": utc_now(), "partner_attribution.reviewed_by": actor.require_id(), "partner_attribution.reviewed_at": utc_now(), "auto_assignment_eligible": True, "assignment_pending": await AutoAssignment(bound).pending_on_intake()})
            row = await bound.applications.find_one_and_update({"_id": to_object_id(application_id), "version": payload.version}, {"$set": changes, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER)
            if not row:
                raise ConflictError("Referral changed concurrently.")
            if payload.action == "submit_to_afs":
                user = await UserRepository(bound).find_by_id(application.user_id)
                canonical = CustomerService(bound, self.redis)
                if row["status"] == "draft":
                    await canonical.submit_application(application_id, SubmitApplicationRequest(), user)
                else:
                    await AutoAssignment(bound).assign("applications", application_id, user)
                    await canonical._ensure_submitted_case(Application.model_validate(row))
            await audit(bound, session, actor, "partner_referral_reviewed" if payload.action == "review" else "partner_referral_released", partner_id=attribution["partner_id"], application_id=application_id, referral_id=attribution["referral_id"])
            if payload.action == "submit_to_afs":
                await notify(bound, session, actor.require_id(), "Referral submitted to AFS", "Your reviewed application entered AFS Document Collection.", attribution["partner_id"])
                owners = await bound.users.find({"role": "owner", "status": "active", "is_deleted": False}, {"_id": 1}).to_list(None)
                for owner in owners:
                    await notify(bound, session, str(owner["_id"]), "Partner referral entered AFS", "A Partner reviewed and submitted a referral to Document Collection.", attribution["partner_id"])
        return partner_application_view((await self.own_application(application_id, actor)).model_dump(by_alias=True), include_form=True)

    async def detail(self, application_id, actor):
        from app.features.customer import mappers
        from app.features.customer.field_validation import validate_form_data

        application = await self.own_application(application_id, actor)
        canonical = CustomerService(self.db, self.redis)
        form = await canonical.get_form_definition_by_id(application.form_definition_id)
        documents = await canonical._documents.find_current_for_application(application_id)
        names = await canonical.resolve_document_type_name_map({item.document_type_id for item in form.required_documents})
        product = await self.db.loan_products.find_one({"_id": to_object_id(application.product_id), "is_deleted": False})
        result = partner_application_view(application.model_dump(by_alias=True), include_form=True)
        result["product_name"] = product["name"] if product else "Unavailable product"
        result["form"] = mappers.form_definition_to_response(form, names, product["name"] if product else "Unavailable product").model_dump()
        result["validation_errors"] = validate_form_data(form.fields, application.form_data)
        for group in form.repeatable_groups:
            blocks = application.form_data.get(group.key) or []
            if len(blocks) < group.min_count:
                result["validation_errors"].append(f"{group.label}: at least {group.min_count} required.")
            for block in blocks:
                result["validation_errors"].extend(validate_form_data(group.fields, block))
        result["missing_documents"] = [names.get(item.document_type_id, item.document_type_id) for item in form.required_documents if item.required and not item.hidden and not any(doc.document_type_id == item.document_type_id for doc in documents)]
        result["documents"] = [mappers.document_to_response(document, names.get(document.document_type_id, "Document"), canonical.document_download_url(document)).model_dump() for document in documents]
        return result

    async def upload_document(self, application_id, document_type_id, side, upload, password, actor, *, version=None):
        application = await self.own_application(application_id, actor)
        await self.eligible(actor)
        if version is not None and application.version != version:
            raise ConflictError("Application changed. Reload before uploading.")
        if application.partner_attribution.get("released_at"):
            existing = await self.db.application_documents.find_one({"application_id": application_id, "document_type_id": document_type_id, "side": side, "is_current": True, "is_deleted": False, "document_status": {"$ne": "not_available"}, "verification_status": {"$ne": "rejected"}})
            if existing:
                raise ConflictError("Only missing or rejected documents may be uploaded after submission.")
        canonical = CustomerService(self.db, self.redis)
        form = await canonical.get_form_definition_by_id(application.form_definition_id)
        required = next((item for item in form.required_documents if item.document_type_id == document_type_id and not item.hidden), None)
        if not required:
            raise ValidationError("This document is not in the application's product form.")
        # Product Schema and canonical upload/confirm validation are shared with
        # the Customer Portal. Application files do not inherit Partner KYC's
        # separate ten-MB / PDF-page / image-processing rules.
        limit = required.max_size_mb * 1024 * 1024 if required.max_size_mb is not None else None
        data = await upload.read(limit + 1 if limit is not None else -1)
        if not data or (limit is not None and len(data) > limit):
            raise ValidationError("The document exceeds the product's upload limit or is empty.")
        from pathlib import PurePath
        suffix = PurePath(upload.filename or "document").suffix.lower()
        file_name = secrets.token_hex(20) + suffix
        mime = upload.content_type or "application/octet-stream"
        _, key = await canonical.get_document_upload_url(application_id, document_type_id, file_name, actor, mime, _authorized_application=application)
        try:
            await asyncio.to_thread(get_s3_client().put_object, Bucket=get_storage_config().bucket_name, Key=key, Body=data, ContentType=mime, ServerSideEncryption="AES256")
            async with await self.db.client.start_session() as session, session.start_transaction():
                bound = PartnerSessionDB(self.db, session)
                fresh = await PartnerPortalService(bound, self.redis).own_application(application_id, actor)
                await PartnerPortalService(bound, self.redis).eligible(actor)
                if version is not None and fresh.version != version:
                    raise ConflictError("Application changed while uploading. Reload the latest application.")
                if fresh.partner_attribution.get("released_at"):
                    existing = await bound.application_documents.find_one({"application_id": application_id, "document_type_id": document_type_id, "side": side, "is_current": True, "is_deleted": False, "document_status": {"$ne": "not_available"}, "verification_status": {"$ne": "rejected"}})
                    if existing:
                        raise ConflictError("Only missing or rejected documents may be uploaded after submission.")
                document = await CustomerService(bound, self.redis).confirm_document(application_id, ConfirmDocumentRequest(document_type_id=document_type_id, file_name=file_name, s3_key=key, content_type=mime, side=side, password=password), actor, _authorized_application=fresh)
                # Serialize concurrent AFS submission against this upload.
                touched = await bound.applications.update_one({"_id": to_object_id(application_id), "version": fresh.version}, {"$inc": {"version": 1}, "$set": {"updated_at": utc_now(), "updated_by": actor.require_id()}})
                if touched.modified_count != 1:
                    raise ConflictError("Referral changed while uploading.")
                await audit(bound, session, actor, "partner_referral_document_uploaded", partner_id=fresh.partner_attribution["partner_id"], application_id=application_id, document_id=document.require_id())
        except Exception as exc:
            if isinstance(exc, PyMongoError) and not exc.has_error_label("TransientTransactionError"):
                # Network/commit failures may have committed. Keep a durable Owner
                # review reference when audit storage is available, never erase it.
                try:
                    await audit(self.db, None, actor, "partner_referral_upload_unconfirmed", application_id=application_id, s3_key=key)
                except Exception:  # noqa: BLE001 - a database outage must not trigger destructive cleanup
                    logging.getLogger(__name__).warning("Unconfirmed application upload retained; audit storage unavailable.")
                raise ConflictError("Upload confirmation is pending. Reload the application before retrying; no stored document was removed.") from None
            # An ambiguous commit must never remove a possibly committed document.
            # If MongoDB cannot establish non-reference, retain the object for review.
            if await self.db.application_documents.find_one({"s3_key": key}):
                raise
            try:
                await asyncio.to_thread(get_s3_client().delete_object, Bucket=get_storage_config().bucket_name, Key=key)
            except Exception:  # noqa: BLE001 - durable retry; preserve original failure
                await self.db.bin_file_cleanup.update_one({"_id": token_digest("partner-upload:" + key)}, {"$setOnInsert": {"key": key, "done": False, "created_at": utc_now(), "error": "Unconfirmed partner upload cleanup pending"}}, upsert=True)
            if isinstance(exc, OperationFailure) and exc.has_error_label("TransientTransactionError"):
                raise ConflictError("Application changed while uploading. Reload before retrying.") from None
            raise
        return {**public_row(document.model_dump(by_alias=True), exclude={"password_encrypted"}), "application_version": fresh.version + 1}

    async def document_url(self, application_id, document_id, actor):
        application = await self.own_application(application_id, actor)
        canonical = CustomerService(self.db, self.redis)
        document = await canonical._documents.find_by_id(document_id)
        if not document or document.application_id != application_id:
            raise NotFoundError("Document not found.")
        async with await self.db.client.start_session() as session, session.start_transaction():
            await audit(self.db, session, actor, "partner_referral_document_accessed", partner_id=application.partner_attribution["partner_id"], application_id=application_id, document_id=document_id)
        return {"url": canonical.document_download_url(document)}


    async def document_history(self, application_id, document_type_id, actor):
        from app.features.customer import mappers
        application = await self.own_application(application_id, actor)
        canonical = CustomerService(self.db, self.redis)
        documents = await canonical.get_document_history(application_id, document_type_id, actor, _authorized_application=application)
        names = await canonical.resolve_document_type_name_map({document_type_id})
        return [mappers.document_to_response(doc, names.get(document_type_id, "Document"), canonical.document_download_url(doc)).model_dump() for doc in documents]

    async def not_available(self, application_id, document_type_id, actor, version):
        from app.features.customer import mappers
        async with await self.db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(self.db, session)
            application = await PartnerPortalService(bound, self.redis).own_application(application_id, actor)
            await PartnerPortalService(bound, self.redis).eligible(actor)
            if application.status != "draft" or application.partner_attribution["state"] != "draft":
                raise ConflictError("Only draft referrals may be edited.")
            if version != application.version:
                raise ConflictError("Application changed. Reload before editing.")
            canonical = CustomerService(bound, self.redis)
            document = await canonical.mark_document_not_available(application_id, document_type_id, actor, _authorized_application=application)
            names = await canonical.resolve_document_type_name_map({document_type_id})
            return {**mappers.document_to_response(document, names.get(document_type_id, "Document"), None).model_dump(), "application_version": version + 1}
