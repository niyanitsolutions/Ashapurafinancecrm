"""Module 7 — Referral Partner Portal business logic.

Owner account creation reuses the shared User identity and password policy.
Legacy lead creation is retired. Historical lead editing still uses the existing
LeadService without changing its Employee workflow. New referrals use canonical
Customer/Application services through PartnerPortalService.
"""

from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from redis.asyncio import Redis

from app.constants.roles import OWNER
from app.constants.roles import REFERRAL_PARTNER as REFERRAL_PARTNER_ROLE
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.auth.models import ACCOUNT_STATUS_ACTIVE, User
from app.features.auth.repository import UserRepository
from app.features.customer.repository import ApplicationRepository
from app.features.leads.models import Lead
from app.features.leads.repository import LeadRepository
from app.features.leads.schemas import UpdateLeadRequest
from app.features.leads.service import LeadService
from app.features.referral_partner_management.constants import (
    ApprovalStatus,
    AuditEvent,
    CalculationType,
    CommissionEntryStatus,
    ExternalLeadStatus,
    TriggerEvent,
)
from app.features.referral_partner_management.mappers import referral_lead_to_response
from app.features.referral_partner_management.models import (
    CommissionEntry,
    CommissionRule,
    ReferralLead,
    ReferralPartner,
)
from app.features.referral_partner_management.repository import (
    CommissionEntryRepository,
    CommissionRuleRepository,
    ReferralLeadRepository,
    ReferralPartnerRepository,
)
from app.features.referral_partner_management.schemas import (
    AddReferralLeadRequest,
    CreateCommissionRuleRequest,
    CreateReferralPartnerRequest,
    ReferralDashboardResponse,
    SettleCommissionEntryRequest,
    UpdateCommissionRuleRequest,
    UpdateReferralLeadRequest,
)
from app.features.system_settings.models import InsuranceProduct, LoanProduct
from app.features.system_settings.repository import (
    InsuranceProductRepository,
    LeadSourceRepository,
    LoanProductRepository,
)
from app.features.workflow_engine.constants import CaseType, InsuranceStatus, LoanStatus
from app.features.workflow_engine.repository import ApplicationWorkflowRepository
from app.security.password import hash_password
from app.shared.audit_log import AuditLog, write_audit_log
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id
from app.utils.id_generator import IdPrefix, generate_id


class ReferralPartnerManagementService:
    def __init__(self, db: AsyncIOMotorDatabase[Any], redis: Redis | None = None) -> None:
        # Retain the optional argument for existing HTTP/worker callers. Account
        # creation no longer issues OTP invitations or needs Redis.
        self._db = db
        self._redis = redis
        self._partners = ReferralPartnerRepository(db)
        self._referral_leads = ReferralLeadRepository(db)
        self._rules = CommissionRuleRepository(db)
        self._entries = CommissionEntryRepository(db)
        self._users = UserRepository(db)
        self._leads = LeadRepository(db)
        self._applications = ApplicationRepository(db)
        self._workflows = ApplicationWorkflowRepository(db)
        self._lead_sources = LeadSourceRepository(db)
        self._loan_products = LoanProductRepository(db)
        self._insurance_products = InsuranceProductRepository(db)
        self._lead_service = LeadService(db)

    # ================================================================== Owner: partner lifecycle

    async def create_partner(self, payload: CreateReferralPartnerRequest, actor: User) -> ReferralPartner:
        if actor.role != OWNER or actor.status != ACCOUNT_STATUS_ACTIVE:
            raise ForbiddenError("Only an active Owner can create Partner accounts.")
        await self._users.require_available_mobile(payload.mobile)
        user = User(
            mobile=payload.mobile, role=REFERRAL_PARTNER_ROLE,
            status=ACCOUNT_STATUS_ACTIVE, password_hash=hash_password(payload.initial_password),
            must_change_password=payload.temporary_password, created_by=actor.require_id(),
        )
        # Business-code gaps on rollback are safe; the code counter is not identity.
        partner_code = await generate_id(self._db, IdPrefix.REFERRAL_PARTNER)
        for attempt in range(3):
            try:
                async with await self._db.client.start_session() as session, session.start_transaction():
                    await self._users.require_available_mobile(payload.mobile, session=session)
                    result = await self._db["users"].insert_one(
                        user.model_dump(by_alias=True, exclude={"id"}), session=session,
                    )
                    partner = ReferralPartner(
                        partner_code=partner_code, user_id=str(result.inserted_id),
                        full_name=payload.full_name, mobile=payload.mobile, email=payload.email,
                        business_name=payload.business_name, created_by=actor.require_id(),
                    )
                    result = await self._db["referral_partners"].insert_one(
                        partner.model_dump(by_alias=True, exclude={"id"}), session=session,
                    )
                    partner.id = str(result.inserted_id)
                    audit = AuditLog(
                        event_type=AuditEvent.PARTNER_CREATED, user_id=actor.require_id(),
                        metadata={"partner_id": partner.require_id(), "temporary_password": payload.temporary_password},
                    )
                    await self._db["audit_logs"].insert_one(
                        audit.model_dump(by_alias=True, exclude={"id"}), session=session,
                    )
                    from app.features.referral_partner_management.kyc import notify

                    await notify(self._db, session, partner.user_id, "Partner account created", "Log in using the credentials supplied privately by your Owner. Complete KYC before referral activity. Temporary credentials require a password change.", partner.require_id())
            except DuplicateKeyError as exc:
                raise ConflictError("This mobile belongs to an existing identity. Owner review is required.") from exc
            except PyMongoError as exc:
                if not exc.has_error_label("TransientTransactionError"):
                    raise
                if attempt == 2:
                    raise ConflictError("Partner account creation conflicted with another request. Reload before retrying; no duplicate identity was created.") from exc
                continue
            break
        return partner

    async def approve_partner(self, partner_id: str, actor: User) -> ReferralPartner:
        partner = await self.get_partner(partner_id)
        if partner.approval_status == ApprovalStatus.ACTIVE:
            raise ValidationError("This Referral Partner is already active.")
        async with await self._db.client.start_session() as session, session.start_transaction():
            state = await self._db.partner_kyc.find_one({"partner_id": partner_id}, session=session)
            state = (state or {}).get("approved_baseline") or state
            if partner.kyc_status != "approved" or not state or state.get("status") != "approved":
                raise ValidationError("Complete KYC approval before activating this Partner.")
            from app.utils.datetime import ensure_utc

            if state.get("retention_until") and ensure_utc(state["retention_until"]) <= utc_now():
                raise ValidationError("Expired KYC must be renewed before activation.")
            updated = await self._db.referral_partners.find_one_and_update(
                {"_id": to_object_id(partner_id), "version": partner.version, "is_deleted": False, "kyc_status": "approved"},
                {"$set": {"approval_status": ApprovalStatus.ACTIVE, "approved_at": utc_now(), "approved_by": actor.require_id(), "updated_at": utc_now(), "updated_by": actor.require_id()}, "$inc": {"version": 1}},
                return_document=ReturnDocument.AFTER, session=session,
            )
            if updated is None:
                raise ConflictError("Partner state changed. Reload before activation.")
            audit = AuditLog(event_type=AuditEvent.PARTNER_APPROVED, user_id=actor.require_id(), metadata={"partner_id": partner_id})
            await self._db.audit_logs.insert_one(audit.model_dump(by_alias=True, exclude={"id"}), session=session)
            from app.features.referral_partner_management.kyc import notify

            await notify(self._db, session, partner.user_id, "Partner account activated", "Your KYC-approved account is active. Current agreements and product eligibility still apply.", partner_id)
        return ReferralPartner.model_validate(updated)

    async def deactivate_partner(self, partner_id: str, actor: User) -> ReferralPartner:
        partner = await self.get_partner(partner_id)
        async with await self._db.client.start_session() as session, session.start_transaction():
            updated = await self._db.referral_partners.find_one_and_update(
                {"_id": to_object_id(partner_id), "version": partner.version, "is_deleted": False},
                {"$set": {"approval_status": ApprovalStatus.DEACTIVATED, "updated_at": utc_now(), "updated_by": actor.require_id()}, "$inc": {"version": 1}},
                return_document=ReturnDocument.AFTER, session=session,
            )
            if updated is None:
                raise ConflictError("Partner state changed. Reload before suspension.")
            audit = AuditLog(event_type=AuditEvent.PARTNER_DEACTIVATED, user_id=actor.require_id(), metadata={"partner_id": partner_id})
            await self._db.audit_logs.insert_one(audit.model_dump(by_alias=True, exclude={"id"}), session=session)
            from app.features.referral_partner_management.kyc import notify

            await notify(self._db, session, partner.user_id, "Partner account suspended", "New referrals, links and submissions are unavailable. Historical records are preserved; contact your Owner for review.", partner_id)
        return ReferralPartner.model_validate(updated)

    async def list_partners(
        self, *, search: str | None, approval_status: str | None, skip: int, limit: int, sort: list[tuple[str, int]] | None
    ) -> tuple[list[ReferralPartner], int]:
        return await self._partners.search_and_filter(search=search, approval_status=approval_status, skip=skip, limit=limit, sort=sort)

    async def get_partner(self, partner_id: str) -> ReferralPartner:
        partner = await self._partners.find_by_id(partner_id)
        if partner is None:
            raise NotFoundError("Referral Partner not found.")
        return partner

    # ================================================================== Referral Partner: self-service

    async def get_own_partner(self, actor: User) -> ReferralPartner:
        partner = await self._partners.find_by_user_id(actor.require_id())
        if partner is None:
            raise NotFoundError("Referral Partner profile not found.")
        return partner

    async def _require_active_partner(self, actor: User) -> ReferralPartner:
        partner = await self.get_own_partner(actor)
        if actor.role != REFERRAL_PARTNER_ROLE or actor.status != ACCOUNT_STATUS_ACTIVE or partner.approval_status != ApprovalStatus.ACTIVE:
            raise ForbiddenError("Customer referrals require approved KYC and an active Partner account. Contact the administrator for assistance.")
        state = await self._db.partner_kyc.find_one({"partner_id": partner.require_id()})
        state = (state or {}).get("approved_baseline") or state
        if partner.kyc_status != "approved" or not state or state.get("status") != "approved":
            raise ForbiddenError("Approved KYC is required before referral activity.")
        from app.utils.datetime import ensure_utc

        if state.get("retention_until") and ensure_utc(state["retention_until"]) <= utc_now():
            raise ForbiddenError("KYC retention has expired. Submit new KYC before referral activity.")
        from app.features.referral_partner_management.kyc import PartnerKycService

        terms = await PartnerKycService(self._db).terms(actor)
        if set(terms["agreement_ids"]) != set(terms["accepted_agreement_ids"]):
            raise ForbiddenError("Accept the current Partner agreements before referral activity.")
        return partner

    async def list_products(self, category: str) -> list[LoanProduct] | list[InsuranceProduct]:
        """Read-only product picker for the Referral Partner's own Add Lead form — a
        Referral Partner has no `system_settings` permission grant (see
        PermissionEngine.has_permission, Owner/Employee only), so this is a dedicated,
        self-service-scoped read rather than reusing the staff `/loan-products` /
        `/insurance-products` endpoints directly."""
        if category not in ("loan", "insurance"):
            raise ValidationError("category must be 'loan' or 'insurance'.")
        repo = self._loan_products if category == "loan" else self._insurance_products
        return await repo.find_many({}, limit=200)

    async def add_lead(self, payload: AddReferralLeadRequest, actor: User) -> tuple[Lead, ReferralLead]:
        await self._require_active_partner(actor)
        raise ForbiddenError("Immediate Partner lead creation has been retired. Use Add Customer and the explicit Partner review workflow.")

    async def update_own_lead(self, lead_id: str, payload: UpdateReferralLeadRequest, actor: User) -> Lead:
        partner = await self._require_active_partner(actor)
        mapping = await self._referral_leads.find_by_lead_id(lead_id)
        if mapping is None or mapping.partner_id != partner.require_id():
            raise NotFoundError("Lead not found.")
        lead = await self._leads.find_by_id(lead_id)
        if lead is None:
            raise NotFoundError("Lead not found.")
        _status, editable = await self.external_status_and_editable(lead)
        if not editable:
            raise ForbiddenError("This lead can no longer be edited — processing has already started.")
        return await self._lead_service.update_lead(
            lead_id, UpdateLeadRequest(full_name=payload.full_name, mobile=payload.mobile, email=payload.email, remarks=payload.remarks), actor,
            skip_ownership_check=True,  # already authorized above via the partner-lead mapping + editable-window check
        )

    async def list_own_leads(self, actor: User, *, skip: int, limit: int) -> tuple[list[tuple[Lead, str, bool]], int]:
        partner = await self.get_own_partner(actor)
        mappings, total = await self._referral_leads.find_for_partner(partner.require_id(), skip=skip, limit=limit)
        results: list[tuple[Lead, str, bool]] = []
        for mapping in mappings:
            lead = await self._leads.find_by_id(mapping.lead_id)
            if lead is None:
                continue
            status, editable = await self.external_status_and_editable(lead)
            results.append((lead, status, editable))
        return results, total

    async def get_own_dashboard(self, actor: User) -> ReferralDashboardResponse:
        partner = await self.get_own_partner(actor)
        all_mappings = await self._referral_leads.find_all_for_partner(partner.require_id())

        total_leads = 0
        approved_leads = 0
        rejected_leads = 0
        recent: list[tuple[Lead, str, bool]] = []
        for mapping in sorted(all_mappings, key=lambda m: m.created_at, reverse=True):
            lead = await self._leads.find_by_id(mapping.lead_id)
            if lead is None:
                continue
            total_leads += 1
            status, editable = await self.external_status_and_editable(lead)
            if status == ExternalLeadStatus.APPROVED:
                approved_leads += 1
            elif status == ExternalLeadStatus.REJECTED:
                rejected_leads += 1
            if len(recent) < 5:
                recent.append((lead, status, editable))

        commission = await self._entries.summary_for_partner(partner.require_id())

        return ReferralDashboardResponse(
            total_leads=total_leads, approved_leads=approved_leads, rejected_leads=rejected_leads,
            commission_pending=commission["pending"], commission_approved=commission["approved"],
            commission_paid=commission["paid"], commission_balance=commission["balance"],
            recent_leads=[referral_lead_to_response(lead, status, editable) for lead, status, editable in recent],
        )

    async def list_own_commission_entries(self, actor: User, *, status: str | None, skip: int, limit: int) -> tuple[list[CommissionEntry], int]:
        partner = await self.get_own_partner(actor)
        from app.features.referral_partner_management.finance import PartnerFinance

        query = {"partner_id": partner.require_id(), "is_deleted": False}
        if status:
            query["status"] = status
        entries = []
        async for row in self._db.commission_entries.find(query).sort([("created_at", -1), ("_id", -1)]):
            if await PartnerFinance(self._db).ledger_application(row):
                entries.append(CommissionEntry.model_validate(row))
        return entries[skip:skip + limit], len(entries)

    # ================================================================== external status mapping

    async def external_status_and_editable(self, lead: Lead) -> tuple[str, bool]:
        """Never exposes an internal Lead/Application/Case status — only these four
        buckets. 'Processing started' (the edit cutoff) is 'an Employee has been
        assigned to this Lead OR an Application already exists for it' — not
        `Lead.status`, which never changes away from 'new' at this stage (Module 6A) and
        so can't signal anything on its own. See docs/decisions/DECISIONS.md."""
        applications = await self._applications.find_many({"lead_id": lead.require_id()}, limit=1)
        application = applications[0] if applications else None
        processing_started = lead.assigned_to is not None or application is not None

        if not processing_started:
            return ExternalLeadStatus.SUBMITTED, True

        if application is not None:
            case = await self._workflows.find_by_application_id(application.require_id())
            if case is not None:
                if case.case_type == CaseType.LOAN and case.current_status == LoanStatus.REJECTED:
                    return ExternalLeadStatus.REJECTED, False
                if case.case_type == CaseType.INSURANCE and case.current_status == InsuranceStatus.REJECTED:
                    return ExternalLeadStatus.REJECTED, False
                if case.case_type == CaseType.LOAN and case.current_status == LoanStatus.DISBURSED:
                    return ExternalLeadStatus.APPROVED, False
                if case.case_type == CaseType.INSURANCE and case.current_status == InsuranceStatus.POLICY_ISSUED:
                    return ExternalLeadStatus.APPROVED, False

        return ExternalLeadStatus.IN_PROGRESS, False

    # ================================================================== Owner: commission rules

    async def create_commission_rule(self, payload: CreateCommissionRuleRequest, actor: User) -> CommissionRule:
        rule = CommissionRule(**payload.model_dump(), created_by=actor.require_id())
        rule_id = await self._rules.insert(rule)
        await write_audit_log(self._db, event_type=AuditEvent.COMMISSION_RULE_CREATED, user_id=actor.require_id(), metadata={"rule_id": rule_id})
        found = await self._rules.find_by_id(rule_id)
        assert found is not None
        return found

    async def list_commission_rules(self) -> list[CommissionRule]:
        return await self._rules.find_many({}, limit=200, sort=[("created_at", 1)])

    async def get_commission_rule(self, rule_id: str) -> CommissionRule:
        rule = await self._rules.find_by_id(rule_id)
        if rule is None:
            raise NotFoundError("Commission rule not found.")
        return rule

    async def update_commission_rule(self, rule_id: str, payload: UpdateCommissionRuleRequest, actor: User) -> CommissionRule:
        if (await self.get_commission_rule(rule_id)).portal_rule or await self._db.commission_entries.find_one({"portal_ledger": True, "postings.rule_id": rule_id}):
            raise ValidationError("Published event-based rule versions are immutable. Publish a prospective replacement.")
        updates = payload.model_dump(exclude_unset=True)
        updated = await self._rules.update(rule_id, updates, updated_by=actor.require_id()) if updates else await self._rules.find_by_id(rule_id)
        if updated is None:
            raise NotFoundError("Commission rule not found.")
        await write_audit_log(self._db, event_type=AuditEvent.COMMISSION_RULE_UPDATED, user_id=actor.require_id(), metadata={"rule_id": rule_id})
        return updated

    async def set_commission_rule_active(self, rule_id: str, *, active: bool, actor: User) -> CommissionRule:
        if (await self.get_commission_rule(rule_id)).portal_rule or await self._db.commission_entries.find_one({"portal_ledger": True, "postings.rule_id": rule_id}):
            raise ValidationError("Published event-based rule versions are immutable. Publish a prospective replacement.")
        updated = await self._rules.update(rule_id, {"status": "active" if active else "inactive"}, updated_by=actor.require_id())
        if updated is None:
            raise NotFoundError("Commission rule not found.")
        return updated

    # ================================================================== Owner: commission ledger

    async def list_commission_entries(
        self, *, partner_id: str | None, status: str | None, skip: int, limit: int
    ) -> tuple[list[CommissionEntry], int]:
        return await self._entries.search_and_filter(partner_id=partner_id, status=status, skip=skip, limit=limit, sort=[("created_at", -1)])

    async def resolve_partner_names(self, entries: list[CommissionEntry]) -> dict[str, str]:
        partner_ids = {e.partner_id for e in entries}
        if not partner_ids:
            return {}
        partners = await self._partners.find_many({}, limit=1000)
        return {p.require_id(): p.full_name for p in partners if p.require_id() in partner_ids}

    async def approve_commission_entry(self, entry_id: str, actor: User) -> CommissionEntry:
        entry = await self._get_entry(entry_id)
        if entry.portal_ledger:
            raise ValidationError("Use the event-based ledger approval workflow for this commission.")
        if entry.status != CommissionEntryStatus.PENDING:
            raise ValidationError("Only a pending commission entry can be approved.")
        updated = await self._entries.update(
            entry_id, {"status": CommissionEntryStatus.APPROVED, "approved_at": utc_now(), "approved_by": actor.require_id()}, updated_by=actor.require_id()
        )
        assert updated is not None
        await write_audit_log(self._db, event_type=AuditEvent.COMMISSION_ENTRY_APPROVED, user_id=actor.require_id(), metadata={"entry_id": entry_id})
        return updated

    async def settle_commission_entry(self, entry_id: str, payload: SettleCommissionEntryRequest, actor: User) -> CommissionEntry:
        entry = await self._get_entry(entry_id)
        if entry.portal_ledger:
            raise ValidationError("Use confirmed partial payments in the event-based ledger for this commission.")
        if entry.status != CommissionEntryStatus.APPROVED:
            raise ValidationError("Only an approved commission entry can be settled/paid.")
        updated = await self._entries.update(
            entry_id,
            {"status": CommissionEntryStatus.PAID, "paid_at": utc_now(), "paid_by": actor.require_id(), "payment_reference": payload.payment_reference},
            updated_by=actor.require_id(),
        )
        assert updated is not None
        await write_audit_log(self._db, event_type=AuditEvent.COMMISSION_ENTRY_PAID, user_id=actor.require_id(), metadata={"entry_id": entry_id})
        return updated

    async def _get_entry(self, entry_id: str) -> CommissionEntry:
        entry = await self._entries.find_by_id(entry_id)
        if entry is None:
            raise NotFoundError("Commission entry not found.")
        return entry

    # ================================================================== commission entry creation (worker-driven)

    async def create_commission_entry_if_applicable(self, case: Any) -> CommissionEntry | None:
        """Called only by `app/worker/tasks/referral_partner.py:check_commission_triggers`
        for a case that has just reached a terminal "success" status. Computes the
        commission amount once, from whichever rule applies right now, and stores that
        snapshot — a later edit to `CommissionRule` never changes an already-created
        entry (docs/decisions/DECISIONS.md)."""
        application = await self._applications.find_by_id(case.application_id)
        if application is None or application.lead_id is None:
            return None
        mapping = await self._referral_leads.find_by_lead_id(application.lead_id)
        if mapping is None:
            return None  # not a referral-sourced lead — nothing to do
        if case.case_type == CaseType.LOAN:
            from app.features.referral_partner_management.finance import PartnerFinance

            # Confirmed-event loans belong exclusively to the existing event ledger.
            if case.loan_details and case.loan_details.partner_disbursements:
                return None
            trusted = await PartnerFinance(self._db).referral_attribution(application)
            if not trusted or trusted["partner_id"] != mapping.partner_id:
                return None
        if await self._entries.find_existing_for_case(case.require_id()):
            return None  # already created for this case

        trigger, base_amount = self._trigger_and_base_amount(case)
        if trigger is None or base_amount is None:
            return None

        candidates = await self._rules.find_candidates(product_category=case.product_category, partner_id=mapping.partner_id)
        rule = self._pick_rule(candidates, trigger_event=trigger)
        if rule is None:
            return None  # Owner hasn't configured an applicable Commission Rule yet

        commission_amount = base_amount * (rule.rate_or_amount / 100) if rule.calculation_type == CalculationType.PERCENTAGE else rule.rate_or_amount

        entry = CommissionEntry(
            partner_id=mapping.partner_id, lead_id=mapping.lead_id, case_type=case.case_type, case_id=case.require_id(),
            rule_id=rule.require_id(), calculation_type=rule.calculation_type, rate_or_amount=rule.rate_or_amount,
            base_amount=base_amount, commission_amount=commission_amount,
        )
        entry_id = await self._entries.insert(entry)
        await write_audit_log(
            self._db, event_type=AuditEvent.COMMISSION_ENTRY_CREATED, user_id=mapping.partner_id,
            metadata={"entry_id": entry_id, "case_id": case.require_id(), "commission_amount": commission_amount},
        )
        found = await self._entries.find_by_id(entry_id)
        assert found is not None
        return found

    @staticmethod
    def _trigger_and_base_amount(case: Any) -> tuple[str | None, float | None]:
        if case.case_type == CaseType.LOAN and case.current_status == LoanStatus.DISBURSED and case.loan_details is not None:
            return TriggerEvent.LOAN_DISBURSED, case.loan_details.disbursed_amount
        if case.case_type == CaseType.INSURANCE and case.current_status == InsuranceStatus.POLICY_ISSUED and case.insurance_details is not None:
            return TriggerEvent.INSURANCE_POLICY_ISSUED, case.insurance_details.premium_amount
        return None, None

    @staticmethod
    def _pick_rule(candidates: list[CommissionRule], *, trigger_event: str) -> CommissionRule | None:
        matching = [r for r in candidates if r.trigger_event == trigger_event]
        if not matching:
            return None
        # Most specific first: partner-specific + product-specific, then partner-specific
        # + all-products, then default + product-specific, then default + all-products.
        matching.sort(key=lambda r: (r.partner_id is None, r.product_category is None))
        return matching[0]
