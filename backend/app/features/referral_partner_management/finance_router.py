"""Owner financial authorization and scoped, read-only Partner statements."""

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.exceptions import NotFoundError, ValidationError
from app.core.response import ApiResponse, ResponseMeta
from app.features.referral_partner_management.finance import (
    BatchPayout,
    FinancialRule,
    FinancialRuleBatch,
    LedgerAction,
    PartnerFinance,
    RecordPayout,
    Tranche,
)
from app.features.referral_partner_management.kyc import audit, public_row
from app.features.referral_partner_management.maintenance import RecoveryRequest, recover
from app.features.referral_partner_management.portal_router import Owner, Page, Partner, Portal
from app.features.referral_partner_management.session_db import PartnerRoute, PartnerSessionDB
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id

router = APIRouter(tags=["partner_finance"], route_class=PartnerRoute)


@router.get("/referral-partners/portal/ledger/{entry_id}/payment-preparation")
async def prepare_payment(entry_id: str, svc: Portal, actor: Owner, response: Response, amount: Decimal | None = None, method: Literal["bank_transfer", "upi", "cheque", "other"] = "bank_transfer"):
    from app.features.referral_partner_management.finance import minor
    from app.features.referral_partner_management.payment_beneficiary import beneficiary

    response.headers["Cache-Control"] = "no-store"
    row = await PartnerFinance._entry(svc.db, entry_id)
    outstanding = max(0, row["approved_minor"] - row["paid_minor"])
    selected = Decimal(outstanding)/100 if amount is None else amount
    if amount is not None and (not amount.is_finite() or amount != Decimal(minor(amount))/100 or minor(amount) <= 0 or minor(amount) > outstanding):
        raise ValidationError("Payment aid amount must be positive and no greater than the current approved outstanding balance.")
    return ApiResponse.ok({"version": row["version"], "earned_minor": row["earned_minor"], "approved_minor": row["approved_minor"], "paid_minor": row["paid_minor"], "outstanding_minor": outstanding, "on_hold": row["on_hold"], "beneficiary": await beneficiary(svc.db, actor, row["partner_id"], amount=selected if outstanding else None, reference="Commission payment", method=method)})


@router.get("/referral-partners/me/payment-details")
async def own_payment_details(svc: Portal, actor: Partner, response: Response):
    from app.features.referral_partner_management.payment_beneficiary import beneficiary

    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.ok(await beneficiary(svc.db, actor))


@router.post("/referral-partners/portal/commission-reconciliation")
async def reconcile_commissions(payload: RecoveryRequest, svc: Portal, actor: Owner):
    return ApiResponse.ok(await recover(svc.db, actor, payload))


@router.post("/referral-partners/portal/assisted-pin-initialization")
async def initialize_assisted_pins(payload: RecoveryRequest, svc: Portal, actor: Owner):
    return ApiResponse.ok(await recover(svc.db, actor, payload, pins=True))


@router.get("/referral-partners/portal/metrics")
async def owner_metrics(svc: Portal, actor: Owner, partner_id: str | None = None):
    from app.features.referral_partner_management.reporting import portal_metrics

    return ApiResponse.ok(await portal_metrics(svc.db, str(to_object_id(partner_id)) if partner_id else None))


@router.get("/referral-partners/me/metrics")
async def own_metrics(svc: Portal, actor: Partner):
    from app.features.referral_partner_management.kyc import PartnerKycService
    from app.features.referral_partner_management.reporting import portal_metrics

    partner = await PartnerKycService(svc.db).partner(actor)
    return ApiResponse.ok(await portal_metrics(svc.db, str(partner["_id"])))


@router.get("/referral-partners/portal/referral-groups")
async def grouped_referrals(svc: Portal, actor: Owner, page: Page, group_by: Literal["partner", "product"] = "partner"):
    from app.features.referral_partner_management.reporting import referral_groups

    rows, total = await referral_groups(svc.db, group_by, page.skip, page.page_size)
    return ApiResponse.ok(rows, meta=ResponseMeta(pagination=page.build_meta(total)))


@router.get("/referral-partners/portal/report")
async def owner_report(svc: Portal, actor: Owner, page: Page, partner_id: str | None = None, product_id: str | None = None,
                       origin: str | None = None, referral_status: str | None = None, case_status: str | None = None,
                       date_from: date | None = None, date_to: date | None = None, export: bool = False,
                       commission_status: Literal["none", "pending_approval", "payable", "paid", "on_hold", "adjusted", "reversed"] | None = None):
    from app.features.referral_partner_management.reporting import referral_report
    from app.features.reporting.aggregations import date_range_match

    if date_from and date_to and date_to < date_from:
        raise ValidationError("Date To must not precede Date From.")
    query = {"is_deleted": False, "partner_attribution.partner_id": {"$exists": True}, **date_range_match("created_at", date_from, date_to)}
    for key, value in (("partner_attribution.partner_id", partner_id), ("product_id", product_id), ("partner_attribution.origin", origin), ("partner_attribution.state", referral_status)):
        if value:
            query[key] = value
    rows, total = await referral_report(svc.db, query, 0 if export else page.skip, 10000 if export else page.page_size, case_status=case_status, commission_status=commission_status)
    if not export:
        return ApiResponse.ok(rows, meta=ResponseMeta(pagination=page.build_meta(total)))
    if total > 10000:
        raise ValidationError("Narrow the report filters to at most 10,000 referrals before export.")
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = ["application_code", "partner_name", "customer_name", "product_name", "origin", "created_at", "referral_status", "application_status", "eligible_disbursed_minor", "earned_minor", "approved_minor", "paid_minor"]
    writer.writerow([key.replace("_minor", " (INR)").replace("_", " ").title() for key in columns])
    for row in rows:
        values = []
        for key in columns:
            value = f"{row.get(key, 0) / 100:.2f}" if key.endswith("_minor") else str(row.get(key) if row.get(key) is not None else "")
            values.append("'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value)
        writer.writerow(values)
    async with await svc.db.client.start_session() as session, session.start_transaction():
        await audit(svc.db, session, actor, "partner_report_exported", row_count=total)
    return Response(buffer.getvalue(), media_type="text/csv", headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="partner-referrals.csv"'})


@router.post("/referral-partners/portal/financial-rules")
async def publish_rule(payload: FinancialRule, svc: Portal, actor: Owner):
    return ApiResponse.ok(await PartnerFinance(svc.db).publish_rule(payload, actor))


@router.post("/referral-partners/portal/financial-rules/batch")
async def publish_rules(payload: FinancialRuleBatch, svc: Portal, actor: Owner):
    return ApiResponse.ok(await PartnerFinance(svc.db).publish_rules(payload, actor))


@router.get("/referral-partners/portal/{partner_id}/commission-coverage")
async def commission_coverage(partner_id: str, svc: Portal, actor: Owner):
    partner = await svc.db.referral_partners.find_one({"_id": to_object_id(partner_id), "is_deleted": False})
    if not partner:
        raise NotFoundError("Partner not found.")
    query = {"status": "active", "is_deleted": False}
    if partner.get("allowed_product_ids"):
        query["_id"] = {"$in": [to_object_id(value) for value in partner["allowed_product_ids"]]}
    service = PartnerFinance(svc.db)
    at = utc_now()
    products = []
    async for product in svc.db.loan_products.find(query).sort("name", 1):
        rule = await service.matching_rule(partner_id, str(product["_id"]), at)
        products.append({"product_id": str(product["_id"]), "product_name": product["name"], "configured": bool(rule), "rule_id": str(rule["_id"]) if rule else None})
    return ApiResponse.ok({"partner_id": partner_id, "kyc_status": partner.get("kyc_status"), "products": products})


@router.get("/referral-partners/portal/financial-rules")
async def owner_rules(
    svc: Portal, actor: Owner, page: Page, grouped: bool = False,
    partner_id: str | None = None, search: str = Query("", max_length=120),
    status: str = Query("", pattern="^(|active|inactive)$"),
):
    query = {"portal_rule": True, "is_deleted": False}
    if partner_id is not None:
        query["partner_id"] = None if partner_id == "defaults" else str(to_object_id(partner_id))
    if status:
        query["status"] = status
    if grouped:
        import re

        stages = [
            {"$match": query},
            {"$group": {"_id": "$partner_id", "products": {"$addToSet": "$product_id"},
                        "versions": {"$sum": 1}, "statuses": {"$addToSet": "$status"}}},
            {"$lookup": {"from": "referral_partners", "let": {"pid": "$_id"},
                         "pipeline": [{"$match": {"$expr": {"$eq": [{"$toString": "$_id"}, "$$pid"]}}},
                                      {"$project": {"full_name": 1, "partner_code": 1}}], "as": "partner"}},
            {"$set": {"partner_name": {"$ifNull": [{"$first": "$partner.full_name"},
                         {"$cond": [{"$eq": ["$_id", None]}, "Default rules / All Partners", "Unavailable Partner"]}]},
                      "partner_code": {"$ifNull": [{"$first": "$partner.partner_code"}, "?"]},
                      "product_count": {"$size": "$products"}}},
        ]
        if search:
            stages.append({"$match": {"$or": [{key: {"$regex": re.escape(search), "$options": "i"}}
                                              for key in ("partner_name", "partner_code")]}})
        stages += [{"$sort": {"partner_name": 1, "_id": 1}},
                   {"$facet": {"items": [{"$skip": page.skip}, {"$limit": page.page_size},
                                           {"$project": {"partner": 0, "products": 0}}],
                               "total": [{"$count": "n"}]}}]
        result = (await svc.db.commission_rules.aggregate(stages).to_list(1))[0]
        rows = [{"id": row["_id"], **{key: value for key, value in row.items() if key != "_id"}} for row in result["items"]]
        total = result["total"][0]["n"] if result["total"] else 0
        return ApiResponse.ok(rows, meta=ResponseMeta(pagination=page.build_meta(total)))
    total = await svc.db.commission_rules.count_documents(query)
    rows = await svc.db.commission_rules.find(query).sort([("created_at", -1), ("_id", -1)]).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    boundaries = {row["rule_id"]: row["ends_at"] async for row in svc.db.partner_rule_supersessions.find({"rule_id": {"$in": [str(row["_id"]) for row in rows]}})}
    return ApiResponse.ok([{**await PartnerFinance(svc.db).display_context(row), "superseded_at": boundaries.get(str(row["_id"]))} for row in rows], meta=ResponseMeta(pagination=page.build_meta(total)))


@router.get("/referral-partners/me/financial-rules")
async def own_rules(svc: Portal, actor: Partner, page: Page):
    from app.features.referral_partner_management.kyc import PartnerKycService

    partner = await PartnerKycService(svc.db).partner(actor)
    query = {"portal_rule": True, "is_deleted": False, "partner_id": {"$in": [None, str(partner["_id"])]}}
    if partner.get("allowed_product_ids"):
        query["product_id"] = {"$in": [None, *partner["allowed_product_ids"]]}
    total = await svc.db.commission_rules.count_documents(query)
    rows = await svc.db.commission_rules.find(query, {"created_by": 0, "updated_by": 0, "request_key": 0}).sort("effective_from", -1).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    boundaries = {row["rule_id"]: row["ends_at"] async for row in svc.db.partner_rule_supersessions.find({"rule_id": {"$in": [str(row["_id"]) for row in rows]}})}
    return ApiResponse.ok([{**await PartnerFinance(svc.db).display_context(row), "superseded_at": boundaries.get(str(row["_id"]))} for row in rows], meta=ResponseMeta(pagination=page.build_meta(total)))


async def ledger_page(svc, page, partner_id=None):
    query = {"is_deleted": False}
    if partner_id:
        query["partner_id"] = partner_id
    # Filter before slicing so totals/pagination cannot include unrelated business.
    rows = []
    finance = PartnerFinance(svc.db)
    async for row in svc.db.commission_entries.find(query).sort([("created_at", -1), ("_id", -1)]):
        application = await finance.ledger_application(row)
        if application:
            rows.append(await finance.display_context(row, application))
    return rows[page.skip:page.skip + page.page_size], len(rows)


@router.get("/referral-partners/portal/ledger")
async def owner_ledger(svc: Portal, actor: Owner, page: Page, partner_id: str | None = None):
    rows, total = await ledger_page(svc, page, partner_id)
    return ApiResponse.ok([public_row(row) for row in rows], meta=ResponseMeta(pagination=page.build_meta(total)))


@router.get("/referral-partners/me/ledger")
async def own_ledger(svc: Portal, actor: Partner, page: Page, response: Response):
    response.headers["Cache-Control"] = "no-store"
    from app.features.referral_partner_management.kyc import PartnerKycService

    partner = await PartnerKycService(svc.db).partner(actor)
    rows, total = await ledger_page(svc, page, str(partner["_id"]))
    from app.features.customer.financial_visibility import partner_financial_data

    return ApiResponse.ok(await partner_financial_data(svc.db, str(partner["_id"]), [PartnerFinance.partner_view(row) for row in rows]), meta=ResponseMeta(pagination=page.build_meta(total)))


@router.post("/referral-partners/portal/ledger/{entry_id}/action")
async def authorize_commission(entry_id: str, payload: LedgerAction, svc: Portal, actor: Owner):
    return ApiResponse.ok(await PartnerFinance(svc.db).action(entry_id, payload, actor))


@router.post("/referral-partners/portal/ledger/{entry_id}/payments")
async def record_payment(entry_id: str, payload: RecordPayout, svc: Portal, actor: Owner):
    return ApiResponse.ok(await PartnerFinance(svc.db).payout(entry_id, payload, actor))


@router.post("/referral-partners/portal/payments")
async def record_batch_payment(payload: BatchPayout, svc: Portal, actor: Owner):
    return ApiResponse.ok(await PartnerFinance(svc.db).batch_payout(payload, actor))


@router.post("/referral-partners/portal/cases/{case_id}/disbursement-tranches")
async def confirm_tranche(case_id: str, payload: Tranche, svc: Portal, actor: Owner):
    from app.features.loan_management.schemas import DisburseRequest
    from app.features.loan_management.service import LoanCaseService

    loan = LoanCaseService(svc.db)
    case = await loan.get_case(case_id, actor)
    application = await loan._financial_referral_application(await loan._applications.find_by_id(case.application_id))
    if not application or not application.partner_attribution:
        raise ValidationError("This extension only supports attributed Partner loans.")
    updated = await loan._disburse_partner(case, application, DisburseRequest(disbursed_amount=float(payload.amount), disbursed_reference=payload.reference), actor, additional=True)
    return ApiResponse.ok({"case_id": updated.require_id(), "disbursed_amount": updated.loan_details.disbursed_amount})


@router.get("/referral-partners/portal/exceptions")
async def exceptions(svc: Portal, actor: Owner, page: Page, status: str = "open"):
    query = {"status": status, "is_deleted": False}
    total = await svc.db.partner_exceptions.count_documents(query)
    rows = await svc.db.partner_exceptions.find(query).sort("created_at", -1).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    return ApiResponse.ok([public_row(row) for row in rows], meta=ResponseMeta(pagination=page.build_meta(total)))


class ExceptionResolution(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/referral-partners/portal/exceptions/{exception_id}/resolve")
async def resolve_exception(exception_id: str, svc: Portal, actor: Owner, payload: ExceptionResolution | None = None):
    from app.features.customer.repository import ApplicationRepository
    from app.features.workflow_engine.repository import ApplicationWorkflowRepository

    async with await svc.db.client.start_session() as session, session.start_transaction():
        db = PartnerSessionDB(svc.db, session)
        row = await db.partner_exceptions.find_one({"_id": exception_id, "is_deleted": False})
        if not row:
            raise NotFoundError("Exception not found.")
        if row["status"] == "resolved":
            return ApiResponse.ok({"resolved": True})
        if row["kind"] == "referral_duplicate":
            if not payload or len(payload.reason.strip()) < 3:
                raise ValidationError("Record the Owner review reason. Original attribution will be retained.")
            await db.partner_exceptions.update_one({"_id": exception_id, "status": "open"}, {"$set": {"status": "resolved", "resolution": "original_attribution_retained", "reason": payload.reason.strip(), "resolved_at": utc_now(), "resolved_by": actor.require_id()}})
            await audit(db, session, actor, "partner_duplicate_exception_reviewed", exception_id=exception_id, reason=payload.reason.strip(), original_attribution_retained=True)
            return ApiResponse.ok({"resolved": True, "original_attribution_retained": True})
        case = await ApplicationWorkflowRepository(db).find_by_id(row["case_id"])
        application = await ApplicationRepository(db).find_by_id(row["application_id"])
        from app.features.loan_management.service import LoanCaseService

        application = await LoanCaseService(db)._financial_referral_application(application)
        event = next((item for item in case.loan_details.partner_disbursements if item["event_id"] == row["event_id"]), None) if case and case.loan_details else None
        if not application or not event:
            raise ValidationError("The original confirmed event is unavailable. No commission was fabricated.")
        await PartnerFinance(db).post_disbursement(case, application, event, actor)
        ledger = await db.commission_entries.find_one({"case_id": row["case_id"], "postings.event_id": row["event_id"]})
        if not ledger:
            raise ValidationError("Resolve the matching rule or attribution before retrying this exception.")
        await db.partner_exceptions.update_one({"_id": exception_id, "status": "open"}, {"$set": {"status": "resolved", "resolved_at": utc_now(), "resolved_by": actor.require_id()}})
        await audit(db, session, actor, "partner_commission_exception_resolved", exception_id=exception_id)
    return ApiResponse.ok({"resolved": True})


@router.get("/referral-partners/me/ledger/{entry_id}/statement")
async def own_statement(entry_id: str, svc: Portal, actor: Partner):
    from app.features.referral_partner_management.kyc import PartnerKycService

    partner = await PartnerKycService(svc.db).partner(actor)
    row = await svc.db.commission_entries.find_one({"_id": to_object_id(entry_id), "partner_id": str(partner["_id"]), "is_deleted": False})
    if not row or not await PartnerFinance(svc.db).ledger_application(row):
        raise NotFoundError("Commission statement not found.")
    import csv
    import io

    from app.utils.datetime import to_ist

    finance = PartnerFinance(svc.db)
    application = await finance.ledger_application(row)
    from app.features.customer.financial_visibility import partner_financial_data

    context = await partner_financial_data(svc.db, str(partner["_id"]), await finance.display_context(row, application))
    output = io.StringIO()
    writer = csv.writer(output)
    def safe(value):
        value = str(value) if value is not None else ""
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value
    def write(values):
        writer.writerow([safe(value) for value in values])
    def display_date(value):
        from datetime import datetime
        try:
            parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
            return to_ist(parsed).strftime("%d/%m/%Y %I:%M %p") if parsed else "Calculation date unavailable"
        except (TypeError, ValueError):
            return "Calculation date unavailable"
    common = [context["customer_name"], context["partner_name"], context["application_code"], context["product_name"]]
    write(["Customer", "Partner", "Application", "Product", "Commission Rule", "Rule Version", "Calculation Basis", "Approved Amount INR", "Disbursed Amount INR", "Calculation Amount INR", "Commission Rate", "Amount INR", "Commission Status", "Payment Status", "Date (IST)", "Type", "Payment Reference"])
    if not row.get("portal_ledger") and not row.get("postings"):
        write([*common, context["commission_rule_name"], row.get("rule_version", "Not recorded"), "Calculation basis not recorded", "Not recorded", "Not recorded", context.get("base_amount", ""), str(row.get("rate_or_amount", "Not recorded")) + (" INR fixed" if row.get("calculation_type") == "flat" else "%"), row.get("commission_amount", "Not recorded"), context["commission_status_label"], context["payment_status_label"], display_date(row.get("created_at")), "Historical commission", ""])
    for item in context.get("postings", []):
        approved = item.get("approved_amount_minor")
        if approved is None and item.get("amount_basis") == "approved_amount":
            approved = item.get("calculation_amount_minor")
        write([*common, item["rule_name"], item.get("rule_version", "Not recorded"), "Approved Amount" if item.get("amount_basis") == "approved_amount" else "Disbursed Amount", f"{approved/100:.2f}" if approved is not None else "", f"{item['eligible_amount_minor']/100:.2f}" if item.get("eligible_amount_minor") is not None else "", f"{item['calculation_amount_minor']/100:.2f}" if item.get("calculation_amount_minor") is not None else "", str(item["rate"]) + (" INR fixed" if item.get("calculation_type") == "flat" else "%"), f"{item['amount_minor']/100:.2f}", context["commission_status_label"], context["payment_status_label"], display_date(item["calculated_at"]), "Commission", ""])
    for item in row.get("payments", []):
        write([*common, "", "", "", "", "", "", "", f"{item['amount_minor']/100:.2f}", context["commission_status_label"], context["payment_status_label"], display_date(item["payment_date"]), "Confirmed payment", item["reference"]])
    for item in row.get("decisions", []):
        if item.get("action") == "adjust":
            write([*common, "", "", "", "", "", "", "", f"{item['amount_minor']/100:.2f}", context["commission_status_label"], context["payment_status_label"], display_date(item["created_at"]), "Commission adjustment", ""])

    return Response(output.getvalue(), media_type="text/csv", headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="commission-statement.csv"'})
