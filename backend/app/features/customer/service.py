from app.shared.customer_identity import pan_search_digest

"""Module 6B — Customer Onboarding & Application Flow business logic.

Reuses, read-only unless noted: Module 6A's `LeadRepository`, Module 2's
`EmployeeRepository`, Module 4's `LoanProductRepository`/`InsuranceProductRepository`/
`DocumentTypeRepository`, and Auth's `UserRepository`/`AuthService` (the latter is
actively called, not just read — see docs/decisions/DECISIONS.md #046/#049 for exactly
how Auth's invitation-only signup model is reused for both onboarding flows without a
single line changed under app/features/auth/).
"""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from app.config.security import get_security_policy
from app.config.settings import get_settings
from app.constants.roles import CUSTOMER, EMPLOYEE, OWNER
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.auth.models import ACCOUNT_STATUS_ACTIVE, User
from app.features.auth.repository import UserRepository
from app.features.auth.service import AuthService, RequestContext
from app.features.communication.constants import Channel, TemplateCategory
from app.features.communication.service import CommunicationService
from app.features.customer.constants import (
    ApplicationStatus,
    AuditEvent,
    DocumentAvailabilityStatus,
    DocumentSide,
    DocumentVerificationStatus,
    LeadTimelineEvent,
    LinkResolution,
    SchemaStatus,
    SecureLinkStatus,
)
from app.features.customer.field_validation import (
    is_field_visible,
    normalize_field_value,
    validate_form_data,
)
from app.features.customer.mappers import field_to_response, required_document_to_response
from app.features.customer.models import (
    Address,
    Application,
    ApplicationDocument,
    ApplicationFormDefinition,
    Customer,
    FieldCondition,
    FieldValidation,
    FormFieldDefinition,
    RepeatableGroupDefinition,
    RequiredDocumentDefinition,
    SecureLink,
)
from app.features.customer.repository import (
    ApplicationDocumentRepository,
    ApplicationFormDefinitionRepository,
    ApplicationRepository,
    CustomerRepository,
    SecureLinkRepository,
)
from app.features.customer.schemas import (
    CompleteDirectRegistrationRequest,
    CompleteProfileRequest,
    ConfirmDocumentRequest,
    CreatableProductItem,
    DirectRegisterRequest,
    DocumentGroupPreview,
    DocumentPreviewItem,
    FormDefinitionCreateRequest,
    FormDefinitionUpdateRequest,
    MessageItem,
    PortalDashboardResponse,
    RaiseSupportRequestRequest,
    RelationshipManagerResponse,
    SchemaAuditEntryResponse,
    SchemaCompareResponse,
    SchemaFieldDiffEntry,
    StartApplicationRequest,
    SubmitApplicationRequest,
    SupportRequestResponse,
    TimelineEntryResponse,
    UpdateApplicationRequest,
    UpdateProfileRequest,
)
from app.features.employee.models import Employee
from app.features.employee.repository import EmployeeRepository
from app.features.leads.constants import LeadActivityType
from app.features.leads.models import Lead, LeadActivity
from app.features.leads.repository import LeadActivityRepository, LeadRepository
from app.features.reminders.constants import NotificationType
from app.features.reminders.schemas import CreateTaskRequest
from app.features.reminders.service import RemindersService
from app.features.system_settings.constants import MasterDataStatus
from app.features.system_settings.repository import (
    DocumentTypeRepository,
    InsuranceCategoryRepository,
    InsuranceProductRepository,
    LeadSourceRepository,
    LoanProductRepository,
)
from app.features.workflow_engine.constants import WorkflowAuditEvent
from app.features.workflow_engine.models import ApplicationWorkflow
from app.features.workflow_engine.repository import (
    ApplicationStatusHistoryRepository,
    ApplicationWorkflowRepository,
    WorkflowDefinitionRepository,
)
from app.security.encryption import encrypt
from app.security.password import hash_password
from app.services.storage.client import (
    generate_presigned_download_url,
    generate_presigned_upload_url,
    get_object_size,
)
from app.shared.audit_log import write_audit_log
from app.utils.datetime import ensure_utc, utc_now
from app.utils.helpers import to_object_id
from app.utils.id_generator import IdPrefix, generate_id

_UPLOAD_URL_EXPIRE_SECONDS = 300
_DOWNLOAD_URL_EXPIRE_SECONDS = 300
_NO_ASSIGNMENT_SENTINEL = "___none___"

# Short, opaque public code — see SecureLink's own docstring for why this replaced a JWT.
# Alphabet excludes 0/O/1/I/L (easily confused when read aloud or texted); crypto-random
# via `secrets`, matching the codebase's own established convention (app/security/otp.py).
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 10


def _generate_secure_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def _date_to_datetime(value: date | None) -> datetime | None:
    if value is None:
        return None
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


class CustomerService:
    def __init__(self, db: AsyncIOMotorDatabase[Any], redis: Redis) -> None:
        self._db = db
        self._redis = redis
        self._customers = CustomerRepository(db)
        self._applications = ApplicationRepository(db)
        self._documents = ApplicationDocumentRepository(db)
        self._form_defs = ApplicationFormDefinitionRepository(db)
        self._secure_links = SecureLinkRepository(db)
        self._leads = LeadRepository(db)
        self._lead_activities = LeadActivityRepository(db)
        self._lead_sources = LeadSourceRepository(db)
        self._users = UserRepository(db)
        self._employees = EmployeeRepository(db)
        self._loan_products = LoanProductRepository(db)
        self._insurance_categories = InsuranceCategoryRepository(db)
        self._insurance_products = InsuranceProductRepository(db)
        self._document_types = DocumentTypeRepository(db)
        self._auth = AuthService(db, redis)
        # Reuses Module 9C's real send path directly rather than through its own
        # audit-log-poller trigger (the pattern every other frozen module uses) — a
        # deliberate, narrow, explicitly-requested exception for this feature only
        # ("use existing communication services, no duplicate logic"). See
        # CommunicationService.send_now's own docstring.
        self._comm = CommunicationService(db)
        # Phase 5 (Customer Portal) — read-only reuse of the frozen Workflow Engine
        # (Module 6C) and Reminder Engine (Module 6D); no line changes under either
        # feature, same composition pattern this module has always used.
        self._workflows = ApplicationWorkflowRepository(db)
        self._status_history = ApplicationStatusHistoryRepository(db)
        self._workflow_defs = WorkflowDefinitionRepository(db)
        self._reminders = RemindersService(db)

    async def _log_lead_timeline(self, lead_id: str, event_type: str, metadata: dict[str, Any] | None = None) -> None:
        await self._lead_activities.insert(LeadActivity(lead_id=lead_id, event_type=event_type, metadata=metadata))

    # ================================================================== onboarding: Flow 1 (secure link)

    async def _generate_unique_code(self) -> str:
        for _ in range(5):
            code = _generate_secure_code()
            if not await self._secure_links.code_exists(code):
                return code
        raise ValidationError("Could not generate a unique secure link right now — please try again.")

    async def generate_secure_link(
        self, lead_id: str, actor: User, *, expiry_minutes: int | None = None, one_time_use: bool = True, notify_channels: list[str] | None = None,
    ) -> SecureLink:
        lead = await self._leads.find_by_id(lead_id)
        if lead is None:
            raise NotFoundError("Lead not found.")
        if await self._customers.find_by_lead_id(lead_id) is not None:
            raise ConflictError("This lead has already been converted to a customer.")

        # Generating a link while one is already active replaces it (this is what
        # "Regenerate" on the Lead Details card does — the same endpoint, not a
        # separate one) — the old link stops working immediately.
        prior_active = await self._secure_links.find_active_for_lead(lead_id)
        for old_link in prior_active:
            await self._secure_links.update(old_link.require_id(), {"status": SecureLinkStatus.REVOKED}, updated_by=actor.require_id())

        secure_code = await self._generate_unique_code()
        minutes = expiry_minutes if expiry_minutes is not None else get_security_policy().secure_link_expire_minutes
        expires_at = utc_now() + timedelta(minutes=minutes)

        link = SecureLink(lead_id=lead_id, secure_code=secure_code, expires_at=expires_at, one_time_use=one_time_use, created_by=actor.require_id())
        link_id = await self._secure_links.insert(link)

        event_type = LeadTimelineEvent.SECURE_LINK_REGENERATED if prior_active else LeadTimelineEvent.SECURE_LINK_GENERATED
        await self._log_lead_timeline(lead_id, event_type, {"link_id": link_id})
        await write_audit_log(self._db, event_type=AuditEvent.SECURE_LINK_GENERATED, user_id=actor.require_id(), metadata={"lead_id": lead_id})

        created = await self._secure_links.find_by_id(link_id)
        assert created is not None

        if notify_channels:
            created = await self.notify_secure_link(created.require_id(), notify_channels, actor, lead=lead)

        return created

    async def get_current_secure_link(self, lead_id: str) -> SecureLink | None:
        """The Lead Details card's own read — whichever link was generated most
        recently for this lead, regardless of its current status, so the card can show
        "Disabled"/"Used" instead of silently reverting to "Not Generated"."""
        if await self._leads.find_by_id(lead_id) is None:
            raise NotFoundError("Lead not found.")
        return await self._secure_links.find_latest_for_lead(lead_id)

    async def disable_secure_link(self, link_id: str, actor: User) -> SecureLink:
        link = await self._secure_links.find_by_id(link_id)
        if link is None:
            raise NotFoundError("Link not found.")
        updated = await self._secure_links.update(link_id, {"status": SecureLinkStatus.REVOKED}, updated_by=actor.require_id())
        await self._log_lead_timeline(link.lead_id, LeadTimelineEvent.SECURE_LINK_DISABLED, {"link_id": link_id})
        await write_audit_log(self._db, event_type=AuditEvent.SECURE_LINK_REVOKED, user_id=actor.require_id(), metadata={"link_id": link_id})
        return updated or link

    async def log_secure_link_ui_event(self, link_id: str, event_type: str, actor: User) -> None:
        """Records a pure client-side interaction (Copy / staff-side Open) on the Lead's
        timeline — these never hit the resolve/claim path, so nothing else observes them
        server-side unless the frontend explicitly reports it here."""
        link = await self._secure_links.find_by_id(link_id)
        if link is None:
            raise NotFoundError("Link not found.")
        await self._log_lead_timeline(link.lead_id, event_type, {"link_id": link_id, "by": actor.require_id()})

    def build_secure_link_url(self, secure_code: str) -> str:
        base = get_settings().frontend_base_url.rstrip("/")
        return f"{base}/apply/{secure_code}"

    async def resolve_secure_link_creator_contact(self, user_id: str | None) -> dict[str, str | None] | None:
        """Staff contact info for `SecureLink.created_by` — an Employee's own record if
        the actor was an Employee, else the Owner's own mobile (Owners have no Employee
        record), else None (e.g. the actor's account was later removed). Backs both
        `resolve_secure_link_creator_name` (Lead Details display) and the public
        Expired-link "Contact your Relationship Manager" card."""
        if user_id is None:
            return None
        employee = await self._employees.find_by_user_id(user_id)
        if employee is not None:
            return {"name": employee.display_name, "mobile": employee.mobile, "email": employee.email}
        user = await self._users.find_by_id(user_id)
        if user is not None and user.role == OWNER:
            return {"name": "Owner", "mobile": user.mobile, "email": None}
        return None

    async def resolve_secure_link_creator_name(self, user_id: str | None) -> str | None:
        contact = await self.resolve_secure_link_creator_contact(user_id)
        return contact["name"] if contact else None

    async def notify_secure_link(self, link_id: str, channels: list[str], actor: User, *, lead: Lead | None = None) -> SecureLink:
        link = await self._secure_links.find_by_id(link_id)
        if link is None:
            raise NotFoundError("Link not found.")
        if lead is None:
            lead = await self._leads.find_by_id(link.lead_id)
            if lead is None:
                raise NotFoundError("The lead behind this link no longer exists.")

        variables = {"customer_name": lead.full_name, "secure_link": self.build_secure_link_url(link.secure_code)}
        status_map: dict[str, str] = dict(link.notification_status or {})
        for channel in channels:
            recipient = lead.mobile if channel in (Channel.WHATSAPP, Channel.SMS) else lead.email
            if not recipient:
                status_map[channel] = "no_recipient"
                continue
            # entity_type/entity_id link this send to the Lead itself (generalized in
            # Stage 3 — previously a fixed "secure_link" placeholder with no real entity
            # id), so it now appears in the Lead's own Messages panel/history.
            sent, _queue_item_id, _error = await self._comm.send_now(
                channel=channel, recipient=recipient, category=TemplateCategory.SECURE_LINK, variables=variables,
                actor=actor, entity_type="lead", entity_id=lead.require_id(),
            )
            status_map[channel] = "sent" if sent else "failed"

        updated = await self._secure_links.update(link_id, {"notification_status": status_map}, updated_by=actor.require_id())
        await self._log_lead_timeline(link.lead_id, LeadTimelineEvent.SECURE_LINK_SHARED, {"link_id": link_id, "channels": channels})
        return updated or link

    async def _load_secure_link_by_code(self, secure_code: str) -> tuple[Lead | None, SecureLink | None, str, Application | None]:
        """Never raises — every outcome (not found / expired / disabled / already used /
        already submitted / valid) is a normal, expected result the public resolve
        endpoint reports back as data (`LinkResolution`), not an HTTP error, so the
        frontend can route straight to the right dedicated page without parsing error
        codes. See docs/decisions/DECISIONS.md for why this shape was chosen."""
        link = await self._secure_links.find_by_code(secure_code)
        if link is None:
            return None, None, LinkResolution.NOT_FOUND, None
        if link.status == SecureLinkStatus.REVOKED:
            return None, link, LinkResolution.DISABLED, None
        if utc_now() >= ensure_utc(link.expires_at):
            return None, link, LinkResolution.EXPIRED, None

        lead = await self._leads.find_by_id(link.lead_id)
        if lead is None:
            return None, link, LinkResolution.NOT_FOUND, None

        submitted = await self._applications.find_many({"lead_id": link.lead_id, "status": ApplicationStatus.SUBMITTED}, limit=1)
        if submitted:
            return lead, link, LinkResolution.ALREADY_SUBMITTED, submitted[0]

        if link.one_time_use and link.status == SecureLinkStatus.USED:
            # `claim_secure_link` marks the link USED the moment a draft application
            # starts — long before submission. Re-resolving the same link later (a
            # reload, or the return trip from /login) must not dead-end a customer who
            # is simply continuing their own in-progress draft: only a link with no
            # application on this lead at all is genuinely "used up with nothing to
            # resume." `claim_secure_link` itself is idempotent (reuses the existing
            # draft), so routing back through VALID here is safe.
            has_draft = await self._applications.find_many({"lead_id": link.lead_id}, limit=1)
            if not has_draft:
                return None, link, LinkResolution.ALREADY_USED, None

        return lead, link, LinkResolution.VALID, None

    async def get_secure_link_public_status(self, secure_code: str) -> dict[str, Any]:
        lead, link, resolution, submitted_application = await self._load_secure_link_by_code(secure_code)

        if link is not None:
            was_first_open = link.last_opened_at is None
            await self._secure_links.update(link.require_id(), {"last_opened_at": utc_now()})
            if was_first_open:
                await self._log_lead_timeline(link.lead_id, LeadTimelineEvent.CUSTOMER_OPENED_LINK, {"link_id": link.require_id()})

        if resolution == LinkResolution.ALREADY_SUBMITTED and submitted_application is not None:
            return {
                "link_status": resolution,
                "application_reference": submitted_application.application_code,
                "submitted_at": submitted_application.submitted_at,
                "application_status": submitted_application.status,
            }
        if resolution == LinkResolution.EXPIRED and link is not None:
            rm = await self.resolve_secure_link_creator_contact(link.created_by)
            return {
                "link_status": resolution,
                "relationship_manager_name": rm["name"] if rm else None,
                "relationship_manager_mobile": rm["mobile"] if rm else None,
                "relationship_manager_email": rm["email"] if rm else None,
            }
        if resolution != LinkResolution.VALID or lead is None:
            return {"link_status": resolution}

        assert link is not None
        existing_user = await self._users.find_by_mobile(lead.mobile)
        has_active_account = existing_user is not None and existing_user.status == ACCOUNT_STATUS_ACTIVE
        return {
            "link_status": resolution,
            "full_name": lead.full_name,
            "mobile": lead.mobile,
            "email": lead.email,
            "product_category": lead.product_category,
            "product_id": lead.product_id,
            "product_name": await self.resolve_product_name(lead.product_category, lead.product_id),
            "has_active_account": has_active_account,
            "lead_reference": lead.lead_code,
            "created_by_name": await self.resolve_secure_link_creator_name(link.created_by),
            "link_created_at": link.created_at,
        }

    async def _resolve_valid_link(self, secure_code: str) -> tuple[Lead, SecureLink]:
        lead, link, resolution, _ = await self._load_secure_link_by_code(secure_code)
        if resolution == LinkResolution.NOT_FOUND:
            raise NotFoundError("This link is invalid.")
        if resolution == LinkResolution.EXPIRED:
            raise ValidationError("This link has expired.")
        if resolution == LinkResolution.DISABLED:
            raise ForbiddenError("This link has been disabled.")
        if resolution == LinkResolution.ALREADY_USED:
            raise ConflictError("This link has already been used.")
        if resolution == LinkResolution.ALREADY_SUBMITTED:
            raise ConflictError("This application has already been submitted.")
        assert lead is not None and link is not None
        return lead, link

    async def claim_secure_link(self, secure_code: str, actor: User) -> Application:
        lead, link = await self._resolve_valid_link(secure_code)
        if actor.mobile != lead.mobile:
            raise ForbiddenError("This application does not belong to your account.")

        lead_id = lead.require_id()
        # Under the production registration flow (CustomerService.complete_direct_registration)
        # the Customer profile already exists by the time a link is claimed — unlike the
        # older lazy-conversion path, which left this to `complete_profile` later.
        customer = await self._customers.find_by_user_id(actor.require_id())
        if not lead.account_created:
            lead_update: dict[str, Any] = {"user_id": actor.require_id(), "account_created": True, "account_created_at": utc_now()}
            if customer is not None:
                lead_update["customer_id"] = customer.require_id()
            await self._leads.update(lead_id, lead_update)

        existing = await self._applications.find_many({"lead_id": lead_id, "user_id": actor.require_id()}, limit=1)
        if existing:
            application = existing[0]
        else:
            form_def = await self._get_or_error_form_definition(lead.product_category, lead.product_id)
            application = await self._create_application(
                user_id=actor.require_id(), customer_id=customer.require_id() if customer else None, lead_id=lead_id,
                product_category=lead.product_category, product_id=lead.product_id, form_definition=form_def, actor=actor,
                initial_assigned_to=lead.assigned_to,
            )
            await self._log_lead_timeline(lead_id, LeadTimelineEvent.CUSTOMER_STARTED_APPLICATION, {"application_id": application.require_id()})

        if link.status != SecureLinkStatus.USED:
            await self._secure_links.update(
                link.require_id(), {"status": SecureLinkStatus.USED, "used_by_user_id": actor.require_id(), "used_at": utc_now()}
            )
            await write_audit_log(self._db, event_type=AuditEvent.SECURE_LINK_CLAIMED, user_id=actor.require_id(), metadata={"lead_id": lead_id})
        return application

    # ================================================================== onboarding: Flow 2 (direct portal)

    async def start_direct_registration(self, payload: DirectRegisterRequest, ctx: RequestContext) -> dict[str, Any]:
        from app.features.auth.pin_service import PinService, Start

        return await PinService(self._auth).start(Start(mobile=payload.mobile, purpose="REGISTRATION"), ctx)

    async def complete_direct_registration(self, payload: CompleteDirectRegistrationRequest) -> None:
        """Consume shared OTP authorization and atomically create User + Customer.

        No User, password or customer profile exists before verified ownership.
        MongoDB transaction support is required; there is no unsafe fallback.
        """
        from bson import ObjectId
        from pymongo.errors import DuplicateKeyError, OperationFailure

        from app.features.auth.pin_service import digest
        from app.security.pin import hash_pin
        from app.shared.audit_log import AuditLog

        qr_registration = None
        if payload.qr_entry_token:
            from app.features.public_qr.service import PermanentQR
            qr_registration = await PermanentQR(self._db).validate_registration(payload.qr_entry_token)
        now = utc_now()
        proof_filter = {
            "authorization_hash": digest(payload.authorization), "state": "verified",
            "purpose": "REGISTRATION", "mobile": payload.mobile,
            "authorization_expires_at": {"$gt": now},
        }
        proof = await self._db.auth_pin_challenges.find_one(proof_filter)
        if not proof:
            raise ValidationError("Mobile verification is invalid, expired or already used.")
        import hmac

        from app.features.auth.pin_service import otp_digest

        if hmac.compare_digest(
            proof.get("used_otp_hash", ""), otp_digest(proof["challenge_id"], payload.pin)
        ):
            raise ValidationError("Choose a PIN different from the verification code.")
        if await self._db.users.find_one({"mobile": payload.mobile}, {"_id": 1}):
            raise ConflictError("An account already exists. Log in or recover your PIN.")
        from app.shared.customer_identity import mobile_match_pattern

        if await self._db.customers.find_one(
            {"mobile": {"$regex": mobile_match_pattern(payload.mobile)}, "is_deleted": False},
            {"_id": 1},
        ):
            raise ConflictError(
                "An existing customer identity requires staff ownership review before registration."
            )
        hashed = hash_pin(payload.pin)
        user_id = ObjectId()
        user = User(mobile=payload.mobile, role=CUSTOMER, status="active",
                    pin_hash=hashed, pin_epoch=1, pin_updated_at=now,
                    mobile_verified_at=now, is_mobile_verified=True, created_by=None)
        try:
            async with await self._db.client.start_session() as session, session.start_transaction():
                proof = await self._db.auth_pin_challenges.find_one_and_update(
                    proof_filter,
                    {"$set": {"state": "consumed"}, "$unset": {"authorization_hash": ""}},
                    session=session,
                )
                if not proof:
                    raise ValidationError("Mobile verification is invalid, expired or already used.")
                await self._users.require_available_mobile(payload.mobile, session=session)
                await self._db.users.insert_one(
                    user.model_dump(by_alias=True, exclude={"id"})
                    | {"_id": user_id, "registration_method": "mobile_pin"}
                    | ({"registration_source": "qr_customer", "registration_qr_id": qr_registration["qr_id"]} if qr_registration else {}),
                    session=session,
                )
                # Public signup never claims historical Leads by mobile-only matching.
                # Existing identity ownership requires staff review or the secure-link flow.
                audit = AuditLog(
                    event_type=AuditEvent.CUSTOMER_REGISTERED,
                    user_id=str(user_id),
                    metadata={"profile_status": "pending", "registration_method": "mobile_pin"},
                )
                await self._db.audit_logs.insert_one(audit.model_dump(by_alias=True, exclude={"id"}), session=session)
        except DuplicateKeyError:
            raise ConflictError(
                "This mobile is already registered. Log in or use Create PIN."
            ) from None
        except OperationFailure as error:
            if error.code == 112 or error.has_error_label("TransientTransactionError"):
                raise ConflictError(
                    "Registration changed during another request. Check whether your account was created before retrying."
                ) from None
            raise
        # No session is issued here: the customer explicitly logs in with their PIN.

    # ================================================================== customer profile

    async def get_own_customer(self, actor: User) -> Customer | None:
        return await self._customers.find_by_user_id(actor.require_id())

    async def complete_profile(self, payload: CompleteProfileRequest, actor: User) -> Customer:
        """Unified onboarding — the one profile-completion step every customer goes
        through right after authentication, Flow 1 (secure link) and Flow 2 (direct
        portal) alike. If the caller already has a Flow-1 application they've started
        but not yet converted, this both creates their `Customer` with the correct
        `converted_from_lead_id` and links that application to it immediately — Flow 1
        no longer waits until submission to convert (see docs/decisions/DECISIONS.md
        #047's supersession note). A Flow-2 caller with no pending application behaves
        exactly as before."""
        if await self._customers.find_by_user_id(actor.require_id()) is not None:
            raise ConflictError("Your profile already exists.")
        pending = await self._applications.find_pending_conversion_for_user(actor.require_id())
        customer = await self._create_customer_from_profile(
            payload, actor, converted_from_lead_id=pending.lead_id if pending else None
        )
        if pending:
            # find_pending_conversion_for_user only returns lead-originated drafts.
            assert pending.lead_id is not None
            await self._applications.update(pending.require_id(), {"customer_id": customer.require_id()}, updated_by=actor.require_id())
            # `account_created`/`user_id` were already set at claim time (see
            # `claim_secure_link`) — `customer_id` becomes known only now.
            await self._leads.update(pending.lead_id, {"customer_id": customer.require_id()})
        await self._bind_customer_assignment(customer.require_id(), actor)
        return await self._customers.find_by_id(customer.require_id()) or customer

    async def _bind_customer_assignment(self, customer_id: str, actor: User) -> None:
        from app.features.customer.ownership import CustomerOwnership
        from app.features.leads.assignment_engine import AssignmentEngine
        from app.features.leads.auto_assignment import AutoAssignment

        async def bind(db):
            service = CustomerOwnership(db)
            owner = await service.establish(customer_id, None, actor, source="profile_binding")
            if owner:
                await service.mirror(customer_id, owner, actor, preserve_transfers=True)

        try:
            await AssignmentEngine(AutoAssignment(self._db)).transaction(bind)
        except ConflictError as exc:
            # Profile completion remains valid; no partial assignment transaction
            # commits when genuinely conflicting historical references need review.
            await write_audit_log(self._db, event_type="customer_assignment_review_required", user_id=actor.require_id(), metadata={"customer_id": customer_id, "reason": exc.message})

    async def update_own_profile(self, payload: UpdateProfileRequest, actor: User) -> Customer:
        customer = await self.get_own_customer(actor)
        if customer is None:
            raise NotFoundError("Complete your profile first.")
        updates: dict[str, Any] = {}
        for field in ("full_name", "email", "gender"):
            value = getattr(payload, field)
            if value is not None:
                updates[field] = value
        if payload.date_of_birth is not None:
            updates["date_of_birth"] = _date_to_datetime(payload.date_of_birth)
        if payload.pan_number is not None:
            updates["pan_number_encrypted"] = encrypt(payload.pan_number)
            updates["pan_search_digest"] = pan_search_digest(payload.pan_number)
        if payload.aadhaar_number is not None:
            updates["aadhaar_number_encrypted"] = encrypt(payload.aadhaar_number)
        if payload.address is not None:
            updates["address"] = Address(**payload.address.model_dump()).model_dump()
        if not updates:
            return customer
        updated = await self._customers.update(customer.require_id(), updates, updated_by=actor.require_id())
        return updated or customer

    async def _create_customer_from_profile(self, payload: CompleteProfileRequest, actor: User, *, converted_from_lead_id: str | None, _link_mobile_leads: bool = True) -> Customer:
        existing = await self._customers.find_by_user_id(actor.require_id())
        if existing is not None:
            return existing
        customer_code = await generate_id(self._db, IdPrefix.CUSTOMER)
        customer = Customer(
            customer_code=customer_code,
            user_id=actor.require_id(),
            full_name=payload.full_name,
            mobile=actor.mobile,
            email=payload.email,
            date_of_birth=_date_to_datetime(payload.date_of_birth),
            gender=payload.gender,
            pan_number_encrypted=encrypt(payload.pan_number) if payload.pan_number else None,
            pan_search_digest=pan_search_digest(payload.pan_number) if payload.pan_number else None,
            aadhaar_number_encrypted=encrypt(payload.aadhaar_number) if payload.aadhaar_number else None,
            address=Address(**payload.address.model_dump()) if payload.address else None,
            converted_from_lead_id=converted_from_lead_id,
            created_by=actor.require_id(),
        )
        from pymongo.errors import DuplicateKeyError

        try:
            customer_id = await self._customers.insert(customer)
        except DuplicateKeyError:
            existing = await self._customers.find_by_user_id(actor.require_id())
            if existing is not None:
                return existing
            raise ConflictError("A customer already exists with this mobile number.") from None
        event = AuditEvent.LEAD_CONVERTED if converted_from_lead_id else AuditEvent.CUSTOMER_REGISTERED
        await write_audit_log(self._db, event_type=event, user_id=actor.require_id(), metadata={"customer_id": customer_id})
        registration = await self._db.users.find_one(
            {"_id": to_object_id(actor.require_id()), "registration_method": "mobile_pin"},
            {"_id": 1},
        )
        if not registration and _link_mobile_leads:
            await self._link_existing_leads_to_customer(
                actor.mobile, customer_id, actor.require_id()
            )
        return await self._customers.find_by_id(customer_id) or customer

    async def _link_existing_leads_to_customer(self, mobile: str, customer_id: str, user_id: str) -> None:
        """A Lead is not proof of a Customer account (registration only ever blocks on an
        existing `users` row, see `start_direct_registration`) — so a Lead logged by staff
        before this mobile ever registered is never itself linked to anything. Runs once,
        right after a Customer row is actually created (both Flow 1 profile-completion and
        Flow 2 direct self-registration): every unlinked Lead sharing this mobile gets
        associated, not just the one lead a secure link might already point at (see
        `claim_secure_link`), so no lead created before registration is left orphaned.
        Only touches customer_id/user_id/account_created/account_created_at — ownership,
        assignment, source, product, remarks are all preserved untouched. Never creates a
        Lead."""
        for lead in await self._leads.find_by_mobile(mobile):
            if lead.customer_id is not None:
                continue
            update: dict[str, Any] = {"customer_id": customer_id}
            if not lead.account_created:
                update.update({"user_id": user_id, "account_created": True, "account_created_at": utc_now()})
            await self._leads.update(lead.require_id(), update)

    async def create_staff_initiated_account(self, lead_id: str, password: str, actor: User) -> Customer:
        """Leads workflow redesign Phase 2 (decision 125) — My Leads' "Create Customer
        Account" panel. A staff member (Owner/Employee, `actor`) sets the password
        directly for a Customer login, exactly the way `create_employee`
        (`employee/service.py`, decision #017) already sets an Owner-chosen initial
        password for a new Employee, with zero OTP round-trip — that decision already
        established this codebase's "staff-initiated account, no OTP" precedent; this is
        its first application to `role=CUSTOMER`.

        The new User's mobile is always the Lead's own `mobile` (never a
        separately-typed value — enforced by this method taking no `mobile` parameter of
        its own), so `_link_existing_leads_to_customer` below correctly attaches
        `customer_id`/`user_id`/`account_created`/`account_created_at` to this lead (and
        any sibling leads sharing that mobile) via its normal mobile-matching logic — no
        new linking code needed.

        Deliberately does NOT create an `Application` — `Customer` itself is
        product-agnostic (no product_category/product_id field); associating this new
        account with an Application is Phase 3's job (Document Collection), reached via
        the existing Generate Link -> secure-link-claim flow, unchanged by this method."""
        lead = await self._leads.find_by_id(lead_id)
        if lead is None:
            raise NotFoundError("Lead not found.")
        if lead.account_created:
            raise ValidationError("This lead already has a customer account.")
        if await self._users.find_by_mobile(lead.mobile) is not None:
            raise ValidationError("An account with this mobile number already exists.")

        user = User(
            mobile=lead.mobile,
            role=CUSTOMER,
            status=ACCOUNT_STATUS_ACTIVE,
            password_hash=hash_password(password),
            is_mobile_verified=True,
            must_change_password=True,
            created_by=actor.require_id(),
        )
        user_id = await self._users.insert(user)
        new_user = await self._users.find_by_id(user_id)
        if new_user is None:
            raise NotFoundError("Newly created account could not be read back.")

        profile = CompleteProfileRequest(full_name=lead.full_name, email=lead.email)
        return await self._create_customer_from_profile(profile, new_user, converted_from_lead_id=lead_id)

    async def reset_customer_password(self, lead_id: str, new_password: str, confirm_password: str, actor: User) -> None:
        """Staff "Reset Customer Password" — My Leads' Update Lead -> Create Customer
        Account panel, once an account already exists. Reuses the exact same primitives
        `create_staff_initiated_account` above and `AuthService.activate_user_with_password`
        already use (bcrypt hashing via `hash_password`, `PasswordStr` complexity rule at
        the schema layer) — no second authentication mechanism. Sessions are revoked the
        same way a self-service password reset already revokes them
        (`AuthService.revoke_all_sessions_for_user`), so a stolen old session can't
        outlive this reset."""
        if new_password != confirm_password:
            raise ValidationError("New password and confirm password do not match.")

        lead = await self._leads.find_by_id(lead_id)
        if lead is None:
            raise NotFoundError("Lead not found.")
        if not lead.account_created:
            raise NotFoundError("This lead does not have a customer account yet.")

        user = await self._users.find_by_mobile(lead.mobile)
        if user is None or user.role != CUSTOMER:
            raise NotFoundError("Customer account not found.")

        await self._users.update(
            user.require_id(),
            {"password_hash": hash_password(new_password), "must_change_password": False},
        )
        await self._auth.revoke_all_sessions_for_user(user.require_id())
        await write_audit_log(
            self._db, event_type=AuditEvent.CUSTOMER_PASSWORD_RESET_BY_STAFF, user_id=actor.require_id(),
            metadata={"lead_id": lead_id, "customer_user_id": user.require_id()},
        )

    # ================================================================== applications (customer side)

    async def start_application(self, payload: StartApplicationRequest, actor: User) -> Application:
        qr_entry = None
        if payload.qr_entry_token:
            from app.features.public_qr.service import PermanentQR
            qr_entry = await PermanentQR(self._db).validate_registration(payload.qr_entry_token)
        customer = await self.get_own_customer(actor)
        if customer is None:
            registration = await self._db.users.find_one({"_id": to_object_id(actor.require_id()), "registration_method": "mobile_pin", "is_mobile_verified": True, "status": "active", "is_deleted": False})
            if not registration or payload.product_category != "loan":
                raise ValidationError("Complete your profile before starting an application.")
        form_def = await self._get_or_error_form_definition(payload.product_category, payload.product_id)
        if payload.resume_draft or (customer is None and not payload.request_key):
            # Resume only this authenticated customer's draft for this exact product.
            scope = {"user_id": actor.require_id(), "product_category": payload.product_category,
                     "product_id": payload.product_id}
            draft = await self._applications.find_many(scope | {"status": ApplicationStatus.DRAFT}, limit=1, sort=[("created_at", -1)])
            if draft:
                return await self._resume_application(draft[0], actor)
            # A deleted/submitted generation must not reserve the next draft forever.
            # Including its opaque ID keeps simultaneous starts idempotent without
            # altering historical keys, documents, or the existing unique index.
            from uuid import NAMESPACE_URL, uuid5
            previous = await self._db.applications.find_one(scope | {"$or": [{"status": {"$ne": "draft"}}, {"is_deleted": True}]}, {"_id": 1}, sort=[("created_at", -1), ("_id", -1)])
            generation = str(previous["_id"]) if previous else "initial"
            payload = payload.model_copy(update={"request_key": str(uuid5(NAMESPACE_URL,
                f"afs-portal-draft:{actor.require_id()}:{payload.product_category}:{payload.product_id}:{generation}"))})
        # Every direct application must inherit only exact account relationships.
        # A same-mobile historical lead must not steal its Document Collection turn.
        initial_assigned_to = None
        if customer:
            initial_assigned_to = await self._resolve_initial_assigned_to(
                actor.mobile, payload.product_category, payload.product_id,
                linked_user_id=actor.require_id(),
                linked_customer_id=customer.require_id(),
            )
        return await self._create_application(
            user_id=actor.require_id(), customer_id=customer.require_id() if customer else None, lead_id=None,
            product_category=payload.product_category, product_id=payload.product_id, form_definition=form_def, actor=actor,
            initial_assigned_to=initial_assigned_to,
            request_key=payload.request_key,
            qr_entry=qr_entry,
        )

    async def create_application_for_customer(
        self, *, customer_id: str, product_category: str, product_id: str, actor: User,
    ) -> Application:
        """Staff-initiated counterpart of `start_application` — used by Top Up Loan's
        "Move to Document Collection" action (`LoanCaseService.
        move_top_up_to_document_collection`) to start a brand-new application for an
        existing, already-disbursed customer. Reuses the exact same Lead-less
        `_create_application` path a customer applying directly through the portal would
        use for themselves, so the new application surfaces in Document Collection
        through the existing, unmodified Lead-less pipeline — no second Document
        Collection mechanism. `actor` is the staff member who triggered this (recorded
        as `created_by`), never the customer; nothing prevents a customer from having
        more than one Application for the same product (no uniqueness constraint on
        `applications`), so this doesn't disturb the customer's original, already-
        disbursed loan case in any way."""
        customer = await self._customers.find_by_id(customer_id)
        if customer is None:
            raise ValidationError("Customer not found.")
        form_def = await self._get_or_error_form_definition(product_category, product_id)
        return await self._create_application(
            user_id=customer.user_id, customer_id=customer_id, lead_id=None,
            product_category=product_category, product_id=product_id, form_definition=form_def, actor=actor,
        )

    async def validate_manual_insurance_customer(self, product_id: str, mobile: str) -> tuple[ApplicationFormDefinition, User | None]:
        form_def = await self._get_or_error_form_definition("insurance", product_id)
        existing_user = await self._users.find_by_mobile(mobile)
        if existing_user is not None and existing_user.role != CUSTOMER:
            raise ValidationError("This mobile number belongs to a staff account and cannot be used for a customer lead.")
        return form_def, existing_user

    async def create_manual_insurance_application(
        self, *, full_name: str, mobile: str, email: str | None, gender: str | None, age: int | None,
        profession: str | None, annual_income: float | None, remarks: str | None, product_id: str, actor: User,
        extra_form_data: dict[str, Any] | None = None,
    ) -> tuple[Application, str | None, str | None]:
        """Staff-initiated Insurance lead — the walk-in / phoned-in counterpart of a
        customer applying through the portal. Reuses the exact same Lead-less
        `_create_application` path, so the new application feeds the Insurance Policy
        Leads pipeline through `InsuranceCaseService.ensure_case_for_application` exactly
        like a portal submission. NEVER creates a `Lead`.

        Auto-provisions the customer account when the mobile is new (a `role=customer`
        `User` with a random password + `must_change_password`, mobile unverified, no OTP
        — the `create_staff_initiated_account` posture), or reuses an existing customer
        account when one already exists for that mobile. Returns `(application,
        rollback_user_id, rollback_customer_id)` — the two ids are set only for rows THIS
        call created, so the caller can undo exactly its own writes if a later stage-move
        fails.

        Deliberately does NOT run `submit_application`'s required-document gate — a manual
        lead starts with no documents; the Policy Login transition still enforces
        verification later."""
        from app.shared.customer_identity import normalize_mobile, normalized_name

        mobile = normalize_mobile(mobile)
        form_def, existing_user = await self.validate_manual_insurance_customer(product_id, mobile)
        rollback_user_id: str | None = None
        rollback_customer_id: str | None = None
        if existing_user is not None:
            customer = await self._customers.find_by_user_id(existing_user.require_id())
            if customer is None:
                customer = await self._create_customer_from_profile(
                    CompleteProfileRequest(full_name=full_name, email=email, gender=gender),
                    existing_user, converted_from_lead_id=None,
                )
                rollback_customer_id = customer.require_id()
            if normalized_name(customer.full_name) != normalized_name(full_name):
                raise ConflictError("This mobile belongs to a different customer name. Review the identity before creating an application.")
            customer_user = existing_user
        else:
            new_user = User(
                mobile=mobile, role=CUSTOMER, status=ACCOUNT_STATUS_ACTIVE,
                password_hash=hash_password(secrets.token_urlsafe(18)),
                is_mobile_verified=False, must_change_password=True, created_by=actor.require_id(),
            )
            from pymongo.errors import DuplicateKeyError

            try:
                user_id = await self._users.insert(new_user)
            except DuplicateKeyError:
                raise ConflictError("This mobile was registered by another request. Reload the existing customer before creating an application.") from None
            fetched_user = await self._users.find_by_id(user_id)
            if fetched_user is None:
                raise NotFoundError("Newly created account could not be read back.")
            customer_user = fetched_user
            rollback_user_id = customer_user.require_id()
            customer = await self._create_customer_from_profile(
                CompleteProfileRequest(full_name=full_name, email=email, gender=gender),
                customer_user, converted_from_lead_id=None,
            )
            rollback_customer_id = customer.require_id()

        application = await self._create_application(
            user_id=customer_user.require_id(), customer_id=customer.require_id(), lead_id=None,
            product_category="insurance", product_id=product_id, form_definition=form_def, actor=actor,
        )
        form_data: dict[str, Any] = dict(extra_form_data or {})
        if age is not None:
            form_data["age"] = age
        if profession:
            form_data["profession"] = profession
        if annual_income is not None:
            form_data["annual_income"] = annual_income
        if remarks:
            form_data["remarks"] = remarks
        updated = await self._applications.update(
            application.require_id(),
            {"status": ApplicationStatus.SUBMITTED, "submitted_at": utc_now(), "form_data": form_data},
            updated_by=actor.require_id(),
        )
        await write_audit_log(
            self._db, event_type=AuditEvent.APPLICATION_SUBMITTED, user_id=actor.require_id(),
            metadata={"application_id": application.require_id(), "manual_insurance_lead": True},
        )
        return updated or application, rollback_user_id, rollback_customer_id

    async def _resolve_initial_assigned_to(self, mobile: str, product_category: str, product_id: str, *, linked_user_id: str | None = None, linked_customer_id: str | None = None) -> str | None:
        """Retain an exact linked owner; phone/product alone never confer ownership."""
        if not linked_user_id or not linked_customer_id:
            return None
        for lead in await self._leads.find_many(
            {"user_id": linked_user_id, "customer_id": linked_customer_id,
             "product_category": product_category, "product_id": product_id},
            limit=1000, sort=[("created_at", -1)],
        ):
            if lead.product_category == product_category and lead.product_id == product_id and lead.assigned_to:
                return lead.assigned_to
        return None

    async def _resume_application(self, application: Application, actor: User, *, defer_assignment: bool = False) -> Application:
        # Keep the existing keyed-retry recovery behavior when resuming a draft.
        if not defer_assignment and application.auto_assignment_eligible and application.assignment_pending and not application.assigned_to:
            from app.features.leads.auto_assignment import AutoAssignment

            await AutoAssignment(self._db).assign("applications", application.require_id(), actor, source="retry")
        return await self._applications.find_by_id(application.require_id()) or application

    async def _create_application(
        self, *, user_id: str, customer_id: str | None, lead_id: str | None, product_category: str, product_id: str,
        form_definition: ApplicationFormDefinition, actor: User, initial_assigned_to: str | None = None,
        request_key: str | None = None,
        partner_attribution: dict[str, Any] | None = None,
        qr_entry: dict[str, Any] | None = None,
        _defer_auto_assignment: bool = False,
    ) -> Application:
        from pymongo.errors import DuplicateKeyError

        from app.features.referral_partner_management.session_db import PartnerSessionDB

        # Resume an existing attributed referral without changing the ordinary
        # Customer creation path or writing Partner concurrency fences. New
        # attributed referrals are composed by PartnerPortalService in its session.
        if actor.role == CUSTOMER and product_category == "loan" and lead_id is None and partner_attribution is None and not request_key:
            async for row in self._db.applications.find({"user_id": user_id, "product_id": product_id, "is_deleted": False, "partner_attribution.partner_id": {"$exists": True}}).sort("created_at", -1):
                closed = await self._db.application_workflows.find_one({"application_id": str(row["_id"]), "is_deleted": False, "current_status": {"$in": ["disbursed", "rejected"]}})
                if not closed:
                    return Application.model_validate(row)
        if partner_attribution is not None and not isinstance(self._db, PartnerSessionDB):
            raise ValidationError("Partner-attributed creation requires the authorized Partner transaction.")
        if lead_id and initial_assigned_to is None:
            linked = await self._leads.find_by_id(lead_id)
            initial_assigned_to = linked.assigned_to if linked else None
        from app.features.leads.auto_assignment import AutoAssignment

        # Secure-link claims are get-or-create; independent applications remain
        # repeatable, but an explicit request key makes transport retries safe.
        identity = f"secure:{lead_id}:{user_id}" if lead_id and actor.role == CUSTOMER else (
            f"portal:{user_id}:{product_category}:{product_id}:{request_key}" if request_key else None)
        creation_key = hashlib.sha256(identity.encode()).hexdigest() if identity else None
        if creation_key:
            existing = await self._applications.find_many({"creation_key": creation_key}, limit=1)
            if existing:
                return await self._resume_application(existing[0], actor, defer_assignment=_defer_auto_assignment)
        if customer_id:
            from app.features.customer.ownership import CustomerOwnership

            _, primary = await CustomerOwnership(self._db).inspect(customer_id)
            if primary:
                initial_assigned_to = primary
        code = await generate_id(self._db, IdPrefix.APPLICATION)
        application = Application(
            partner_attribution=partner_attribution,
            auto_assignment_eligible=not bool(initial_assigned_to) and partner_attribution is None,
            assignment_pending=partner_attribution is None and not bool(initial_assigned_to) and await AutoAssignment(self._db).pending_on_intake(),
            application_code=code, user_id=user_id, customer_id=customer_id, lead_id=lead_id,
            product_category=product_category, product_id=product_id, form_definition_id=form_definition.require_id(),
            assigned_to=initial_assigned_to, created_by=actor.require_id(),
            creation_key=creation_key,
            submission_source=(f"partner_{partner_attribution['origin']}" if partner_attribution else ("staff_assisted" if actor.role in (OWNER, EMPLOYEE) else ("secure_link" if lead_id else ("qr_customer" if qr_entry else "customer_portal")))),
            last_customer_activity_at=utc_now() if actor.role == CUSTOMER else None,
        )
        try:
            application_id = await self._applications.insert(application)
        except DuplicateKeyError:
            if creation_key:
                existing = await self._applications.find_many({"creation_key": creation_key}, limit=1)
                if existing:
                    return existing[0]
                raise ConflictError("This application request is no longer available. Start a new application.") from None
            raise
        await write_audit_log(
            self._db, event_type=AuditEvent.APPLICATION_STARTED, user_id=actor.require_id(), metadata={"application_id": application_id}
        )
        if not _defer_auto_assignment and partner_attribution is None:
            from app.features.leads.auto_assignment import AutoAssignment

            await self._db.applications.update_one({"_id": to_object_id(application_id), "assigned_to": None},
                {"$set": {"auto_assignment_eligible": True}})
            await AutoAssignment(self._db).assign("applications", application_id, actor)
        return await self._applications.find_by_id(application_id) or application

    async def _get_or_error_form_definition(self, product_category: str, product_id: str) -> ApplicationFormDefinition:
        form_def = await self._form_defs.find_by_product(product_category, product_id)
        if form_def is None:
            raise ValidationError("No application form is configured for this product yet.")
        return form_def

    async def get_form_definition(self, product_category: str, product_id: str) -> ApplicationFormDefinition:
        """Read-only entry point the router uses to preview a product's form before
        starting an application/lead — shared by every portal (Customer Application,
        Employee Create Lead, Referral Partner Add Lead), see Product Schema Engine."""
        return await self._get_or_error_form_definition(product_category, product_id)

    async def list_active_products(self, category: str, *, insurance_category_id: str | None = None) -> list[Any]:
        """Loan/Insurance products for the Customer Portal's "Apply for Loan/Insurance"
        product picker — owned by Customer (CurrentUserDep + CustomerDep, never
        `require_permission`), not proxied through `system_settings`'s own
        CRUD-permission-gated `/loan-products`/`/insurance-products` endpoints, which are
        Employee/Owner-only and unconditionally deny any Customer role. Same reasoning as
        `LeadService.get_lookup_data`'s narrower boundary for Create Lead, for a different
        audience. Active-only, matching the Product Visibility Rule.

        Insurance Policy Leads redesign — for `category == "insurance"` the portal first
        picks an `InsuranceCategory`, then the product; `insurance_category_id` scopes the
        product list to that category. Ignored for `category == "loan"` (Loan stays flat)."""
        if category not in ("loan", "insurance"):
            raise ValidationError("category must be 'loan' or 'insurance'.")
        if category == "loan":
            return await self._loan_products.find_many({"status": MasterDataStatus.ACTIVE}, limit=500, sort=[("name", 1)])
        query: dict[str, Any] = {"status": MasterDataStatus.ACTIVE}
        if insurance_category_id is not None:
            query["category_id"] = insurance_category_id
        return await self._insurance_products.find_many(query, limit=500, sort=[("name", 1)])

    async def list_active_insurance_categories(self) -> list[Any]:
        """Insurance Policy Leads redesign — the Customer Portal's first step under "Apply
        for Insurance". Active-only, same customer-scoped access posture as
        `list_active_products`."""
        return await self._insurance_categories.find_many({"status": MasterDataStatus.ACTIVE}, limit=500, sort=[("name", 1)])

    # ================================================================== product schema authoring (Owner)

    async def _validate_product_reference(self, product_category: str, product_id: str) -> None:
        repo = self._loan_products if product_category == "loan" else self._insurance_products
        if await repo.find_by_id(product_id) is None:
            raise ValidationError(f"Unknown product_id for category '{product_category}'.")

    async def resolve_product_name(self, product_category: str, product_id: str) -> str:
        repo = self._loan_products if product_category == "loan" else self._insurance_products
        product = await repo.find_by_id(product_id)
        return product.name if product else ""

    def _document_type_name_map_sync(self, type_ids: set[str], types: list[Any]) -> dict[str, str]:
        return {t.require_id(): t.name for t in types if t.require_id() in type_ids}

    async def resolve_document_type_name_map(self, type_ids: set[str]) -> dict[str, str]:
        if not type_ids:
            return {}
        types = await self._document_types.find_many({}, limit=500)
        return self._document_type_name_map_sync(type_ids, types)

    async def resolve_document_type_password_support(self, type_ids: set[str]) -> dict[str, bool]:
        """`document_type_id -> supports_password`, for `RequiredDocumentResponse` — the
        one place the upload UI learns which required document (e.g. Bank Statement)
        should show the optional password field, for any product schema referencing it."""
        if not type_ids:
            return {}
        types = await self._document_types.find_many({}, limit=500)
        return {t.require_id(): t.supports_password for t in types if t.require_id() in type_ids}

    async def list_form_definitions(self) -> list[ApplicationFormDefinition]:
        return await self._form_defs.find_many({}, limit=500, sort=[("product_category", 1)])

    async def resolve_insurance_category_name(self, category_id: str | None) -> str | None:
        if not category_id:
            return None
        category = await self._insurance_categories.find_by_id(category_id)
        return category.name if category else None

    async def _resolve_schema_insurance_category(self, product_id: str) -> str:
        """The category an insurance product's schema belongs to — required (a product
        must belong to a category), and the category must be active. Insurance Policy
        Leads redesign: keeps Product Schemas category-aware / a single source of truth."""
        product = await self._insurance_products.find_by_id(product_id)
        if product is None or product.category_id is None:
            raise ValidationError(
                "This insurance product isn't linked to a category yet — assign it one in "
                "Settings → Insurance Products first."
            )
        category = await self._insurance_categories.find_by_id(product.category_id)
        if category is None or category.status != MasterDataStatus.ACTIVE:
            raise ConflictError("This insurance product's category is inactive.")
        return product.category_id

    async def list_creatable_products(self, product_category: str) -> list[CreatableProductItem]:
        """Active products of a category that have no Product Schema yet — the "New
        Schema" picker (spec §7: add a product + configure its documents with no code
        change)."""
        if product_category not in ("loan", "insurance"):
            raise ValidationError("product_category must be 'loan' or 'insurance'.")
        repo = self._loan_products if product_category == "loan" else self._insurance_products
        products = await repo.find_many({"status": MasterDataStatus.ACTIVE}, limit=500, sort=[("name", 1)])
        category_names: dict[str, str] = {}
        if product_category == "insurance":
            categories = await self._insurance_categories.find_many({}, limit=500)
            category_names = {c.require_id(): c.name for c in categories}
        items: list[CreatableProductItem] = []
        for product in products:
            if await self._form_defs.find_any_by_product(product_category, product.require_id()) is not None:
                continue
            category_id: str | None = getattr(product, "category_id", None)
            items.append(
                CreatableProductItem(
                    id=product.require_id(), name=product.name, product_category=product_category,
                    category_id=category_id, category_name=category_names.get(category_id or ""),
                )
            )
        return items

    async def get_form_definition_for_application(self, application: Application) -> ApplicationFormDefinition:
        """Resolve a trusted pinned schema; never swap historical drafts to a newer product version."""
        form = await self.get_form_definition_by_id(application.form_definition_id)
        if form.product_id != application.product_id or form.product_category != application.product_category:
            raise ConflictError("Application schema relationship requires Owner review.")
        return form

    async def get_form_definition_by_id(self, form_definition_id: str) -> ApplicationFormDefinition:
        form_def = await self._form_defs.find_by_id(form_definition_id)
        if form_def is None:
            raise NotFoundError("Product schema not found.")
        return form_def

    def _fields_from_payload(self, fields: list[Any]) -> list[FormFieldDefinition]:
        """Used only by `create_form_definition`, where there's no existing schema to
        diff against — every field is necessarily brand new, `source="custom"`.
        `update_form_definition` uses `_merge_fields` instead."""
        return [
            FormFieldDefinition(
                key=f.key,
                label=f.label,
                field_type=f.field_type,
                required=f.required,
                options=f.options,
                section=f.section,
                visible_when=FieldCondition(**f.visible_when.model_dump()) if f.visible_when else None,
                validation=FieldValidation(**f.validation.model_dump()) if f.validation else None,
                options_source=f.options_source,
                options_endpoint=f.options_endpoint,
                placeholder=f.placeholder,
                hidden=f.hidden,
            )
            for f in fields
        ]

    def _required_documents_from_payload(self, required_documents: list[Any]) -> list[RequiredDocumentDefinition]:
        """See `_fields_from_payload` docstring — create-only, no master/custom diff."""
        return [
            RequiredDocumentDefinition(
                document_type_id=d.document_type_id, section=d.section, note=d.note, name_override=d.name_override,
                required=d.required, allowed_types=d.allowed_types, max_size_mb=d.max_size_mb,
                multiple_upload=d.multiple_upload, preview_enabled=d.preview_enabled, hidden=d.hidden,
                front_back_upload=d.front_back_upload, password_protected=d.password_protected,
            )
            for d in required_documents
        ]

    def _merge_fields(self, incoming: list[Any], existing: list[FormFieldDefinition]) -> list[FormFieldDefinition]:
        """The Owner permission model (governance round): a field whose *current*
        `source == "master"` may have every attribute changed except `key`/`field_type`
        (enforced below) and may never be omitted from the payload (enforced after the
        loop) — hiding it via `hidden=True` is the only way to remove it from the live
        form. A field not currently tracked as master-sourced (brand new key, or an
        existing Owner-added custom field) is fully free, `source="custom"`."""
        existing_by_key = {f.key: f for f in existing}
        seen_keys: set[str] = set()
        merged: list[FormFieldDefinition] = []
        for f in incoming:
            seen_keys.add(f.key)
            current = existing_by_key.get(f.key)
            is_master = current is not None and current.source == "master"
            if is_master and current is not None and f.field_type != current.field_type:
                raise ValidationError(f'"{current.label}" is a master field — its type cannot be changed.')
            merged.append(
                FormFieldDefinition(
                    key=f.key,
                    label=f.label,
                    field_type=current.field_type if is_master and current is not None else f.field_type,
                    required=f.required,
                    options=f.options,
                    section=f.section,
                    visible_when=FieldCondition(**f.visible_when.model_dump()) if f.visible_when else None,
                    validation=FieldValidation(**f.validation.model_dump()) if f.validation else None,
                    options_source=f.options_source,
                    options_endpoint=f.options_endpoint,
                    source="master" if is_master else "custom",
                    master_key=current.master_key if is_master and current is not None else None,
                    placeholder=f.placeholder,
                    hidden=f.hidden,
                )
            )
        missing_master = [f for f in existing if f.source == "master" and f.key not in seen_keys]
        if missing_master:
            names = ", ".join(f'"{f.label}"' for f in missing_master)
            raise ValidationError(f"{names} — master field(s) cannot be removed. Hide them instead.")
        return merged

    def _merge_documents(self, incoming: list[Any], existing: list[RequiredDocumentDefinition]) -> list[RequiredDocumentDefinition]:
        """Same master/custom split as `_merge_fields`, matched by `document_type_id`
        instead of `key`."""
        existing_master_ids = {d.document_type_id for d in existing if d.source == "master"}
        seen_ids: set[str] = set()
        merged: list[RequiredDocumentDefinition] = []
        for d in incoming:
            seen_ids.add(d.document_type_id)
            is_master = d.document_type_id in existing_master_ids
            merged.append(
                RequiredDocumentDefinition(
                    document_type_id=d.document_type_id,
                    section=d.section,
                    note=d.note,
                    name_override=d.name_override,
                    required=d.required,
                    allowed_types=d.allowed_types,
                    max_size_mb=d.max_size_mb,
                    multiple_upload=d.multiple_upload,
                    preview_enabled=d.preview_enabled,
                    source="master" if is_master else "custom",
                    hidden=d.hidden,
                    front_back_upload=d.front_back_upload,
                    password_protected=d.password_protected,
                )
            )
        missing_master = existing_master_ids - seen_ids
        if missing_master:
            raise ValidationError("Master-required document(s) cannot be removed. Hide them instead.")
        return merged

    def _validate_required_documents(self, docs: list[RequiredDocumentDefinition]) -> None:
        """front_back_upload and multiple_upload are mutually exclusive — no realistic
        use case needs both, and allowing both would multiply the versioning/
        completion-counting complexity for no benefit."""
        conflicts = [d.document_type_id for d in docs if d.front_back_upload and d.multiple_upload]
        if conflicts:
            raise ValidationError("Front & Back Upload and Multiple Upload cannot both be enabled for the same document.")

    def _repeatable_groups_from_payload(self, groups: list[Any]) -> list[RepeatableGroupDefinition]:
        return [
            RepeatableGroupDefinition(
                key=g.key, label=g.label, add_button_label=g.add_button_label, min_count=g.min_count, max_count=g.max_count,
                fields=self._fields_from_payload(g.fields),
            )
            for g in groups
        ]

    def _validate_schema_status(self, status: str) -> None:
        if status not in SchemaStatus.ALL:
            raise ValidationError(f"Unknown status '{status}' — must be one of {', '.join(SchemaStatus.ALL)}.")

    async def create_form_definition(self, payload: FormDefinitionCreateRequest, actor: User) -> ApplicationFormDefinition:
        await self._validate_product_reference(payload.product_category, payload.product_id)
        self._validate_schema_status(payload.status)
        if await self._form_defs.find_any_by_product(payload.product_category, payload.product_id) is not None:
            raise ConflictError("A product schema already exists for this product — edit it instead of creating another.")
        insurance_category_id = (
            await self._resolve_schema_insurance_category(payload.product_id)
            if payload.product_category == "insurance"
            else None
        )
        required_documents = self._required_documents_from_payload(payload.required_documents)
        self._validate_required_documents(required_documents)
        form_def = ApplicationFormDefinition(
            product_category=payload.product_category,
            product_id=payload.product_id,
            insurance_category_id=insurance_category_id,
            fields=self._fields_from_payload(payload.fields),
            required_documents=required_documents,
            repeatable_groups=self._repeatable_groups_from_payload(payload.repeatable_groups),
            status=payload.status,
            created_by=actor.require_id(),
        )
        form_def_id = await self._form_defs.insert(form_def)
        return await self._form_defs.find_by_id(form_def_id) or form_def

    def _diff_fields(self, old: list[FormFieldDefinition], new: list[FormFieldDefinition]) -> list[SchemaFieldDiffEntry]:
        old_by_key = {f.key: f for f in old}
        new_by_key = {f.key: f for f in new}
        diffs: list[SchemaFieldDiffEntry] = []
        for key, nf in new_by_key.items():
            of = old_by_key.get(key)
            if of is None:
                diffs.append(SchemaFieldDiffEntry(key=key, attribute="added", new_value=nf.label))
            elif of.model_dump() != nf.model_dump():
                diffs.append(SchemaFieldDiffEntry(key=key, attribute="field", old_value=of.model_dump(), new_value=nf.model_dump()))
        for key, of in old_by_key.items():
            if key not in new_by_key:
                diffs.append(SchemaFieldDiffEntry(key=key, attribute="removed", old_value=of.label))
        return diffs

    def _diff_documents(self, old: list[RequiredDocumentDefinition], new: list[RequiredDocumentDefinition]) -> list[SchemaFieldDiffEntry]:
        old_by_id = {d.document_type_id: d for d in old}
        new_by_id = {d.document_type_id: d for d in new}
        diffs: list[SchemaFieldDiffEntry] = []
        for doc_id, nd in new_by_id.items():
            od = old_by_id.get(doc_id)
            if od is None:
                diffs.append(SchemaFieldDiffEntry(key=doc_id, attribute="added", new_value=nd.name_override or doc_id))
            elif od.model_dump() != nd.model_dump():
                diffs.append(SchemaFieldDiffEntry(key=doc_id, attribute="document", old_value=od.model_dump(), new_value=nd.model_dump()))
        for doc_id, od in old_by_id.items():
            if doc_id not in new_by_id:
                diffs.append(SchemaFieldDiffEntry(key=doc_id, attribute="removed", old_value=od.name_override or doc_id))
        return diffs

    async def update_form_definition(self, form_definition_id: str, payload: FormDefinitionUpdateRequest, actor: User) -> ApplicationFormDefinition:
        form_def = await self.get_form_definition_by_id(form_definition_id)
        wants_content_change = payload.fields is not None or payload.required_documents is not None or payload.repeatable_groups is not None
        if form_def.is_locked and wants_content_change:
            raise ConflictError("This schema is frozen — create a new version to make changes.")

        updates: dict[str, Any] = {}
        field_diff: list[SchemaFieldDiffEntry] = []
        document_diff: list[SchemaFieldDiffEntry] = []
        if payload.fields is not None:
            merged_fields = self._merge_fields(payload.fields, form_def.fields)
            field_diff = self._diff_fields(form_def.fields, merged_fields)
            updates["fields"] = [f.model_dump() for f in merged_fields]
        if payload.required_documents is not None:
            merged_documents = self._merge_documents(payload.required_documents, form_def.required_documents)
            self._validate_required_documents(merged_documents)
            document_diff = self._diff_documents(form_def.required_documents, merged_documents)
            updates["required_documents"] = [d.model_dump() for d in merged_documents]
        if payload.repeatable_groups is not None:
            updates["repeatable_groups"] = [g.model_dump() for g in self._repeatable_groups_from_payload(payload.repeatable_groups)]
        if payload.status is not None:
            self._validate_schema_status(payload.status)
            updates["status"] = payload.status
        if not updates:
            return form_def
        updated = await self._form_defs.update(form_definition_id, updates, updated_by=actor.require_id())
        if field_diff or document_diff:
            await write_audit_log(
                self._db,
                event_type=AuditEvent.SCHEMA_FIELD_UPDATED,
                user_id=actor.require_id(),
                metadata={
                    "product_category": form_def.product_category,
                    "product_id": form_def.product_id,
                    "form_definition_id": form_definition_id,
                    "field_changes": [d.model_dump() for d in field_diff],
                    "document_changes": [d.model_dump() for d in document_diff],
                },
            )
        return updated or form_def

    async def freeze_form_definition(self, form_definition_id: str, confirmed_checklist: list[str], actor: User) -> ApplicationFormDefinition:
        """Ask #6 — locks the schema against further field/document edits. The only way
        to change a frozen schema afterwards is `create_new_version`."""
        form_def = await self.get_form_definition_by_id(form_definition_id)
        if form_def.is_locked:
            raise ConflictError("This schema version is already frozen.")
        updated = await self._form_defs.update(
            form_definition_id, {"is_locked": True, "frozen_at": utc_now(), "frozen_by": actor.require_id()}, updated_by=actor.require_id()
        )
        await write_audit_log(
            self._db,
            event_type=AuditEvent.SCHEMA_FROZEN,
            user_id=actor.require_id(),
            metadata={
                "product_category": form_def.product_category,
                "product_id": form_def.product_id,
                "form_definition_id": form_definition_id,
                "schema_version": form_def.schema_version,
                "confirmed_checklist": confirmed_checklist,
            },
        )
        return updated or form_def

    async def create_new_version(self, form_definition_id: str, actor: User) -> ApplicationFormDefinition:
        """Ask #6 — only valid on a frozen schema. Clones fields/documents/groups
        (`source`/`master_key`/`hidden` preserved) into a brand new DRAFT, bypassing
        `create_form_definition`'s one-schema-per-product uniqueness guard (the one
        deliberate exception to it). Uses `schema_version`, not `BaseDocument.version`
        (see that field's docstring) — freeze/ordinary edits never inflate it."""
        form_def = await self.get_form_definition_by_id(form_definition_id)
        if not form_def.is_locked:
            raise ConflictError("Only a frozen schema can be used to start a new version.")
        new_def = ApplicationFormDefinition(
            product_category=form_def.product_category,
            product_id=form_def.product_id,
            insurance_category_id=form_def.insurance_category_id,
            fields=[f.model_copy() for f in form_def.fields],
            required_documents=[d.model_copy() for d in form_def.required_documents],
            repeatable_groups=[g.model_copy(deep=True) for g in form_def.repeatable_groups],
            status=SchemaStatus.DRAFT,
            is_locked=False,
            schema_version=form_def.schema_version + 1,
            source_schema_version=form_def.schema_version,
            created_by=actor.require_id(),
        )
        new_id = await self._form_defs.insert(new_def)
        await write_audit_log(
            self._db,
            event_type=AuditEvent.SCHEMA_DRAFT_CREATED,
            user_id=actor.require_id(),
            metadata={
                "product_category": form_def.product_category,
                "product_id": form_def.product_id,
                "form_definition_id": new_id,
                "source_schema_version": form_def.schema_version,
            },
        )
        return await self._form_defs.find_by_id(new_id) or new_def

    async def publish_form_definition(self, form_definition_id: str, actor: User) -> ApplicationFormDefinition:
        """Ask #6 — only valid on a DRAFT. Archives the product's current ACTIVE
        definition (if any — its own `is_locked` value is untouched, so a previously
        frozen version stays frozen as a permanent historical record for Compare) and
        activates this draft. Not auto-locked — Freeze stays an explicit, separate
        action the Owner takes after review."""
        draft = await self.get_form_definition_by_id(form_definition_id)
        if draft.status != SchemaStatus.DRAFT:
            raise ConflictError("Only a draft schema can be published.")
        current_active = await self._form_defs.find_by_product(draft.product_category, draft.product_id)
        archived_schema_version: int | None = None
        if current_active is not None and current_active.require_id() != form_definition_id:
            await self._form_defs.update(current_active.require_id(), {"status": SchemaStatus.ARCHIVED}, updated_by=actor.require_id())
            archived_schema_version = current_active.schema_version
        updated = await self._form_defs.update(form_definition_id, {"status": SchemaStatus.ACTIVE}, updated_by=actor.require_id())
        await write_audit_log(
            self._db,
            event_type=AuditEvent.SCHEMA_PUBLISHED,
            user_id=actor.require_id(),
            metadata={
                "product_category": draft.product_category,
                "product_id": draft.product_id,
                "form_definition_id": form_definition_id,
                "schema_version": draft.schema_version,
                "archived_schema_version": archived_schema_version,
            },
        )
        return updated or draft

    async def compare_form_definitions(
        self, product_category: str, product_id: str, schema_version_a: int, schema_version_b: int
    ) -> SchemaCompareResponse:
        """Ask #8 — pure computation over already-stored versions (no new storage): the
        product's schema history is exactly its `application_form_definitions` rows
        (an old ACTIVE becomes ARCHIVED on publish, never deleted), so any two
        `schema_version`s are already sitting in the collection to diff."""
        versions = await self._form_defs.find_all_versions_by_product(product_category, product_id)
        by_schema_version = {v.schema_version: v for v in versions}
        def_a, def_b = by_schema_version.get(schema_version_a), by_schema_version.get(schema_version_b)
        if def_a is None or def_b is None:
            raise NotFoundError("One or both schema versions were not found for this product.")

        fields_a, fields_b = {f.key: f for f in def_a.fields}, {f.key: f for f in def_b.fields}
        modified_fields: list[SchemaFieldDiffEntry] = []
        unchanged_field_count = 0
        for key, fb in fields_b.items():
            fa = fields_a.get(key)
            if fa is None:
                continue
            if fa.model_dump() != fb.model_dump():
                modified_fields.append(SchemaFieldDiffEntry(key=key, attribute="field", old_value=fa.model_dump(), new_value=fb.model_dump()))
            else:
                unchanged_field_count += 1

        docs_a = {d.document_type_id: d for d in def_a.required_documents}
        docs_b = {d.document_type_id: d for d in def_b.required_documents}
        modified_documents: list[SchemaFieldDiffEntry] = []
        unchanged_document_count = 0
        for doc_id, db_ in docs_b.items():
            da = docs_a.get(doc_id)
            if da is None:
                continue
            if da.model_dump() != db_.model_dump():
                modified_documents.append(SchemaFieldDiffEntry(key=doc_id, attribute="document", old_value=da.model_dump(), new_value=db_.model_dump()))
            else:
                unchanged_document_count += 1

        name_map = await self.resolve_document_type_name_map(set(docs_a) | set(docs_b))
        return SchemaCompareResponse(
            product_name=await self.resolve_product_name(product_category, product_id),
            schema_version_a=schema_version_a,
            schema_version_b=schema_version_b,
            added_fields=[field_to_response(f) for k, f in fields_b.items() if k not in fields_a],
            removed_fields=[field_to_response(f) for k, f in fields_a.items() if k not in fields_b],
            modified_fields=modified_fields,
            added_documents=[required_document_to_response(d, name_map) for k, d in docs_b.items() if k not in docs_a],
            removed_documents=[required_document_to_response(d, name_map) for k, d in docs_a.items() if k not in docs_b],
            modified_documents=modified_documents,
            unchanged_field_count=unchanged_field_count,
            unchanged_document_count=unchanged_document_count,
        )

    async def list_schema_audit_entries(self, product_category: str, product_id: str) -> list[SchemaAuditEntryResponse]:
        """Ask #9 — reuses the existing generic `audit_logs` collection rather than
        building the still-empty `app/features/audit/` feature. Filtered by
        `metadata.product_category`/`metadata.product_id` so history survives a
        `create_new_version` clone (a new `form_definition_id` each time)."""
        cursor = (
            self._db["audit_logs"]
            .find(
                {
                    "event_type": {"$in": [AuditEvent.SCHEMA_FIELD_UPDATED, AuditEvent.SCHEMA_DRAFT_CREATED, AuditEvent.SCHEMA_PUBLISHED, AuditEvent.SCHEMA_FROZEN]},
                    "metadata.product_category": product_category,
                    "metadata.product_id": product_id,
                }
            )
            .sort("created_at", -1)
            .limit(200)
        )
        docs = [doc async for doc in cursor]
        actor_ids = {doc.get("user_id") for doc in docs if doc.get("user_id")}
        name_map = await self._resolve_actor_names(actor_ids)
        entries: list[SchemaAuditEntryResponse] = []
        for doc in docs:
            metadata = doc.get("metadata") or {}
            changes = [SchemaFieldDiffEntry(**c) for c in metadata.get("field_changes", [])] + [
                SchemaFieldDiffEntry(**c) for c in metadata.get("document_changes", [])
            ]
            entries.append(
                SchemaAuditEntryResponse(
                    id=str(doc["_id"]),
                    event_type=doc["event_type"],
                    changed_by=doc.get("user_id"),
                    changed_by_name=name_map.get(doc.get("user_id") or "", None),
                    changed_at=doc["created_at"],
                    changes=changes,
                    metadata=metadata,
                )
            )
        return entries

    def compute_progress(self, form_def: ApplicationFormDefinition, form_data: dict[str, Any]) -> int:
        """% of currently-visible required Basic Information fields that have a value —
        a Customer Portal display indicator only (see ApplicationDetailResponse
        docstring), never a gate on Save/Submit. Repeatable-group blocks aren't factored
        in (no seeded product uses one yet — see Phase 3.1 report)."""
        required_visible = [f for f in form_def.fields if f.required and is_field_visible(f, form_data)]
        if not required_visible:
            return 100
        filled = sum(1 for f in required_visible if not _is_blank(form_data.get(f.key)))
        return round(filled / len(required_visible) * 100)

    async def compute_progress_for_application(self, application: Application) -> int:
        """Same `compute_progress` used by the Detail response, applied to any Application
        in a list — used by `list_own_applications` so My Applications cards can show a
        real Progress % (previously only available on the single-Application Detail
        fetch). `0`, not `compute_progress`'s own "no required fields -> 100" default, for
        an application with no schema at all — a card can't claim 100% complete against
        nothing to fill in."""
        if not application.form_definition_id:
            return 0
        form_def = await self._form_defs.find_by_id(application.form_definition_id)
        if form_def is None:
            return 0
        return self.compute_progress(form_def, application.form_data)

    async def get_own_application(self, application_id: str, actor: User) -> Application:
        application = await self._applications.find_by_id(application_id)
        if application is None:
            raise NotFoundError("Application not found.")
        if application.user_id != actor.require_id():
            raise ForbiddenError("This isn't your application.")
        return application

    async def list_own_applications(self, actor: User, *, status: str | None) -> list[Application]:
        return await self._applications.find_for_user(actor.require_id(), status=status)

    async def update_application(self, application_id: str, payload: UpdateApplicationRequest, actor: User, *, _authorized_application: Application | None = None) -> Application:
        if _authorized_application is None and actor.role in {OWNER, EMPLOYEE}:
            from app.features.customer.application_edit import update_details

            return await update_details(self, application_id, payload, actor)
        if _authorized_application is None and actor.role != CUSTOMER:
            raise ForbiddenError("Customer or authorized staff access is required.")
        application = _authorized_application or await self.get_own_application(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        if application.status != ApplicationStatus.DRAFT:
            raise ConflictError("Only draft applications can be edited.")
        updates: dict[str, Any] = {}
        if payload.form_data is not None:
            form_data = dict(payload.form_data)
            form_def = await self.get_form_definition_for_application(application)
            if form_def is not None:
                for field in form_def.fields:
                    if field.key in form_data:
                        form_data[field.key] = normalize_field_value(field, form_data[field.key])
                # Drafts allow missing required answers, but never persist invalid DOBs.
                from app.features.customer.dob import is_dob_field
                from app.features.customer.field_validation import validate_field_value

                dob_errors: dict[str, str] = {}

                def check_dobs(fields, answers, prefix=""):
                    for field in fields:
                        value = answers.get(field.key)
                        if is_dob_field(field) and is_field_visible(field, answers) and value not in (None, ""):
                            error = validate_field_value(field, value)
                            if error:
                                dob_errors[prefix + field.key] = error

                check_dobs(form_def.fields, form_data)
                for group in form_def.repeatable_groups:
                    blocks = form_data.get(group.key)
                    if isinstance(blocks, list):
                        for index, block in enumerate(blocks):
                            if isinstance(block, dict):
                                check_dobs(group.fields, block, f"{group.key}.{index}.")
                if dob_errors:
                    raise ValidationError("Check Date of Birth.", details={"field_errors": dob_errors})
            updates["form_data"] = form_data
        if payload.pending_profile is not None:
            from app.features.customer.application_onboarding import integrated, save_pending
            updates["pending_profile"] = save_pending(application.pending_profile, payload.pending_profile) if integrated(application) and not application.customer_id else payload.pending_profile
        if not updates:
            return application
        if actor.role == CUSTOMER:
            updates["last_customer_activity_at"] = utc_now()
        from pymongo import ReturnDocument

        updates.update({"updated_at": utc_now(), "updated_by": actor.require_id()})
        row = await self._db.applications.find_one_and_update(
            {"_id": to_object_id(application_id), "user_id": application.user_id,
             "status": ApplicationStatus.DRAFT, "is_deleted": False,
             **({"version": application.version} if _authorized_application is not None else {})},
            {"$set": updates, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER,
        )
        if row is None:
            raise ConflictError("Application changed or was submitted. Reload before editing.")
        updated = Application.model_validate(row)
        await write_audit_log(
            self._db, event_type=AuditEvent.APPLICATION_UPDATED, user_id=actor.require_id(), metadata={"application_id": application_id}
        )
        if application.lead_id:
            await self._log_lead_timeline(application.lead_id, LeadTimelineEvent.CUSTOMER_SAVED_DRAFT, {"application_id": application_id})
        return updated or application

    async def submit_application(self, application_id: str, payload: SubmitApplicationRequest, actor: User, *, _staff_actor: User | None = None) -> Application:
        application = await self.get_own_application(application_id, actor)
        # Never invent consent for a legacy draft without stored authorization.
        if (application.partner_attribution and application.partner_attribution.get("origin") == "link"
            and (payload.referral_consent is False or application.partner_attribution.get("customer_authorized") is False or (application.partner_attribution.get("customer_authorized") is not True and payload.referral_consent is not True))):
            raise ValidationError("Explicit referral authorization is required before submitting this application.")
        from app.features.customer.application_onboarding import integrated
        from app.features.referral_partner_management.session_db import PartnerSessionDB
        if integrated(application) and not application.customer_id and not isinstance(self._db, PartnerSessionDB):
            from pymongo.errors import DuplicateKeyError, OperationFailure
            try:
                async with await self._db.client.start_session() as session, session.start_transaction():
                    bound = PartnerSessionDB(self._db, session)
                    await bound.users.update_one({"_id": to_object_id(actor.require_id())}, {"$inc": {"application_profile_revision": 1}})
                    return await CustomerService(bound, self._redis).submit_application(application_id, payload, actor, _staff_actor=_staff_actor)
            except (DuplicateKeyError, OperationFailure) as exc:
                if isinstance(exc, OperationFailure) and not exc.has_error_label("TransientTransactionError"):
                    raise
                raise ConflictError("Application changed while saving. Reload and retry your submission.") from None
        if application.partner_attribution:
            from app.features.referral_partner_management.session_db import PartnerSessionDB

            if not isinstance(self._db, PartnerSessionDB):
                async with await self._db.client.start_session() as session, session.start_transaction():
                    return await CustomerService(PartnerSessionDB(self._db, session), self._redis).submit_application(application_id, payload, actor, _staff_actor=_staff_actor)
        if application.status == ApplicationStatus.SUBMITTED:
            await self._ensure_submitted_case(application)
            return await self._applications.find_by_id(application_id) or application
        if application.status != ApplicationStatus.DRAFT:
            raise ConflictError("This application cannot be submitted.")

        form_def = await self.get_form_definition_for_application(application)
        if form_def is None:
            raise ValidationError("This application's form definition no longer exists.")

        errors = validate_form_data(form_def.fields, application.form_data)
        for group in form_def.repeatable_groups:
            blocks = application.form_data.get(group.key) or []
            if len(blocks) < group.min_count:
                errors.append(f"{group.label}: at least {group.min_count} required.")
            for block in blocks:
                errors.extend(validate_form_data(group.fields, block))
        if errors:
            raise ValidationError(" ".join(errors))

        documents = await self._documents.find_current_for_application(application_id)
        uploaded = [d for d in documents if d.document_status == DocumentAvailabilityStatus.UPLOADED]
        # "I don't have this document" production fix: a required document is now
        # "accounted for" by either a real upload OR a NOT_AVAILABLE declaration — only a
        # document with no current row of either kind still blocks submission. Front &
        # Back requirements are the one exception: `mark_document_not_available` already
        # refuses front/back document types, so they can only ever be accounted for by a
        # real upload of BOTH sides, not a side-blind "any current row" check.
        accounted_type_ids = {d.document_type_id for d in documents}
        missing_docs = []
        for rd in form_def.required_documents:
            if not rd.required or rd.hidden:
                continue
            if rd.front_back_upload:
                sides = {d.side for d in uploaded if d.document_type_id == rd.document_type_id}
                if not {DocumentSide.FRONT, DocumentSide.BACK}.issubset(sides):
                    missing_docs.append(rd.document_type_id)
            elif rd.document_type_id not in accounted_type_ids:
                missing_docs.append(rd.document_type_id)
        if application.product_category == "insurance":
            from app.features.insurance_management.document_rules import requirements_status

            names = await self.resolve_document_type_name_map({r.document_type_id for r in form_def.required_documents})
            _, missing_docs = requirements_status(form_def.required_documents, names, documents, verified=False)
        if missing_docs:
            raise ValidationError("Please upload all required documents before submitting.")

        customer_id = application.customer_id
        if customer_id is None:
            details = payload.profile
            existing_profile = await self.get_own_customer(actor) if integrated(application) else None
            if integrated(application) and existing_profile is None:
                from app.features.customer.application_onboarding import profile
                details = profile(application, form_def, payload.profile)
            if details is None and existing_profile is None:
                raise ValidationError("Profile details are required to submit this application.")
            customer = existing_profile or await self._create_customer_from_profile(details, actor, converted_from_lead_id=application.lead_id)
            customer_id = customer.require_id()

        from pymongo import ReturnDocument

        submitted_at = utc_now()
        partner_updates = {}
        if application.partner_attribution and not application.partner_attribution.get("released_at"):
            from app.features.referral_partner_management.portal_service import PartnerPortalService

            partner_updates = await PartnerPortalService(self._db).customer_submission_updates(application, actor)
        if application.partner_attribution and application.partner_attribution.get("origin") == "link" and payload.referral_consent is True:
            partner_updates.update({"partner_attribution.customer_authorized": True,
                                    "partner_attribution.customer_consent_at": application.partner_attribution.get("customer_consent_at") or submitted_at})
        row = await self._db.applications.find_one_and_update(
            {"_id": to_object_id(application_id), "user_id": actor.require_id(),
             "status": ApplicationStatus.DRAFT, "is_deleted": False},
            {"$set": {"status": ApplicationStatus.SUBMITTED, "submitted_at": submitted_at,
                      "customer_id": customer_id, "pending_profile": None,
                      "last_customer_activity_at": application.last_customer_activity_at if _staff_actor else submitted_at, "updated_at": submitted_at,
                      "updated_by": (_staff_actor or actor).require_id(), **partner_updates}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if row is None:
            current = await self.get_own_application(application_id, actor)
            if current.status != ApplicationStatus.SUBMITTED:
                raise ConflictError("Application changed. Reload before submitting.")
            await self._ensure_submitted_case(current)
            return await self._applications.find_by_id(application_id) or current
        updated = Application.model_validate(row)
        await write_audit_log(
            self._db, event_type=AuditEvent.APPLICATION_SUBMITTED, user_id=(_staff_actor or actor).require_id(), metadata={"application_id": application_id}
        )
        if application.lead_id:
            await self._log_lead_timeline(application.lead_id, "application_submitted" if _staff_actor else LeadTimelineEvent.CUSTOMER_SUBMITTED_APPLICATION, {"application_id": application_id, **({"employee_user_id": _staff_actor.require_id()} if _staff_actor else {})})

        if updated.customer_id and updated.assigned_to:
            await self._bind_customer_assignment(updated.customer_id, _staff_actor or actor)
            updated = await self._applications.find_by_id(application_id) or updated

        if (updated.partner_attribution and updated.partner_attribution.get("released_at")
                and updated.auto_assignment_eligible and updated.assignment_pending):
            # A newly submitted/released referral enters intake here, exactly once.
            from app.features.leads.auto_assignment import AutoAssignment

            await AutoAssignment(self._db).assign("applications", updated.require_id(), actor)
            updated = await self._applications.find_by_id(updated.require_id()) or updated
        await self._ensure_submitted_case(updated)
        return await self._applications.find_by_id(application_id) or updated

    async def _ensure_submitted_case(self, application: Application) -> None:
        if application.partner_attribution and not application.partner_attribution.get("released_at"):
            return
        # Existing case creation is idempotent. Reconcile on a repeated request too,
        # so a transport failure after committing submission can be safely resumed.
        from pymongo.errors import DuplicateKeyError

        from app.features.customer.submitted_identity import enrich_submitted_identity
        await enrich_submitted_identity(self._db, application)
        # Case reconciliation is never an assignment intake or historical retry.

        try:
            if application.product_category == "loan":
                from app.features.loan_management.service import LoanCaseService

                await LoanCaseService(self._db).ensure_case_for_application(application.require_id())
            elif application.product_category == "insurance":
                from app.features.insurance_management.service import InsuranceCaseService

                await InsuranceCaseService(self._db).ensure_case_for_application(application.require_id())
        except DuplicateKeyError:
            if not await self._db.application_workflows.find_one({"application_id": application.require_id(), "is_deleted": False}):
                raise

    # ================================================================== documents

    async def _resolve_application_for_actor(self, application_id: str, actor: User) -> Application:
        # Same role split as the `GET /applications/{id}` router endpoint, centralized
        # here so every document operation (upload, confirm, history) shares it — a
        # Customer only ever reaches their own application, Employee only one assigned to
        # them, Owner unrestricted; anything else (e.g. Referral Partner) is denied
        # outright rather than falling through to the staff branch.
        if actor.role == CUSTOMER:
            return await self.get_own_application(application_id, actor)
        if actor.role in (OWNER, EMPLOYEE):
            return await self.get_application_for_staff(application_id, actor)
        raise ForbiddenError("You do not have access to this application.")

    async def _required_document_definition(self, application: Application, document_type_id: str) -> RequiredDocumentDefinition | None:
        # `None` means this document type isn't part of the product's Product Schema
        # checklist at all — that's a legitimate case, not an error: the Loan/Insurance
        # Case pipeline's "request additional documents" flow
        # (loan_management/insurance_management `request_documents`) lets staff ask for
        # an ad-hoc document type mid-processing that was never anticipated in the
        # original schema. Only a document type the schema DOES know about is subject to
        # its `hidden`/`allowed_types` rules; an ad-hoc one falls back to the original,
        # pre-Product-Schema behavior of "any known document_type_id is uploadable."
        form_def = await self._form_defs.find_by_id(application.form_definition_id)
        if form_def is None:
            return None
        for rd in form_def.required_documents:
            if rd.document_type_id == document_type_id:
                return rd
        return None

    def _assert_document_upload_allowed(self, rd: RequiredDocumentDefinition | None, file_name: str) -> None:
        if rd is None:
            return
        # `hidden` is blocked for every role, not just Customer — a hidden required-document
        # entry is "never asked for" at all (see RequiredDocumentDefinition's own intent),
        # and nothing in this feature asks for a staff-only bypass of that.
        if rd.hidden:
            raise ValidationError("This document type is not available for upload.")
        if rd.allowed_types:
            extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
            allowed = {t.lower().lstrip(".") for t in rd.allowed_types}
            if extension not in allowed:
                raise ValidationError(f"File type not allowed. Allowed types: {', '.join(sorted(allowed))}.")

    async def _next_doc_version(self, application_id: str, document_type_id: str, side: str | None = None) -> tuple[int, str | None]:
        current = await self._documents.find_current_for_application(application_id)
        existing = next((d for d in current if d.document_type_id == document_type_id and d.side == side), None)
        if existing is None:
            return 1, None
        return existing.doc_version + 1, existing.require_id()

    async def get_document_upload_url(
        self, application_id: str, document_type_id: str, file_name: str, actor: User, content_type: str | None,
        *, _authorized_application: Application | None = None,
    ) -> tuple[str, str]:
        """Mint a document upload URL after the normal application authorization check.

        ``_authorized_application`` is an internal composition hook for an Insurance
        case endpoint which has already applied the stricter case-level visibility rule.
        It is not exposed by the generic Application router.
        """
        application = _authorized_application or await self._resolve_application_for_actor(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        if await self._document_types.find_by_id(document_type_id) is None:
            raise ValidationError("Unknown document_type_id.")
        rd = await self._required_document_definition(application, document_type_id)
        self._assert_document_upload_allowed(rd, file_name)
        s3_key = f"application-documents/{application.application_code}/{document_type_id}/{file_name}"
        url = generate_presigned_upload_url(s3_key, expires_in=_UPLOAD_URL_EXPIRE_SECONDS, content_type=content_type)
        return url, s3_key

    async def confirm_document(
        self, application_id: str, payload: ConfirmDocumentRequest, actor: User, *,
        _authorized_application: Application | None = None,
    ) -> ApplicationDocument:
        # `s3_key` is never trusted from the client (see the request schema's own
        # docstring on this field): a caller could otherwise point this at ANY key in the
        # shared bucket (e.g. another customer's document, or an employee-documents key)
        # and immediately read it back via `document_download_url`. Re-derive it
        # server-side with the exact same expression `get_document_upload_url` used to
        # mint the presigned PUT, so the only key ever persisted is the one this
        # application's own upload flow actually issued.
        application = _authorized_application or await self._resolve_application_for_actor(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        # Shared partner documents use one transaction and the application's
        # version fence, so employee uploads and partner replacements serialize.
        from app.features.referral_partner_management.session_db import PartnerSessionDB
        if application.partner_attribution and not isinstance(self._db, PartnerSessionDB):
            from pymongo.errors import OperationFailure
            try:
                async with await self._db.client.start_session() as session, session.start_transaction():
                    bound = PartnerSessionDB(self._db, session)
                    canonical = CustomerService(bound, self._redis)
                    fresh = await canonical._resolve_application_for_actor(application_id, actor)
                    touched = await bound.applications.update_one({"_id": to_object_id(application_id), "version": fresh.version}, {"$inc": {"version": 1}, "$set": {"updated_at": utc_now(), "updated_by": actor.require_id()}})
                    if not touched.matched_count:
                        raise ConflictError("Application changed while uploading. Reload before retrying.")
                    return await canonical.confirm_document(application_id, payload, actor, _authorized_application=fresh)
            except OperationFailure as exc:
                if exc.has_error_label("TransientTransactionError"):
                    raise ConflictError("Application changed while uploading. Reload before retrying.") from None
                raise
        document_type = await self._document_types.find_by_id(payload.document_type_id)
        if document_type is None:
            raise ValidationError("Unknown document_type_id.")
        rd = await self._required_document_definition(application, payload.document_type_id)
        self._assert_document_upload_allowed(rd, payload.file_name)

        # Front & Back upload — generic: gated purely by this requirement's own
        # front_back_upload flag, never by document name/type matching.
        front_back = rd.front_back_upload if rd is not None else False
        insurance_optional_pair = False
        if application.product_category == "insurance":
            from app.features.insurance_management.document_rules import (
                document_kind,
                front_back_supported,
            )

            insurance_optional_pair = front_back_supported(document_type.name) and rd is not None and not rd.multiple_upload
            if document_kind(document_type.name) == "photo":
                front_back = False
            if insurance_optional_pair:
                front_back = payload.side is not None
        if front_back and payload.side not in DocumentSide.ALL:
            raise ValidationError("This document requires a 'side' of 'front' or 'back'.")
        if not front_back and payload.side is not None:
            raise ValidationError("This document does not support front/back upload.")

        s3_key = f"application-documents/{application.application_code}/{payload.document_type_id}/{payload.file_name}"
        size = get_object_size(s3_key)
        if size is None:
            raise ValidationError("Upload did not complete — please try again.")
        if rd is not None and rd.max_size_mb is not None and size > rd.max_size_mb * 1024 * 1024:
            raise ValidationError(f"File exceeds the maximum size of {rd.max_size_mb}MB.")

        # A document type outside the Product Schema (the Case pipeline's ad-hoc
        # "additional documents requested" flow — see `_required_document_definition`)
        # has no `multiple_upload` setting to consult; default to the single-current-slot
        # behavior, same as every schema-known type defaults to.
        multiple_upload = rd.multiple_upload if rd is not None else False
        doc_version, replaces_id = (
            (1, None) if multiple_upload else await self._next_doc_version(application_id, payload.document_type_id, side=payload.side)
        )
        # Bank Statement password — OPTIONAL, and only ever persisted when this
        # document is password-eligible: a per-product-schema `password_protected`
        # override on the RequiredDocumentDefinition if explicitly set, otherwise the
        # DocumentType's own global `supports_password` flag (Owner-configured once on
        # the master-data row, e.g. "Bank Statement") — the exact same effective value
        # `RequiredDocumentResponse.supports_password` already exposes to the frontend,
        # so the UI and the backend can never disagree about whether to expect one. A
        # password submitted for a non-eligible document is silently dropped, not an
        # error — defense in depth on top of the frontend only ever showing/sending the
        # field for a password-eligible type. Encrypted immediately with the project's
        # existing Fernet utility; the plaintext is never assigned to a variable again.
        effective_supports_password = (
            rd.password_protected if (rd is not None and rd.password_protected is not None) else document_type.supports_password
        )
        if application.product_category == "insurance":
            from app.features.insurance_management.document_rules import password_supported

            effective_supports_password = password_supported(document_type.name, effective_supports_password)
        password_encrypted = encrypt(payload.password) if (effective_supports_password and payload.password) else None
        document = ApplicationDocument(
            application_id=application_id, document_type_id=payload.document_type_id, file_name=payload.file_name,
            s3_key=s3_key, content_type=payload.content_type, created_by=actor.require_id(),
            file_size_bytes=size, doc_version=doc_version, replaces_document_id=replaces_id,
            password_encrypted=password_encrypted, side=payload.side,
        )
        document_id = await self._documents.insert(document)
        if insurance_optional_pair:
            # Retire incompatible slots on single/pair replacement, keeping history.
            await self._documents.collection.update_many(
                {"application_id": application_id, "document_type_id": payload.document_type_id,
                 "is_current": True, "side": None if payload.side else {"$in": ["front", "back"]}},
                {"$set": {"is_current": False}},
            )
            if payload.side:
                # One logical password for the current pair, including explicit clearing.
                await self._documents.collection.update_many(
                    {"application_id": application_id, "document_type_id": payload.document_type_id,
                     "is_current": True, "side": {"$in": ["front", "back"]}},
                    {"$set": {"password_encrypted": password_encrypted}},
                )
        if not multiple_upload:
            # Insert-then-sweep, not find-then-demote-then-insert: this always converges
            # on exactly one current row per (application, document type, side) even if
            # two re-uploads race each other, because each sweep demotes every OTHER
            # current row, including one just inserted by a concurrent call.
            await self._documents.supersede_current(
                application_id, payload.document_type_id, keep_document_id=document_id, updated_by=actor.require_id(), side=payload.side,
            )
        await write_audit_log(self._db, event_type=AuditEvent.DOCUMENT_UPLOADED, user_id=actor.require_id(), metadata={"application_id": application_id})
        if actor.role == CUSTOMER:
            await self._applications.update(application_id, {"last_customer_activity_at": utc_now()}, updated_by=actor.require_id())
        return await self._documents.find_by_id(document_id) or document

    async def mark_document_not_available(self, application_id: str, document_type_id: str, actor: User, *, _authorized_application: Application | None = None) -> ApplicationDocument:
        application = _authorized_application or await self.get_own_application(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        if await self._document_types.find_by_id(document_type_id) is None:
            raise ValidationError("Unknown document_type_id.")
        rd = await self._required_document_definition(application, document_type_id)
        if rd is None:
            # No schema entry to consult for required/optional — this is either an
            # unknown-to-this-application type or a Case-pipeline ad-hoc request; either
            # way there's no basis to authorize an exception to "upload it," so don't.
            raise ValidationError("This document type is not part of this application's document checklist.")
        if rd.hidden:
            raise ValidationError("This document type is not available for upload.")
        if rd.front_back_upload:
            raise ValidationError("Front/Back documents cannot be marked as not available.")

        # "I don't have this document" production fix: a required document may now also
        # be declared not-available (the submission/document-completion gates below treat
        # NOT_AVAILABLE as satisfying "this required document has been accounted for",
        # distinct from VERIFIED for reporting) — required no longer forbids this. A
        # document staff have already VERIFIED still cannot be overwritten this way: that
        # would let a customer silently erase a completed review; re-upload/replacement
        # must go through the existing authorized document lifecycle instead.
        current_docs = await self._documents.find_current_for_application(application_id)
        existing = next((d for d in current_docs if d.document_type_id == document_type_id), None)
        if existing is not None and existing.verification_status == DocumentVerificationStatus.VERIFIED:
            raise ForbiddenError("This document has already been verified and cannot be marked unavailable.")
        doc_version = existing.doc_version + 1 if existing is not None else 1
        replaces_id = existing.require_id() if existing is not None else None
        document = ApplicationDocument(
            application_id=application_id, document_type_id=document_type_id, created_by=actor.require_id(),
            document_status=DocumentAvailabilityStatus.NOT_AVAILABLE, doc_version=doc_version, replaces_document_id=replaces_id,
        )
        document_id = await self._documents.insert(document)
        # A real upload always supersedes a prior "not available" placeholder too — this
        # sweep is unconditional (unlike confirm_document's, which skips it for
        # multiple_upload types), since "not available" is a single-slot concept
        # regardless of the document type's multiple_upload setting.
        await self._documents.supersede_current(application_id, document_type_id, keep_document_id=document_id, updated_by=actor.require_id())
        await write_audit_log(
            self._db, event_type=AuditEvent.DOCUMENT_MARKED_UNAVAILABLE, user_id=actor.require_id(),
            metadata={"application_id": application_id, "document_type_id": document_type_id},
        )
        await self._applications.update(application_id, {"last_customer_activity_at": utc_now()} if actor.role == CUSTOMER else {"updated_at": utc_now()}, updated_by=actor.require_id())
        return await self._documents.find_by_id(document_id) or document

    async def list_own_documents(self, application_id: str, actor: User) -> list[ApplicationDocument]:
        await self.get_own_application(application_id, actor)
        return await self._documents.find_current_for_application(application_id)

    async def list_documents_for_staff(
        self, application_id: str, actor: User, *, _authorized_application: Application | None = None,
    ) -> list[ApplicationDocument]:
        application = _authorized_application or await self.get_application_for_staff(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        return await self._documents.find_current_for_application(application_id)

    async def get_document_history(
        self, application_id: str, document_type_id: str, actor: User, *, _authorized_application: Application | None = None,
    ) -> list[ApplicationDocument]:
        application = _authorized_application or await self._resolve_application_for_actor(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        history = await self._documents.find_for_application_and_type(application_id, document_type_id)
        return sorted(history, key=lambda d: d.created_at, reverse=True)

    def document_download_url(self, document: ApplicationDocument) -> str | None:
        if document.s3_key is None:
            return None
        return generate_presigned_download_url(document.s3_key, expires_in=_DOWNLOAD_URL_EXPIRE_SECONDS)

    def document_attachment_url(self, document: ApplicationDocument) -> str | None:
        """A second, distinct presigned URL for the SAME object, with
        `Content-Disposition: attachment` set so the browser actually saves the file
        instead of rendering it inline — `document_download_url` above stays the
        inline/Preview URL; this is the real "Download" one."""
        if document.s3_key is None:
            return None
        disposition = f'attachment; filename="{document.file_name or "document"}"'
        return generate_presigned_download_url(
            document.s3_key, expires_in=_DOWNLOAD_URL_EXPIRE_SECONDS, response_content_disposition=disposition
        )

    async def _get_document_for_staff(
        self, application_id: str, document_id: str, actor: User, *, _authorized_application: Application | None = None,
    ) -> ApplicationDocument:
        application = _authorized_application or await self.get_application_for_staff(application_id, actor)
        if application.require_id() != application_id:
            raise NotFoundError("Application not found.")
        document = await self._documents.find_by_id(document_id)
        if document is None or document.application_id != application_id:
            raise NotFoundError("Document not found.")
        return document

    async def reveal_document_password(self, application_id: str, document_id: str, actor: User) -> str:
        from app.features.access_control.permission_engine import PermissionEngine
        from app.features.auth.pin_service import limit
        from app.security.encryption import decrypt

        if actor.role not in {OWNER, EMPLOYEE} or not await PermissionEngine(
            self._db
        ).has_permission(actor, module="customer", resource="document_passwords", action="view"):
            raise ForbiddenError("Document password reveal permission is required.")
        if not await PermissionEngine(self._db).has_permission(
            actor, module="customer", resource="customers", action="view"
        ):
            raise ForbiddenError("Customer viewing permission is required.")
        if actor.role == EMPLOYEE and not await self._db.employees.find_one(
            {"user_id": actor.require_id(), "status": "active", "is_deleted": False}, {"_id": 1}
        ):
            raise ForbiddenError("An active employee profile is required.")
        document = await self._get_document_for_staff(application_id, document_id, actor)
        await limit(self._db, "document-password:" + actor.require_id(), 20, 60)
        if not document.password_encrypted:
            raise NotFoundError("No document password is stored.")
        application = await self.get_application_for_staff(application_id, actor)
        # Fail closed if the append-only audit write fails. Never audit plaintext.
        await write_audit_log(
            self._db,
            event_type="document_password_revealed",
            user_id=actor.require_id(),
            metadata={
                "customer_id": application.customer_id,
                "application_id": application_id,
                "document_id": document_id,
                "document_type_id": document.document_type_id,
            },
        )
        return decrypt(document.password_encrypted)

    async def verify_document(
        self, application_id: str, document_id: str, actor: User, *, _authorized_application: Application | None = None,
    ) -> ApplicationDocument:
        document = await self._get_document_for_staff(
            application_id, document_id, actor, _authorized_application=_authorized_application
        )
        if document.document_status == DocumentAvailabilityStatus.NOT_AVAILABLE:
            raise ValidationError("This document has not been uploaded yet and cannot be verified.")
        updated = await self._documents.update(
            document_id,
            {
                "verification_status": DocumentVerificationStatus.VERIFIED,
                "verified_by": actor.require_id(), "verified_at": utc_now(), "rejection_reason": None,
            },
            updated_by=actor.require_id(),
        )
        assert updated is not None
        await write_audit_log(
            self._db, event_type=AuditEvent.DOCUMENT_VERIFIED, user_id=actor.require_id(),
            metadata={"application_id": application_id, "document_id": document_id},
        )
        return updated

    async def reject_document(
        self, application_id: str, document_id: str, reason: str, actor: User, *, _authorized_application: Application | None = None,
    ) -> ApplicationDocument:
        document = await self._get_document_for_staff(
            application_id, document_id, actor, _authorized_application=_authorized_application
        )
        if document.document_status == DocumentAvailabilityStatus.NOT_AVAILABLE:
            raise ValidationError("This document has not been uploaded yet and cannot be rejected.")
        # Notify only on a genuinely NEW rejection event, not on every API call — an
        # accidental double-submit/retried request against a document that's already
        # rejected must not spam a second notification for the same event. A document
        # rejected again after a fresh re-upload is a brand-new row (its own fresh
        # `pending` verification_status, per CustomerService.confirm_document's
        # supersede-on-reupload), so it always correctly produces its own new,
        # actionable notification.
        already_rejected = document.verification_status == DocumentVerificationStatus.REJECTED
        updated = await self._documents.update(
            document_id,
            {
                "verification_status": DocumentVerificationStatus.REJECTED,
                "verified_by": actor.require_id(), "verified_at": utc_now(), "rejection_reason": reason,
            },
            updated_by=actor.require_id(),
        )
        assert updated is not None
        await write_audit_log(
            self._db, event_type=AuditEvent.DOCUMENT_REJECTED, user_id=actor.require_id(),
            metadata={"application_id": application_id, "document_id": document_id, "reason": reason},
        )
        # Customer-facing notification — reuses the existing Reminders/Notification
        # engine (RemindersService.notify, Owner-template-aware) verbatim, the same
        # mechanism every other in-app notification in this codebase already goes
        # through (Lead Assigned, Task Assigned, Support Request). Fired only after both
        # the mutation and its audit log write have succeeded above, so a failed
        # rejection never produces a false notification. Internal-only staff/verifier
        # identity is never exposed to the customer — only the document name and the
        # rejection reason staff themselves wrote.
        if not already_rejected:
            application = await self._applications.find_by_id(application_id)
            document_type = await self._document_types.find_by_id(document.document_type_id)
            document_name = document_type.name if document_type else "your document"
            if application is not None:
                await self._reminders.notify(
                    recipient_user_id=application.user_id, notification_type=NotificationType.DOCUMENT_REJECTED,
                    default_title="Document Rejected", default_message=f"Your {document_name} was rejected. {reason}",
                    variables={"document_name": document_name, "reason": reason},
                    entity_type="application", entity_id=application_id,
                )
        return updated

    # ================================================================== Owner/Employee views

    async def _acting_employee_id(self, actor: User) -> str | None:
        if actor.role != EMPLOYEE:
            return None
        employee = await self._employees.find_by_user_id(actor.require_id())
        return employee.require_id() if employee else _NO_ASSIGNMENT_SENTINEL

    async def get_application_for_staff(self, application_id: str, actor: User) -> Application:
        application = await self._applications.find_by_id(application_id)
        if application is None:
            raise NotFoundError("Application not found.")
        if actor.role == EMPLOYEE:
            employee_id = await self._acting_employee_id(actor)
            if application.assigned_to != employee_id:
                raise ForbiddenError("This application isn't assigned to you.")
        return application

    async def list_applications_for_staff(
        self, actor: User, *, search: str | None, customer_id: str | None, assigned_to: str | None,
        unassigned_only: bool = False, status: str | None = None,
        product_category: str | None = None, skip: int = 0, limit: int = 20, sort: list[tuple[str, int]] | None = None,
    ) -> tuple[list[Application], int]:
        # The "Unassigned Applications" queue is an Owner-only concept — an Employee has
        # no business seeing work nobody (including them) has been given yet, so this
        # flag is force-disabled for Employees regardless of what a request sends.
        if actor.role == EMPLOYEE:
            assigned_to = await self._acting_employee_id(actor)
            unassigned_only = False
        return await self._applications.search_and_filter(
            search=search, customer_id=customer_id, assigned_to=assigned_to, unassigned_only=unassigned_only, status=status,
            product_category=product_category, skip=skip, limit=limit, sort=sort,
        )

    async def assign_application(self, application_id: str, employee_id: str, actor: User) -> Application:
        previous = await self._applications.find_by_id(application_id)
        if previous is None:
            raise NotFoundError("Application not found.")
        if actor.role == OWNER:
            from app.features.customer.registration_ownership import subject_for_record

            subject = await subject_for_record(self._db, previous.model_dump())
            if subject:
                ownership, subject_id = subject
                await ownership.reassign(subject_id, employee_id, actor, enforce_eligibility=False)
                return await self._applications.find_by_id(application_id)
        if await self._employees.find_by_id(employee_id) is None:
            raise ValidationError("Unknown employee_id.")
        updated = await self._applications.update(application_id, {"assigned_to": employee_id, "assigned_by": actor.require_id(), "assigned_at": utc_now()}, updated_by=actor.require_id())
        if updated is None:
            raise NotFoundError("Application not found.")
        await write_audit_log(
            self._db, event_type=AuditEvent.APPLICATION_ASSIGNED, user_id=actor.require_id(),
            metadata={"application_id": application_id, "employee_id": employee_id, "old_employee_id": previous.assigned_to, "source": "manual"},
        )
        # Assignment-consistency fix: once a Loan/Insurance Case exists for this
        # Application, `ApplicationWorkflow.assigned_to` (Loan Management's own copy) is
        # kept in sync too, so it can never diverge from what this endpoint just set —
        # this used to be entirely independent, which is exactly why Loan Management
        # could show "Satyaa K" while Customer Applications showed "Unassigned" for the
        # same case. Mirrored in the other direction by
        # LoanCaseService/InsuranceCaseService.assign_case.
        case = await self._workflows.find_by_application_id(application_id)
        # Insurance case.assigned_to is an Advisor. Application.assigned_to remains its
        # independent employee-visibility assignment, so only Loan cases are mirrored.
        if case is not None and case.case_type == "loan" and case.assigned_to != employee_id:
            is_reassignment = case.assigned_to is not None
            await self._workflows.update(case.require_id(), {"assigned_to": employee_id}, updated_by=actor.require_id())
            await write_audit_log(
                self._db, event_type=WorkflowAuditEvent.CASE_REASSIGNED if is_reassignment else WorkflowAuditEvent.CASE_ASSIGNED,
                user_id=actor.require_id(), metadata={"application_workflow_id": case.require_id(), "employee_id": employee_id},
            )
        return updated

    async def list_customers_for_staff(self, actor: User, *, search: str | None, skip: int, limit: int, sort: list[tuple[str, int]] | None) -> tuple[list[Customer], int]:
        if actor.role == EMPLOYEE:
            employee_id = await self._acting_employee_id(actor)
            assigned_apps = await self._applications.find_many({"assigned_to": employee_id}, limit=1000)
            customer_ids = {a.customer_id for a in assigned_apps if a.customer_id}
            if not customer_ids:
                return [], 0
            scope = {"_id": {"$in": [to_object_id(c) for c in customer_ids]}, "account_deleted_at": None, "account_bin_batch": None}
            customers = await self._customers.find_many(scope, limit=limit, skip=skip)
            return customers, await self._customers.count(scope)
        return await self._customers.search_and_filter(search=search, skip=skip, limit=limit, sort=sort)

    async def get_customer_for_staff(self, customer_id: str, actor: User) -> Customer:
        customer = await self._customers.find_by_id(customer_id)
        if customer is None:
            raise NotFoundError("Customer not found.")
        if actor.role == EMPLOYEE:
            employee_id = await self._acting_employee_id(actor)
            has_assignment = await self._applications.find_many({"customer_id": customer_id, "assigned_to": employee_id}, limit=1)
            if not has_assignment:
                raise ForbiddenError("This customer isn't assigned to you.")
        return customer

    # ================================================================== name resolution

    async def resolve_lead_info(self, customer: Customer) -> tuple[str | None, str | None]:
        """`(lead_code, lead_source_name)` for a Lead-origin Customer, `(None, None)` for
        a Direct one. `Customer.converted_from_lead_id` is the sole source of truth for
        "did this customer originate from a Lead" (never product/employee/referral) — see
        that field's own docstring. Resolves the Lead's `source_id` the same way
        `LeadService.resolve_names` does for Leads themselves — one resolution pattern,
        not two — except this one intentionally does NOT filter by active status:
        a Lead source that's since been deactivated shouldn't make a converted
        customer's original source disappear from their record."""
        if customer.converted_from_lead_id is None:
            return None, None
        lead = await self._leads.find_by_id(customer.converted_from_lead_id)
        if lead is None:
            return None, None
        source = await self._lead_sources.find_by_id(lead.source_id)
        return lead.lead_code, source.name if source else None

    async def resolve_case_info_for_applications(self, applications: list[Application]) -> dict[str, ApplicationWorkflow]:
        """Application id -> its linked Loan/Insurance Case, batched — the same
        `find_by_application_id` relationship the Portal dashboard already uses
        one-at-a-time (see `_own_dashboard`), just resolved for many applications at once
        for the staff Applications list/detail and the Customer View."""
        application_ids = [a.require_id() for a in applications]
        if not application_ids:
            return {}
        cases = await self._workflows.find_many({"application_id": {"$in": application_ids}}, limit=len(application_ids))
        return {c.application_id: c for c in cases}

    async def resolve_case_status_labels(self, cases: list[ApplicationWorkflow]) -> dict[str, str]:
        """Case id -> human-readable current-stage label, via the exact same
        `WorkflowDefinition` lookup the Portal dashboard already uses (`_own_dashboard`) —
        one label-resolution implementation for both surfaces."""
        labels: dict[str, str] = {}
        for case in cases:
            definition = await self._workflow_defs.find_by_case_type_status(case.case_type, case.current_status)
            labels[case.require_id()] = definition.label if definition else case.current_status
        return labels

    async def resolve_names_for_applications(self, applications: list[Application]) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
        customer_ids = {a.customer_id for a in applications if a.customer_id}
        loan_ids = {a.product_id for a in applications if a.product_category == "loan"}
        insurance_ids = {a.product_id for a in applications if a.product_category == "insurance"}
        employee_ids = {a.assigned_to for a in applications if a.assigned_to}

        customers = await self._customers.find_many({}, limit=1000) if customer_ids else []
        loan_products = await self._loan_products.find_many({}, limit=500)
        insurance_products = await self._insurance_products.find_many({}, limit=500)
        employees = await self._employees.find_many({}, limit=500) if employee_ids else []

        customer_map = {c.require_id(): c.full_name for c in customers if c.require_id() in customer_ids}
        product_map = {p.require_id(): p.name for p in loan_products if p.require_id() in loan_ids}
        product_map.update({p.require_id(): p.name for p in insurance_products if p.require_id() in insurance_ids})
        employee_map = {e.require_id(): e.display_name for e in employees if e.require_id() in employee_ids}
        return customer_map, product_map, employee_map

    async def resolve_document_type_names(self, documents: list[ApplicationDocument]) -> dict[str, str]:
        type_ids = {d.document_type_id for d in documents}
        if not type_ids:
            return {}
        types = await self._document_types.find_many({}, limit=500)
        return {t.require_id(): t.name for t in types if t.require_id() in type_ids}

    async def resolve_verifier_names(self, documents: list[ApplicationDocument]) -> dict[str, str]:
        # `verified_by` stores the acting user's own auth id (BaseDocument's usual
        # created_by/updated_by convention) rather than an employee_id, since an Owner
        # (no Employee record at all) can verify/reject documents too, not only an
        # assigned Employee — keyed by `Employee.user_id`, not `Employee.id`.
        verifier_ids = {d.verified_by for d in documents if d.verified_by}
        if not verifier_ids:
            return {}
        employees = await self._employees.find_many({}, limit=500)
        return {e.user_id: e.display_name for e in employees if e.user_id in verifier_ids}

    # ================================================================== Phase 5: Portal Home / Dashboard
    # Read-only composition of already-frozen modules (Leads, Applications, the Workflow
    # Engine, Communication History, Reminders/Tasks) — no line changed under any of
    # them, matching the exact pattern this service has used since Module 6B.

    _CASE_NEXT_ACTION: ClassVar[dict[str, str]] = {
        "documents_pending": "Upload the requested documents",
        "credit_evaluation": "Your application is under credit review",
        "offer_acceptance": "Review and accept your loan offer",
        "additional_documents": "Upload the additional documents requested",
        "esign_nach_kyc": "Complete your eSign / NACH / KYC",
        "final_evaluation": "Your application is under final review",
        "send_for_disbursement": "Your loan is being processed for disbursement",
        "disbursed": "Your loan has been disbursed",
        # Insurance Policy Leads pipeline (2026-09-07 redesign).
        "fresh_lead": "Your insurance application has been received",
        "policy_document": "We're collecting and verifying your policy documents",
        "policy_login": "Your policy is being logged in with the insurer",
        "policy_issued": "Your policy has been issued",
        "re_eligible": "Your application is eligible to be re-processed",
        "rejected": "Contact support for more information",
        "on_hold": "Your application is on hold — we'll be in touch",
    }

    async def _resolve_primary_application(self, actor: User) -> Application | None:
        # `find_for_user` is already sorted newest-first — the most recently submitted
        # application is "the" application this customer is tracking; if none has been
        # submitted yet, fall back to their most recent draft.
        from app.shared.bounded_reads import page

        # Preserve the existing newest-200 selection window, but fetch only IDs
        # and status instead of enriching 200 full applications for one RM card.
        candidates = await page(self._db.applications.find({"user_id": actor.require_id(), "is_deleted": False}, {"status": 1}).sort([("created_at", -1), ("_id", 1)]).limit(200), 200)
        if not candidates:
            return None
        selected = next((row for row in candidates if row.get("status") == ApplicationStatus.SUBMITTED), candidates[0])
        return await self._applications.find_by_id(str(selected["_id"]))

    def _status_bucket(self, current_status: str) -> str:
        if current_status == "rejected":
            return "Rejected"
        if current_status in ("disbursed", "policy_issued"):
            return "Approved"
        return "Under Review"

    async def _resolve_rm_employee_id_for_application(self, application: Application) -> str | None:
        """The one place that decides "who is this Application's Relationship Manager" —
        a Loan/Insurance Case's own assignment once one exists, else the Application's own
        `assigned_to` (kept as a live mirror of the case's, see `Application.assigned_to`'s
        docstring). Read-only — never triggers the Workflow Engine's own lazy
        case-creation (that side effect is deliberately staff-side only, decision 058); a
        submitted Application with no case yet just means no staff member has opened it
        yet. Shared by the portal dashboard's own RM card and the `messaging` module's
        conversation-routing (no second implementation of this lookup)."""
        case = await self._workflows.find_by_application_id(application.require_id())
        return case.assigned_to if case is not None else application.assigned_to

    async def get_relationship_manager_employee_id(self, actor: User) -> str | None:
        """Public entry point for other modules (e.g. `messaging`) that need to resolve
        the calling Customer's current RM without duplicating `_resolve_primary_application`
        + `_resolve_rm_employee_id_for_application`."""
        application = await self._resolve_primary_application(actor)
        if application is None:
            return None
        return await self._resolve_rm_employee_id_for_application(application)

    async def _resolve_relationship_manager(self, employee_id: str | None) -> RelationshipManagerResponse | None:
        if not employee_id:
            return None
        employee: Employee | None = await self._employees.find_by_id(employee_id)
        if employee is None:
            return None
        return RelationshipManagerResponse(id=employee.require_id(), name=employee.display_name, email=employee.email, mobile=employee.mobile)

    async def _own_messages(self, customer: Customer | None, *, limit: int) -> tuple[list[MessageItem], int]:
        # CommunicationHistory.recipient is a mobile number or email address (Module 9C
        # never stores a user_id reference) — matched against the Customer's own
        # denormalized contact fields, the only real link available.
        if customer is None:
            return [], 0
        recipients = [v for v in (customer.mobile, customer.email) if v]
        if not recipients:
            return [], 0
        query: dict[str, Any] = {"is_deleted": False, "recipient": {"$in": recipients}}
        total = await self._db["communication_history"].count_documents(query)
        cursor = self._db["communication_history"].find(query).sort("created_at", -1).limit(limit)
        history_docs = [doc async for doc in cursor]
        queue_ids = [h["queue_item_id"] for h in history_docs if h.get("queue_item_id")]
        queue_docs = (
            await self._db["communication_queue"].find({"_id": {"$in": [to_object_id(q) for q in queue_ids]}}).to_list(length=limit)
            if queue_ids
            else []
        )
        queue_map = {str(q["_id"]): q for q in queue_docs}
        items = []
        for h in history_docs:
            queue = queue_map.get(h.get("queue_item_id", ""))
            items.append(
                MessageItem(
                    channel=h["channel"],
                    template_name=h.get("template_name", ""),
                    subject=queue.get("rendered_subject") if queue else None,
                    body=queue.get("rendered_body", "") if queue else "",
                    status=h["status"],
                    sent_at=h.get("sent_at"),
                    created_at=h["created_at"],
                )
            )
        return items, total

    async def _own_recent_activity(self, actor: User, *, limit: int) -> list[dict[str, Any]]:
        cursor = self._db["audit_logs"].find({"user_id": actor.require_id(), "event_type": {"$in": [
            AuditEvent.APPLICATION_STARTED, AuditEvent.APPLICATION_UPDATED, AuditEvent.APPLICATION_SUBMITTED,
            AuditEvent.DOCUMENT_UPLOADED, AuditEvent.DOCUMENT_REJECTED, AuditEvent.DOCUMENT_VERIFIED,
            AuditEvent.CUSTOMER_REGISTERED, AuditEvent.SECURE_LINK_CLAIMED,
        ]}}).sort("created_at", -1).limit(limit)
        return [
            {"event_type": doc["event_type"], "created_at": doc["created_at"].isoformat() if doc.get("created_at") else None}
            async for doc in cursor
        ]

    async def list_own_messages(self, actor: User, *, limit: int = 50) -> list[MessageItem]:
        customer = await self.get_own_customer(actor)
        items, _ = await self._own_messages(customer, limit=limit)
        return items

    async def get_portal_dashboard(self, actor: User) -> PortalDashboardResponse:
        """The Customer Portal's one landing-page summary call — avoids the home screen
        needing several round-trips just to render (perf requirement). Full detail
        (timeline, document list, full message history) are separate, lazily-fetched
        endpoints, only called once the customer actually opens that screen."""
        application = await self._resolve_primary_application(actor)
        customer = await self.get_own_customer(actor)
        onboarding = customer is None and bool(await self._db.users.find_one({"_id": to_object_id(actor.require_id()), "registration_method": "mobile_pin", "is_mobile_verified": True, "is_deleted": False}))
        recent_messages, recent_message_count = await self._own_messages(customer, limit=5)
        recent_activity = await self._own_recent_activity(actor, limit=5)
        # Counts must not inherit the paginated/list endpoint's 200-row display cap.
        scope = {"user_id": actor.require_id(), "is_deleted": False}
        counts = {"all": await self._db.applications.count_documents(scope),
                  "draft": await self._db.applications.count_documents(scope | {"status": "draft"}),
                  "submitted": await self._db.applications.count_documents(scope | {"status": "submitted"})}

        if application is None:
            return PortalDashboardResponse(
                application_counts=counts,
                application_profile_pending=onboarding,
                has_application=False, recent_messages=recent_messages, recent_message_count=recent_message_count,
                recent_activity=recent_activity,
            )

        from app.features.customer.portal_projection import (
            application_requirements,
            application_state,
            document_state,
        )

        projection, daily_record = await application_state(self._db, application)
        case = await self._workflows.find_by_application_id(application.require_id())
        form_def = await self._form_defs.find_by_id(application.form_definition_id)
        if form_def:
            form_def = await application_requirements(self._db, application, form_def)
        progress_percent = self.compute_progress(form_def, application.form_data) if form_def else 0

        pending_count = 0
        completed_count = 0
        document_groups: list[DocumentGroupPreview] = []
        if form_def is not None:
            uploaded = await self._documents.find_current_for_application(application.require_id())
            visible = [item for item in form_def.required_documents if not item.hidden]
            def accounted(item):
                uploaded_ok, verification = document_state(item, uploaded)
                declared = any(doc.document_type_id == item.document_type_id and doc.document_status == "not_available" for doc in uploaded)
                requested = case and item.document_type_id in case.pending_document_type_ids
                return (uploaded_ok and verification != "rejected") or (declared and not requested)
            completed_count = sum(item.required and accounted(item) for item in visible)
            pending_count = sum(item.required and not accounted(item) for item in visible)

            name_map = await self.resolve_document_type_name_map({rd.document_type_id for rd in form_def.required_documents})
            sections_seen: list[str | None] = []
            grouped: dict[str | None, list[DocumentPreviewItem]] = {}
            for rd in visible:
                uploaded_ok, verification = document_state(rd, uploaded)
                if rd.section not in grouped:
                    grouped[rd.section] = []
                    sections_seen.append(rd.section)
                grouped[rd.section].append(
                    DocumentPreviewItem(
                        document_type_id=rd.document_type_id,
                        document_type_name=name_map.get(rd.document_type_id, ""),
                        note=rd.note,
                        uploaded=uploaded_ok,
                        required=rd.required,
                        verification_status=verification,
                        document_status=next((d.document_status for d in uploaded if d.document_type_id == rd.document_type_id), None),
                    )
                )
            document_groups = [DocumentGroupPreview(section=s, documents=grouped[s]) for s in sections_seen]

        product_name = await self.resolve_product_name(application.product_category, application.product_id)

        # Read-only lookup — never triggers the Workflow Engine's own lazy case-creation
        # (deliberately staff-side only, decision 058); a submitted Application with no
        # case yet just means no staff member has opened it yet.
        rm_employee_id = await self._resolve_rm_employee_id_for_application(application)
        relationship_manager = await self._resolve_relationship_manager(rm_employee_id)

        if case is None:
            is_draft = application.status == ApplicationStatus.DRAFT
            status_label = "Draft" if is_draft else "Submitted"
            current_stage_label = "Application Draft" if is_draft else "Awaiting Review"
            next_action = "Continue your application" if is_draft else "Your application is being reviewed"
        else:
            status_label = self._status_bucket(case.current_status)
            definition = await self._workflow_defs.find_by_case_type_status(case.case_type, case.current_status)
            current_stage_label = definition.label if definition else case.current_status
            next_action = self._CASE_NEXT_ACTION.get(case.current_status, f"Awaiting: {current_stage_label}")

        additional_count = 0
        if case and case.case_type == "loan":
            additional_count = await self._db.loan_case_additional_documents.count_documents({"application_id": application.require_id(), "loan_case_id": case.require_id(), "is_deleted": False, "$or": [{"document_status": {"$ne": "uploaded"}}, {"verification_status": "rejected"}]})
        pending_count += additional_count
        result = PortalDashboardResponse(
            application_counts=counts,
            application_profile_pending=onboarding,
            has_application=True,
            has_lead=bool(application.lead_id),
            application_id=application.require_id(),
            application_code=application.application_code,
            product_name=product_name,
            product_category=application.product_category,
            status_label=status_label,
            current_stage_label=current_stage_label,
            progress_percent=progress_percent,
            next_action=next_action,
            relationship_manager=relationship_manager,
            pending_documents_count=pending_count,
            additional_documents_count=additional_count,
            additional_documents_case_id=case.require_id() if case and additional_count else None,
            completed_documents_count=completed_count,
            document_groups=document_groups,
            recent_message_count=recent_message_count,
            recent_messages=recent_messages,
            recent_activity=recent_activity,
        )
        projection["timeline_entries"] = await self.get_application_timeline(application.require_id(), actor)
        projection.update(status_label=projection["processing_status_label"])
        if pending_count == 0 and case and case.current_status in {"documents_pending", "additional_documents"}:
            projection["next_action"] = "Your application is being processed"
        if projection["processing_status"] == "disbursed":
            projection["next_action"] = "Your loan has been disbursed"
        elif daily_record:
            projection["next_action"] = "Check your application updates and document requests"
        return result.model_copy(update=projection)

    async def get_application_timeline(self, application_id: str, actor: User) -> list[TimelineEntryResponse]:
        """Derives the visual timeline from real data only — Lead (if this application
        came from one), Application (started/submitted), and the matching case's own
        `workflow_definitions` catalog + `application_status_history` transitions. No
        workflow stage is invented; the label/sequence always comes straight from the
        seeded `WorkflowDefinition` rows the Workflow Engine itself already uses."""
        application = await self.get_own_application(application_id, actor)
        entries: list[TimelineEntryResponse] = []

        if application.lead_id:
            lead = await self._leads.find_by_id(application.lead_id)
            if lead is not None:
                entries.append(TimelineEntryResponse(label="Lead Created", state="completed", occurred_at=lead.created_at))
                assigned_entry = await self._build_lead_assigned_entry(application.lead_id)
                if assigned_entry is not None:
                    entries.append(assigned_entry)

        if application.status == ApplicationStatus.DRAFT:
            entries.append(TimelineEntryResponse(label="Application Started", state="current", occurred_at=application.created_at))
            return entries

        entries.append(TimelineEntryResponse(label="Application Started", state="completed", occurred_at=application.created_at))
        entries.append(TimelineEntryResponse(label="Application Submitted", state="completed", occurred_at=application.submitted_at))

        case = await self._workflows.find_by_application_id(application_id)
        if case is None:
            return entries

        from app.features.customer.portal_projection import application_state, daily_status

        projection, daily_record = await application_state(self._db, application)
        if daily_record:
            entries.append(TimelineEntryResponse(label="Document Collection", state="completed", occurred_at=case.created_at))
            history = [item for item in daily_record.get("history", []) if item.get("after", {}).get("status")]
            for index, item in enumerate(history):
                status, label = daily_status(item["after"], at=item.get("at"))
                entries.append(TimelineEntryResponse(label=label, state="rejected" if status == "rejected" else "current" if index == len(history) - 1 and status != "disbursed" else "completed", occurred_at=item.get("at")))
            if history and daily_status(history[-1]["after"], at=history[-1].get("at"))[0] != projection["processing_status"]:
                entries[-1] = entries[-1].model_copy(update={"state": "completed"})
                entries.append(TimelineEntryResponse(label=projection["processing_status_label"], state="current"))
            if not history:
                entries.append(TimelineEntryResponse(label=projection["processing_status_label"], state="current", occurred_at=daily_record.get("updated_at")))
            return entries

        definitions = await self._workflow_defs.find_for_case_type(case.case_type)
        history = await self._status_history.find_for_workflow(case.require_id())
        sorted_history = sorted(history, key=lambda h: h.created_at)
        reached_at = {h.to_status: h.created_at for h in sorted_history}
        changed_by = {h.to_status: h.created_by for h in sorted_history if h.created_by}
        actor_names = await self._resolve_actor_names(set(changed_by.values()))

        for definition in definitions:
            if definition.status == "rejected":
                continue  # only appended below, and only if the case actually ended up there
            if definition.status == case.current_status:
                state = "current"
            elif definition.status in reached_at:
                state = "completed"
            else:
                state = "upcoming"
            entries.append(
                TimelineEntryResponse(
                    label=definition.label, state=state, occurred_at=reached_at.get(definition.status),
                    actor_name=actor_names.get(changed_by.get(definition.status) or ""),
                )
            )

        if case.current_status == "rejected":
            rejected_definition = next((d for d in definitions if d.status == "rejected"), None)
            entries.append(
                TimelineEntryResponse(
                    label=rejected_definition.label if rejected_definition else "Rejected",
                    state="rejected",
                    occurred_at=reached_at.get("rejected"),
                    actor_name=actor_names.get(changed_by.get("rejected") or ""),
                )
            )

        return entries

    async def _build_lead_assigned_entry(self, lead_id: str) -> TimelineEntryResponse | None:
        """Sourced from the originating Lead's own, already-timestamped `ASSIGNED`
        activity (Module 6A) — not a new field/collection, just reused here too."""
        activities = await self._lead_activities.find_for_lead(lead_id)
        assigned = [a for a in activities if a.event_type == LeadActivityType.ASSIGNED and a.metadata and a.metadata.get("employee_id")]
        if not assigned:
            return None
        latest = max(assigned, key=lambda a: a.created_at)
        assignee_id = latest.metadata["employee_id"] if latest.metadata else None
        if not assignee_id:
            return None
        employee = await self._employees.find_by_id(assignee_id)
        if employee is not None:
            assignee_name = employee.display_name
        else:
            # Production bug fix: this activity metadata's "employee_id" can now also be
            # an Owner's own User id (Owner self-assignment — see
            # LeadService._assign) — falls back to the generic "Owner" label, same
            # convention `_resolve_actor_names` would use if it covered this case.
            assignee_user = await self._users.find_by_id(assignee_id)
            if assignee_user is None or assignee_user.role != OWNER:
                return None
            assignee_name = "Owner"
        return TimelineEntryResponse(label=f"Assigned to {assignee_name}", state="completed", occurred_at=latest.created_at)

    async def _resolve_actor_names(self, user_ids: set[str]) -> dict[str, str]:
        user_ids.discard("")
        if not user_ids:
            return {}
        employees = await self._employees.find_many({}, limit=500)
        return {e.user_id: e.display_name for e in employees if e.user_id in user_ids}

    async def raise_support_request(self, payload: RaiseSupportRequestRequest, actor: User, *, ticket_id: str | None = None) -> SupportRequestResponse:
        """"Support" stays the lightweight model the brief asks for — no new ticketing
        module. Reuses `RemindersService.create_task` verbatim (which already notifies
        the assignee) when a Relationship Manager is assigned. `Task.assigned_to` is
        structurally a real Employee reference and Owner has no Employee record, so when
        no RM is assigned yet, every Owner is notified directly instead of forcing a
        fake assignment — the same "notify every Owner" mechanism Module 6D's own task
        escalation ladder already established, not a new one."""
        application = await self._resolve_primary_application(actor)
        employee_id: str | None = None
        if application is not None:
            case = await self._workflows.find_by_application_id(application.require_id())
            employee_id = (case.assigned_to if case is not None else None) or application.assigned_to

        if employee_id is not None:
            await self._reminders.create_task(
                CreateTaskRequest(
                    title=f"Support request: {payload.subject}", description=payload.message,
                    assigned_to=employee_id, due_at=utc_now() + timedelta(days=1),
                    related_entity_type="support_ticket" if ticket_id else None, related_entity_id=ticket_id,
                ),
                actor,
            )
            return SupportRequestResponse(created_task=True)

        customer = await self.get_own_customer(actor)
        owners = await self._db["users"].find({"role": OWNER, "is_deleted": False}).to_list(length=50)
        for owner_doc in owners:
            await self._reminders.create_notification(
                recipient_user_id=str(owner_doc["_id"]), notification_type=NotificationType.SUPPORT_REQUEST_RAISED,
                title=f"Support request: {payload.subject}", message=payload.message,
                entity_type="support_ticket" if ticket_id else "customer", entity_id=ticket_id or (customer.require_id() if customer else None),
            )
        return SupportRequestResponse(created_task=False)
