"""Event postings in the existing commission ledger; amounts are integer paise.

The case_id unique index stays intact. Immutable postings and decisions are
embedded in that case's ledger; mutable balance fields are only projections.
This module must be called inside the disbursement transaction for earnings.
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID, uuid4

from bson import ObjectId
from pydantic import BaseModel, Field, model_validator

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.referral_partner_management.kyc import audit, notify, public_row
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.utils.datetime import ensure_utc, utc_now
from app.utils.helpers import to_object_id


def minor(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) > Decimal(1000000000000):
            raise ValueError()
        return int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (ValueError, ArithmeticError) as exc:
        raise ValidationError("Enter a finite monetary amount within the supported limit.") from exc


class FinancialRule(BaseModel):
    request_key: UUID
    label: str = Field(min_length=1, max_length=200)
    partner_id: str | None = None
    product_id: str | None = None
    calculation_type: Literal["percentage", "flat"] = "percentage"
    rate_or_amount: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    fixed_contract_approved: bool = False
    effective_from: datetime
    effective_until: datetime | None = None
    minimum_amount: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=2)
    maximum_amount: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=2)
    terms: str = Field(min_length=3, max_length=4000)
    status: Literal["active", "inactive"] = "active"
    supersedes_id: str | None = None

    @model_validator(mode="after")
    def check_contract(self):
        if self.effective_from.tzinfo is None or (self.effective_until and self.effective_until.tzinfo is None):
            raise ValueError("Effective dates require a timezone.")
        if self.effective_until and self.effective_until <= self.effective_from:
            raise ValueError("Effective Until must follow Effective From.")
        if self.calculation_type == "percentage" and self.rate_or_amount > 100:
            raise ValueError("Percentage must not exceed 100.")
        if self.calculation_type == "flat" and not self.fixed_contract_approved:
            raise ValueError("A fixed commission requires explicit contract approval.")
        if self.minimum_amount is not None and self.maximum_amount is not None and self.minimum_amount > self.maximum_amount:
            raise ValueError("Minimum commission exceeds maximum.")
        return self


class LedgerAction(BaseModel):
    request_key: UUID
    version: int = Field(ge=1)
    action: Literal["approve", "hold", "release_hold", "adjust"]
    amount: Decimal | None = Field(default=None, max_digits=16, decimal_places=2)
    reason: str = Field(min_length=3, max_length=1000)
    posting_id: str | None = None
    correction_reference: str | None = Field(default=None, max_length=200)


class PaymentDetails(BaseModel):
    request_key: UUID
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    payment_date: datetime
    method: Literal["bank_transfer", "upi", "cheque", "other"]
    reference: str = Field(min_length=3, max_length=200)
    confirmed: Literal[True]
    remarks: str = Field(default="", max_length=1000)


class RecordPayout(PaymentDetails):
    version: int = Field(ge=1)


class PaymentAllocation(BaseModel):
    entry_id: str
    version: int = Field(ge=1)
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)


class BatchPayout(PaymentDetails):
    allocations: list[PaymentAllocation] = Field(min_length=1, max_length=100)


class Tranche(BaseModel):
    request_key: UUID
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    reference: str = Field(min_length=3, max_length=200)


class PartnerFinance:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def owner(actor):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can authorize Partner financial operations.")

    async def publish_rule(self, payload: FinancialRule, actor):
        self.owner(actor)
        import hashlib
        import json

        fingerprint = hashlib.sha256(json.dumps(payload.model_dump(mode="json", exclude={"request_key"}), sort_keys=True).encode()).hexdigest()
        async with await self.db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(self.db, session)
            await db.partner_financial_fences.update_one({"_id": "rules"}, {"$inc": {"revision": 1}}, upsert=True)
            existing = await db.commission_rules.find_one({"portal_rule": True, "request_key": str(payload.request_key)})
            if existing:
                if existing.get("request_fingerprint") != fingerprint:
                    raise ConflictError("This rule request key already has different terms.")
                return public_row(existing)
            if payload.partner_id and not await db.referral_partners.find_one({"_id": to_object_id(payload.partner_id), "is_deleted": False}):
                raise ValidationError("Partner is unavailable.")
            if payload.product_id and not await db.loan_products.find_one({"_id": to_object_id(payload.product_id), "is_deleted": False}):
                raise ValidationError("Loan product is unavailable.")
            start = ensure_utc(payload.effective_from)
            # Existing versions may already have been used. They are never edited;
            # supersession is a separate append-only interval boundary.
            previous = None
            if payload.supersedes_id:
                previous = await db.commission_rules.find_one({"_id": to_object_id(payload.supersedes_id), "portal_rule": True, "partner_id": payload.partner_id, "product_id": payload.product_id})
                if not previous or start <= ensure_utc(previous["effective_from"]):
                    raise ValidationError("A replacement must follow a matching existing version.")
                if start < utc_now():
                    raise ValidationError("Rule replacements must apply prospectively.")
                if await db.partner_rule_supersessions.find_one({"rule_id": payload.supersedes_id}):
                    raise ConflictError("This rule version already has a replacement.")
                await db.partner_rule_supersessions.insert_one({"rule_id": payload.supersedes_id, "ends_at": start, "created_at": utc_now(), "created_by": actor.require_id()})
            if payload.status == "active":
                candidates = await db.commission_rules.find({"portal_rule": True, "status": "active", "partner_id": payload.partner_id, "product_id": payload.product_id, "is_deleted": False}).to_list(None)
                for row in candidates:
                    boundary = await db.partner_rule_supersessions.find_one({"rule_id": str(row["_id"])})
                    end = min([ensure_utc(v) for v in (row.get("effective_until"), boundary.get("ends_at") if boundary else None) if v], default=None)
                    if (end is None or start < end) and (payload.effective_until is None or ensure_utc(row["effective_from"]) < ensure_utc(payload.effective_until)):
                        raise ConflictError("An active rule overlaps this Partner/product effective period.")
            data = payload.model_dump(mode="json", exclude={"request_key"})
            row = {**data, "_id": ObjectId(), "request_key": str(payload.request_key), "request_fingerprint": fingerprint, "portal_rule": True,
                   "effective_from": start, "effective_until": payload.effective_until,
                   "product_category": "loan", "trigger_event": "loan_disbursed", "calculation_base": "actual_eligible_disbursed",
                   "rate_or_amount": str(payload.rate_or_amount), "rule_version": previous.get("rule_version", 1) + 1 if previous else 1,
                   "created_at": utc_now(), "updated_at": utc_now(), "created_by": actor.require_id(), "is_deleted": False, "version": 1}
            await db.commission_rules.insert_one(row)
            await audit(db, session, actor, "partner_financial_rule_published", rule_id=str(row["_id"]), previous_id=payload.supersedes_id)
        return public_row(row)

    async def matching_rule(self, partner_id, product_id, at):
        rows = await self.db.commission_rules.find({"portal_rule": True, "status": "active", "is_deleted": False, "partner_id": {"$in": [partner_id, None]}, "product_id": {"$in": [product_id, None]}, "effective_from": {"$lte": at}}).to_list(None)
        boundaries = {item["rule_id"]: ensure_utc(item["ends_at"]) async for item in self.db.partner_rule_supersessions.find({"rule_id": {"$in": [str(row["_id"]) for row in rows]}})}
        valid = [row for row in rows if (not row.get("effective_until") or ensure_utc(row["effective_until"]) > at) and (str(row["_id"]) not in boundaries or boundaries[str(row["_id"])] > at)]
        valid.sort(key=lambda row: (row["partner_id"] is None, row["product_id"] is None))
        if not valid:
            return None
        rank = (valid[0]["partner_id"] is None, valid[0]["product_id"] is None)
        if sum((row["partner_id"] is None, row["product_id"] is None) == rank for row in valid) > 1:
            return None  # corrupt/conflicting configuration is an exception, never arbitrary money
        return valid[0]

    async def post_disbursement(self, case, application, event, actor):
        """Requires a bound transaction and a confirmed event on this Loan Case."""
        if not isinstance(self.db, PartnerSessionDB):
            raise TypeError("Commission posting requires the disbursement transaction.")
        attribution = application.partner_attribution
        if not attribution or (not attribution.get("released_at") and attribution.get("origin") != "legacy_lead"):
            return
        if not any(item["event_id"] == event["event_id"] for item in case.loan_details.partner_disbursements):
            raise ValidationError("The confirmed disbursement event is missing from the Loan Case.")
        if event["amount_minor"] <= 0:
            raise ValidationError("Eligible disbursement must be positive.")
        db = self.db
        session = db.session
        existing = await db.commission_entries.find_one({"case_id": case.require_id(), "is_deleted": False})
        if existing and any(item["event_id"] == event["event_id"] for item in existing.get("postings", [])):
            return
        rule = await self.matching_rule(attribution["partner_id"], application.product_id, ensure_utc(event["confirmed_at"]))
        if not rule and attribution["origin"] == "legacy_lead":
            # Preserve an existing referral's active contract without using
            # category-wide legacy rates for newly-created Portal referrals.
            legacy = await db.commission_rules.find({"portal_rule": {"$ne": True}, "status": "active", "is_deleted": False,
                "partner_id": {"$in": [attribution["partner_id"], None]}, "product_category": {"$in": ["loan", None]},
                "trigger_event": "loan_disbursed", "created_at": {"$lte": event["confirmed_at"]}}).to_list(None)
            legacy.sort(key=lambda item: (item.get("partner_id") is None, item.get("product_category") is None))
            if legacy:
                rank = (legacy[0].get("partner_id") is None, legacy[0].get("product_category") is None)
                unambiguous = sum((item.get("partner_id") is None, item.get("product_category") is None) == rank for item in legacy) == 1
                contract = legacy[0]
                legacy_rate = Decimal(str(contract["rate_or_amount"]))
                valid_rate = legacy_rate.is_finite() and legacy_rate > 0 and (legacy_rate <= 100 if contract["calculation_type"] == "percentage" else legacy_rate <= 1000000000000)
                if unambiguous and valid_rate and (contract["calculation_type"] == "percentage" or contract.get("fixed_contract_approved") is True):
                    rule = {**contract, "rate_or_amount": str(contract["rate_or_amount"]), "rule_version": contract.get("version", 1)}
        if not rule or (existing and not existing.get("portal_ledger")) or (existing and existing["partner_id"] != attribution["partner_id"]):
            exception = {"_id": event["event_id"], "kind": "commission_rule_or_attribution", "case_id": case.require_id(), "application_id": application.require_id(), "partner_id": attribution["partner_id"], "event_id": event["event_id"], "status": "open", "created_at": utc_now(), "is_deleted": False}
            result = await db.partner_exceptions.update_one({"_id": event["event_id"]}, {"$setOnInsert": exception}, upsert=True)
            if result.upserted_id:
                partner = await db.referral_partners.find_one({"_id": to_object_id(attribution["partner_id"])})
                if partner:
                    await notify(db, session, partner["user_id"], "Confirmed loan disbursement recorded", "The loan was disbursed. Its commission requires Owner rule or attribution review; no commission amount has been invented.", attribution["partner_id"])
                owners = await db.users.find({"role": "owner", "status": "active", "is_deleted": False}, {"_id": 1}).to_list(None)
                for owner in owners:
                    await notify(db, session, str(owner["_id"]), "Partner commission requires review", "A confirmed disbursement has no unambiguous eligible rule or attribution.", attribution["partner_id"])
                await audit(db, session, actor, "partner_commission_exception", event_id=event["event_id"], case_id=case.require_id())
            return
        rate = Decimal(rule["rate_or_amount"])
        if rule["calculation_type"] == "percentage":
            amount = int((Decimal(event["amount_minor"]) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        else:
            # Fixed contractual commission is earned once per case, not per tranche.
            amount = 0 if existing and any(p["calculation_type"] == "flat" for p in existing["postings"]) else minor(rate)
        if rule.get("minimum_amount") is not None:
            amount = max(amount, minor(rule["minimum_amount"])) if amount else amount
        if rule.get("maximum_amount") is not None:
            amount = min(amount, minor(rule["maximum_amount"]))
        posting = {"posting_id": str(uuid4()), "event_id": event["event_id"], "company_scope": "single_company",
                   "partner_id": attribution["partner_id"], "referral_id": attribution["referral_id"], "customer_id": application.customer_id,
                   "application_id": application.require_id(), "case_id": case.require_id(), "product_id": application.product_id,
                   "eligible_amount_minor": event["amount_minor"], "amount_minor": amount, "rate": str(rate),
                   "calculation_type": rule["calculation_type"], "rule_id": str(rule["_id"]), "rule_version": rule["rule_version"],
                   "confirmed_at": event["confirmed_at"], "calculated_at": utc_now(), "calculated_by": actor.require_id()}
        if existing:
            result = await db.commission_entries.update_one({"_id": existing["_id"], "version": existing["version"]}, {"$push": {"postings": posting}, "$inc": {"earned_minor": amount, "version": 1}, "$set": {"updated_at": utc_now()}})
            if result.modified_count != 1:
                raise ConflictError("Commission ledger changed concurrently.")
        else:
            await db.commission_entries.insert_one({"partner_id": attribution["partner_id"], "lead_id": application.lead_id or "", "case_id": case.require_id(), "case_type": "loan",
                "rule_id": str(rule["_id"]), "calculation_type": rule["calculation_type"], "rate_or_amount": float(rate),
                "base_amount": event["amount_minor"] / 100, "commission_amount": amount / 100, "status": "pending",
                "portal_ledger": True, "postings": [posting], "decisions": [], "payments": [], "earned_minor": amount,
                "approved_minor": 0, "paid_minor": 0, "on_hold": False, "created_at": utc_now(), "updated_at": utc_now(), "is_deleted": False, "version": 1})
        partner = await db.referral_partners.find_one({"_id": to_object_id(attribution["partner_id"])})
        await notify(db, session, partner["user_id"], "Loan disbursed and commission calculated", "A confirmed disbursement and commission posting are available in your statement.", attribution["partner_id"])
        await audit(db, session, actor, "partner_commission_posted", **{k: posting[k] for k in ("posting_id", "event_id", "case_id", "rule_id", "amount_minor")})

    async def action(self, entry_id, payload: LedgerAction, actor):
        self.owner(actor)
        async with await self.db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(self.db, session)
            row = await self._entry(db, entry_id)
            key = str(payload.request_key)
            prior = next((item for item in row["decisions"] if item["request_key"] == key), None)
            if prior:
                if prior["action"] != payload.action or prior["amount_minor"] != (minor(payload.amount) if payload.amount is not None else 0) or prior["reason"] != payload.reason.strip() or prior.get("posting_id") != payload.posting_id or prior.get("correction_reference") != payload.correction_reference:
                    raise ConflictError("This authorization key already has different details.")
                return public_row(row)
            if len(row["decisions"]) >= 1000 or len(payload.reason.strip()) < 3:
                raise ValidationError("A meaningful reason is required; full ledgers require financial reconciliation.")
            updates = {}
            if payload.action != "adjust" and payload.amount is not None:
                raise ValidationError("Only an adjustment accepts an amount.")
            delta = minor(payload.amount) if payload.amount is not None else 0
            if payload.action == "approve":
                if row["on_hold"] or row["earned_minor"] <= row["approved_minor"]:
                    raise ValidationError("No unheld, unapproved commission is available.")
                updates["approved_minor"] = row["earned_minor"]
            elif payload.action == "adjust":
                if not payload.posting_id or not any(posting["posting_id"] == payload.posting_id for posting in row["postings"]) or not payload.correction_reference or len(payload.correction_reference.strip()) < 3:
                    raise ValidationError("An adjustment requires its original posting and authorized financial correction reference.")
                posting = next(posting for posting in row["postings"] if posting["posting_id"] == payload.posting_id)
                previous_delta = sum(item["amount_minor"] for item in row["decisions"] if item["action"] == "adjust" and item.get("posting_id") == payload.posting_id)
                if posting["amount_minor"] + previous_delta + delta < 0:
                    raise ValidationError("A reversal cannot exceed the original posting and its authorized adjustments.")
                if not delta or row["earned_minor"] + delta < row["paid_minor"]:
                    raise ValidationError("Adjustment must be nonzero and cannot reverse confirmed payments. Reconcile recovery separately.")
                updates["earned_minor"] = row["earned_minor"] + delta
                updates["approved_minor"] = min(row["approved_minor"], updates["earned_minor"])
            else:
                updates["on_hold"] = payload.action == "hold"
            event = {"request_key": key, "action": payload.action, "amount_minor": delta, "reason": payload.reason.strip(), "posting_id": payload.posting_id, "correction_reference": payload.correction_reference, "created_at": utc_now(), "created_by": actor.require_id()}
            result = await db.commission_entries.update_one({"_id": row["_id"], "version": payload.version}, {"$set": {**updates, "updated_at": utc_now()}, "$push": {"decisions": event}, "$inc": {"version": 1}})
            if result.modified_count != 1:
                raise ConflictError("Commission changed. Reload before authorizing.")
            await audit(db, session, actor, "partner_commission_" + payload.action, entry_id=entry_id, **event)
            partner = await db.referral_partners.find_one({"_id": to_object_id(row["partner_id"])})
            await notify(db, session, partner["user_id"], "Commission status updated", f"Commission action: {payload.action.replace('_', ' ')}.", row["partner_id"])
        return public_row(await self.db.commission_entries.find_one({"_id": row["_id"]}))

    async def payout(self, entry_id, payload: RecordPayout, actor, *, _batch_id=None):
        self.owner(actor)
        if payload.payment_date.tzinfo is None or ensure_utc(payload.payment_date) > utc_now():
            raise ValidationError("Confirmed payment requires a timezone-aware date that is not in the future.")
        amount = minor(payload.amount)
        if amount <= 0 or not payload.reference.strip():
            raise ValidationError("Enter a positive amount and payment reference.")
        if not isinstance(self.db, PartnerSessionDB):
            async with await self.db.client.start_session() as session, session.start_transaction():
                return await PartnerFinance(PartnerSessionDB(self.db, session)).payout(entry_id, payload, actor)
        db = self.db
        session = db.session
        row = await self._entry(db, entry_id)
        key = str(payload.request_key)
        prior = next((item for item in row["payments"] if item["request_key"] == key), None)
        if prior:
            if prior["amount_minor"] != amount or prior["reference"] != payload.reference.strip():
                raise ConflictError("This payment request key was already used with different details.")
            return public_row(row)
        if row["on_hold"] or amount > row["approved_minor"] - row["paid_minor"]:
            raise ValidationError("Payment exceeds the approved outstanding balance or the commission is on hold.")
        if len(row["payments"]) >= 1000:
            raise ValidationError("This ledger requires financial reconciliation before further payments.")
        # A unique payment reference is reserved in the SAME transaction as the
        # balance change. This is an idempotency receipt, not another ledger.
        from hashlib import sha256

        receipt_id = sha256(payload.reference.strip().casefold().encode()).hexdigest()
        if _batch_id is None and await db.partner_payment_receipts.find_one({"_id": receipt_id}):
            raise ConflictError("This payment reference has already been recorded.")
        if _batch_id is None:
            await db.partner_payment_receipts.insert_one({"_id": receipt_id, "entry_id": entry_id, "request_key": key, "created_at": utc_now()})
        payment = {"batch_id": _batch_id, "payment_id": str(uuid4()), "request_key": key, "amount_minor": amount, "payment_date": payload.payment_date,
                   "method": payload.method, "reference": payload.reference.strip(), "internal_remarks": payload.remarks,
                   "confirmed_by": actor.require_id(), "confirmed_at": utc_now()}
        result = await db.commission_entries.update_one({"_id": row["_id"], "version": payload.version, "on_hold": False}, {"$push": {"payments": payment}, "$inc": {"paid_minor": amount, "version": 1}, "$set": {"updated_at": utc_now()}})
        if result.modified_count != 1:
            raise ConflictError("Balance changed. Reload before recording payment.")
        await audit(db, session, actor, "partner_payout_confirmed", entry_id=entry_id, payment_id=payment["payment_id"], amount_minor=amount, reference=payment["reference"])
        partner = await db.referral_partners.find_one({"_id": to_object_id(row["partner_id"])})
        await notify(db, session, partner["user_id"], "Commission payment recorded", "A confirmed payment is available in your payout history.", row["partner_id"])
        return public_row(await db.commission_entries.find_one({"_id": row["_id"]}))

    @staticmethod
    async def _entry(db, entry_id):
        row = await db.commission_entries.find_one({"_id": to_object_id(entry_id), "portal_ledger": True, "is_deleted": False})
        if not row:
            raise NotFoundError("Event-based commission ledger not found.")
        return row

    async def batch_payout(self, payload: BatchPayout, actor):
        self.owner(actor)
        import hashlib
        import json

        ids = [item.entry_id for item in payload.allocations]
        if len(set(ids)) != len(ids) or sum(minor(item.amount) for item in payload.allocations) != minor(payload.amount):
            raise ValidationError("Allocate the exact confirmed payment amount across distinct commission ledgers.")
        fingerprint = hashlib.sha256(json.dumps(payload.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        receipt_id = hashlib.sha256(payload.reference.strip().casefold().encode()).hexdigest()
        async with await self.db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(self.db, session)
            existing = await db.partner_payment_receipts.find_one({"_id": receipt_id})
            if existing:
                if existing.get("request_fingerprint") != fingerprint:
                    raise ConflictError("This payment reference already has a different allocation.")
                return {"batch_id": str(payload.request_key), "entry_ids": ids}
            rows = [await self._entry(db, item.entry_id) for item in payload.allocations]
            if len({row["partner_id"] for row in rows}) != 1:
                raise ValidationError("One payment may cover only one Partner's commission ledgers.")
            await db.partner_payment_receipts.insert_one({"_id": receipt_id, "request_key": str(payload.request_key), "entry_ids": ids, "request_fingerprint": fingerprint, "created_at": utc_now()})
            service = PartnerFinance(db)
            for item in payload.allocations:
                payment = RecordPayout(**payload.model_dump(exclude={"allocations", "amount"}), amount=item.amount, version=item.version)
                await service.payout(item.entry_id, payment, actor, _batch_id=str(payload.request_key))
            await audit(db, session, actor, "partner_batch_payout_confirmed", batch_id=str(payload.request_key), entry_ids=ids, amount_minor=minor(payload.amount))
        return {"batch_id": str(payload.request_key), "entry_ids": ids}

    @staticmethod
    def partner_view(row):
        result = public_row(row)
        result["payments"] = [{key: value for key, value in payment.items() if key not in {"internal_remarks", "confirmed_by"}} for payment in row.get("payments", [])]
        result["decisions"] = [{key: value for key, value in event.items() if key not in {"reason", "created_by"}} for event in row.get("decisions", [])]
        result["postings"] = [{key: value for key, value in posting.items() if key != "calculated_by"} for posting in row.get("postings", [])]
        for key in ("created_by", "updated_by", "is_deleted", "deleted_by", "deleted_at"):
            result.pop(key, None)
        return result
