"""Dashboard sums of stored commission postings, decisions and payments.

No commission rules are evaluated and no reconciliation is run. Provenance mirrors
PartnerFinance.ledger_application/referral_attribution and is oracle-tested against
those existing validators. Integer paise stay integer throughout aggregation.
"""

from decimal import Decimal

from app.core.exceptions import ValidationError
from app.features.customer.repository import ApplicationRepository
from app.features.dashboard.analytics import metric, period
from app.features.dashboard.ownership_projection import oid
from app.features.dashboard.read_filters import application_source_stages


def join(collection, let, match, alias, project=None):
    return {"$lookup": {"from": collection, "let": let,
        "pipeline": [{"$match": match}, *([{"$project": project}] if project else []), {"$limit": 1}], "as": alias}}


async def validated_ledgers(db, employee=None, product=None, source=None):
    app_scope = await ApplicationRepository(db)._ownership_scope({"assigned_to": employee}) if employee else {}
    if product:
        app_scope["product_category"] = product
    p = [{"$match": {"is_deleted": False}},
        join("application_workflows", {"id": oid("$case_id")}, {"$expr": {"$eq": ["$_id", "$$id"]}}, "_finance_case", {"application_id": 1, "loan_details.partner_disbursements": 1}),
        {"$unwind": "$_finance_case"},
        join("applications", {"id": oid("$_finance_case.application_id")}, {**app_scope, "$expr": {"$eq": ["$_id", "$$id"]}}, "_finance_app", {"product_id": 1, "partner_attribution": 1, "lead_id": 1, "application_code": 1}),
        {"$unwind": "$_finance_app"},
        join("referral_partners", {"id": oid("$partner_id")}, {"$expr": {"$eq": ["$_id", "$$id"]}}, "_finance_partner", {"_id": 1}),
        {"$match": {"_finance_partner.0": {"$exists": True}}},
        join("referral_leads", {"lid": "$_finance_app.lead_id"}, {"is_deleted": False, "$expr": {"$eq": ["$lead_id", "$$lid"]}}, "_finance_legacy", {"partner_id": 1}),
        {"$set": {"_finance_legacy": {"$first": "$_finance_legacy"}, "_finance_first_post": {"$first": {"$ifNull": ["$postings", []]}}}},
        {"$set": {"_finance_attr": {"$cond": [{"$and": [
            {"$ne": [{"$ifNull": ["$_finance_app.partner_attribution", None]}, None]},
            {"$ne": ["$_finance_app.partner_attribution", {}]},
        ]}, "$_finance_app.partner_attribution", {"partner_id": "$_finance_legacy.partner_id", "referral_id": {"$concat": ["legacy:", {"$toString": "$_finance_legacy._id"}]}, "origin": "legacy_lead"}]}}},
        {"$set": {"_finance_rid": {"$cond": [{"$in": [{"$ifNull": ["$_finance_first_post.referral_id", None]}, [None, ""]]}, "$_finance_attr.referral_id", "$_finance_first_post.referral_id"]}}},
        {"$match": {"$expr": {"$and": [{"$ne": [{"$ifNull": ["$_finance_rid", None]}, None]}, {"$ne": ["$_finance_rid", ""]}, {"$eq": ["$_finance_rid", "$_finance_attr.referral_id"]}]}}},
        join("referral_leads", {"lid": "$_finance_app.lead_id", "pid": "$partner_id", "rid": "$_finance_rid"}, {"is_deleted": False, "$expr": {"$and": [{"$eq": ["$lead_id", "$$lid"]}, {"$eq": ["$partner_id", "$$pid"]}, {"$eq": [{"$concat": ["legacy:", {"$toString": "$_id"}]}, "$$rid"]}]}}, "_finance_legacy_proof", {"_id": 1}),
        join("audit_logs", {"aid": {"$toString": "$_finance_app._id"}, "rid": "$_finance_rid", "origin": "$_finance_attr.origin"}, {"event_type": "partner_referral_created", "$expr": {"$and": [{"$eq": ["$metadata.application_id", "$$aid"]}, {"$eq": ["$metadata.referral_id", "$$rid"]}, {"$eq": ["$metadata.origin", "$$origin"]}]}}, "_finance_proof", {"metadata.partner_id": 1}),
        {"$set": {"_finance_proof": {"$first": "$_finance_proof"}}},
        join("audit_logs", {"aid": {"$toString": "$_finance_app._id"}, "rid": "$_finance_rid", "pid": "$partner_id"}, {"event_type": "partner_attribution_corrected", "metadata.customer_authorization_confirmed": True, "$expr": {"$and": [{"$eq": ["$metadata.application_id", "$$aid"]}, {"$eq": ["$metadata.new_partner_id", "$$pid"]}, {"$eq": ["$metadata.previous.referral_id", "$$rid"]}]}}, "_finance_correction", {"_id": 1}),
        join("partner_customer_links", {"id": oid("$_finance_attr.link_id"), "original": "$_finance_proof.metadata.partner_id", "product": "$_finance_app.product_id"}, {"$expr": {"$and": [{"$eq": ["$_id", "$$id"]}, {"$eq": ["$partner_id", "$$original"]}, {"$eq": ["$product_id", "$$product"]}]}}, "_finance_link", {"_id": 1}),
    ]
    valid_origin = {"$or": [
        {"$and": [{"$eq": ["$_finance_attr.origin", "legacy_lead"]}, {"$gt": [{"$size": "$_finance_legacy_proof"}, 0]}]},
        {"$and": [{"$in": ["$_finance_attr.origin", ["link", "manual"]]},
            {"$ne": [oid("$_finance_proof.metadata.partner_id"), None]},
            {"$or": [{"$eq": ["$partner_id", "$_finance_proof.metadata.partner_id"]}, {"$gt": [{"$size": "$_finance_correction"}, 0]}]},
            {"$or": [{"$and": [{"$eq": ["$_finance_attr.origin", "manual"]}, {"$eq": ["$_finance_attr.customer_authorized", True]}]},
                {"$and": [{"$eq": ["$_finance_attr.origin", "link"]}, {"$gt": [{"$size": "$_finance_link"}, 0]}]}]},
        ]},
    ]}
    valid_posts = {"$allElementsTrue": [{"$map": {"input": {"$ifNull": ["$postings", []]}, "as": "post", "in": {"$let": {
        "vars": {"event": {"$last": {"$filter": {"input": {"$ifNull": ["$_finance_case.loan_details.partner_disbursements", []]}, "as": "event", "cond": {"$eq": ["$$event.event_id", "$$post.event_id"]}}}}},
        "in": {"$and": [{"$eq": ["$$post.partner_id", "$partner_id"]}, {"$eq": ["$$post.application_id", {"$toString": "$_finance_app._id"}]}, {"$eq": ["$$post.product_id", "$_finance_app.product_id"]},
            {"$ne": [{"$ifNull": ["$$event", None]}, None]}, {"$ne": [{"$ifNull": ["$$post.referral_id", None]}, None]}, {"$ne": ["$$post.referral_id", ""]},
            {"$eq": ["$$post.referral_id", "$$event.referral_id"]}, {"$eq": ["$$post.partner_id", "$$event.partner_id"]}, {"$eq": ["$$post.eligible_amount_minor", "$$event.amount_minor"]}]},
    }}}}]}
    p.append({"$match": {"$expr": {"$and": [valid_origin, {"$or": [{"$not": [{"$ifNull": ["$portal_ledger", False]}]}, {"$and": [{"$gt": [{"$size": {"$ifNull": ["$postings", []]}}, 0]}, valid_posts]}]}]}}})
    if source:
        p += [join("leads", {"id": oid("$_finance_app.lead_id")}, {"source_id": source, "$expr": {"$eq": ["$_id", "$$id"]}}, "_finance_source", {"_id": 1}), {"$match": {"_finance_source.0": {"$exists": True}}}]
    return p


def rupees(value):
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValidationError("Stored financial amounts require review.")
    return format(amount / 100, "f")


async def finance_overview(db, filters, employee=None, selection=None, partner=None):
    plan = await validated_ledgers(db, employee, filters.product_category, filters.source_id)
    if partner:
        plan[0]["$match"]["partner_id"] = partner
    # Period flows use their own immutable business event dates. Current balances
    # use a ledger cohort with earnings in the selected period, not net cash flow.
    posting_dates = period(filters, "postings.calculated_at")
    legacy_dates = period(filters, "created_at")
    cohort = {} if filters.date_range == "all_time" else {"$or": [
        {"portal_ledger": True, "postings": {"$elemMatch": {"calculated_at": posting_dates["postings.calculated_at"]}}},
        {"portal_ledger": {"$ne": True}, **legacy_dates},
    ]}
    legacy_amount = {"$round": [{"$multiply": [{"$ifNull": ["$commission_amount", 0]}, 100]}, 0]}
    earned = {"$ifNull": ["$earned_minor", legacy_amount]}
    approved = {"$ifNull": ["$approved_minor", {"$cond": [{"$in": ["$status", ["approved", "paid"]]}, legacy_amount, 0]}]}
    paid = {"$ifNull": ["$paid_minor", {"$cond": [{"$eq": ["$status", "paid"]}, legacy_amount, 0]}]}
    branches = {
        "balances": [{"$match": cohort}, {"$group": {"_id": None,
            "earned": {"$sum": {"$toDecimal": earned}}, "approved": {"$sum": {"$toDecimal": approved}}, "paid": {"$sum": {"$toDecimal": paid}},
            "payable": {"$sum": {"$toDecimal": {"$cond": ["$on_hold", 0, {"$subtract": [approved, paid]}]}}}}}],
        "postings": [{"$match": {"portal_ledger": True}}, {"$unwind": "$postings"}, {"$match": posting_dates}, {"$group": {"_id": None, "amount": {"$sum": {"$toDecimal": "$postings.amount_minor"}}}}],
        "legacy_earned": [{"$match": {"portal_ledger": {"$ne": True}, **legacy_dates}}, {"$group": {"_id": None, "amount": {"$sum": {"$toDecimal": earned}}}}],
        "adjustments": [{"$unwind": "$decisions"}, {"$match": {"decisions.action": "adjust", **period(filters, "decisions.created_at")}}, {"$group": {"_id": None, "amount": {"$sum": {"$toDecimal": "$decisions.amount_minor"}}}}],
        "payments": [{"$unwind": "$payments"}, {"$match": period(filters, "payments.payment_date")}, {"$group": {"_id": None, "amount": {"$sum": {"$toDecimal": "$payments.amount_minor"}}}}],
        "legacy_paid": [{"$match": {"portal_ledger": {"$ne": True}, "status": "paid"}}, {"$group": {"_id": None, "amount": {"$sum": {"$toDecimal": paid}}, "count": {"$sum": 1}}}],
        "undated_postings": [{"$match": {"portal_ledger": True}}, {"$unwind": "$postings"}, {"$match": {"postings.calculated_at": {"$not": {"$type": "date"}}}}, {"$count": "value"}],
        "undated_legacy": [{"$match": {"portal_ledger": {"$ne": True}, "created_at": {"$not": {"$type": "date"}}}}, {"$count": "value"}],
        "undated_adjustments": [{"$unwind": "$decisions"}, {"$match": {"decisions.action": "adjust", "decisions.created_at": {"$not": {"$type": "date"}}}}, {"$count": "value"}],
        "undated_payments": [{"$unwind": "$payments"}, {"$match": {"payments.payment_date": {"$not": {"$type": "date"}}}}, {"$count": "value"}],
        "top_partners": [{"$match": cohort}, {"$group": {"_id": "$partner_id", "amount": {"$sum": {"$toDecimal": earned}}}}, {"$sort": {"amount": -1, "_id": 1}}, {"$limit": 10},
            join("referral_partners", {"id": oid("$_id")}, {"$expr": {"$eq": ["$_id", "$$id"]}}, "partner", {"full_name": 1, "partner_code": 1}),
            {"$project": {"_id": 0, "partner_id": "$_id", "name": {"$first": "$partner.full_name"}, "reference": {"$first": "$partner.partner_code"}, "amount_minor": "$amount"}}],
        "activity": [{"$project": {"application_id": {"$toString": "$_finance_app._id"}, "reference": "$_finance_app.application_code", "events": {"$concatArrays": [
            {"$map": {"input": {"$ifNull": ["$postings", []]}, "as": "event", "in": {"id": "$$event.posting_id", "at": "$$event.calculated_at", "actor_ref": "$$event.calculated_by", "event": {"$literal": "Commission posted"}}}},
            {"$map": {"input": {"$ifNull": ["$payments", []]}, "as": "event", "in": {"id": "$$event.payment_id", "at": "$$event.payment_date", "actor_ref": "$$event.confirmed_by", "event": {"$literal": "Partner payment confirmed"}}}},
            {"$map": {"input": {"$ifNull": ["$decisions", []]}, "as": "event", "in": {"id": "$$event.request_key", "at": "$$event.created_at", "actor_ref": "$$event.created_by", "event": {"$concat": ["Commission ", "$$event.action"]}}}},
        ]}}}, {"$unwind": "$events"}, {"$match": {"events.at": {"$type": "date"}, **period(filters, "events.at")}},
            {"$sort": {"events.at": -1, "_id": 1}}, {"$limit": 20},
            {"$project": {"_id": 0, "id": {"$concat": ["finance:", {"$toString": "$_id"}, ":", {"$ifNull": ["$events.id", {"$toString": "$events.at"}]}]}, "at": "$events.at", "actor_ref": "$events.actor_ref", "event": "$events.event", "module": {"$literal": "Partner finance"}, "reference": 1, "route": {"$concat": ["/applications/", "$application_id"]}}}],
    }
    if selection and selection.key and selection.key.startswith("commission_"):
        bounded = filters.date_range != "all_time"
        posting_match = {"postings": {"$elemMatch": {"calculated_at": posting_dates["postings.calculated_at"]}}} if bounded else {"postings.0": {"$exists": True}}
        adjustment_match = {"decisions": {"$elemMatch": {"action": "adjust", **period(filters, "created_at")}}}
        records_match = cohort
        if selection.key == "commission_earned_activity":
            records_match = {"$or": [posting_match, adjustment_match, {"portal_ledger": {"$ne": True}, **legacy_dates}]}
        elif selection.key == "commission_adjustments":
            records_match = adjustment_match
        elif selection.key == "commission_paid_activity":
            records_match = {"$or": [{"payments": {"$elemMatch": period(filters, "payment_date")}}, *([{"portal_ledger": {"$ne": True}, "status": "paid"}] if not bounded else [])]}
        branches["selected_items"] = [{"$match": records_match}, {"$sort": {"_id": 1}}, {"$skip": (selection.page - 1) * 20}, {"$limit": 20}, {"$project": {"_id": 0, "id": {"$toString": "$_id"}, "application_id": {"$toString": "$_finance_app._id"}, "reference": "$_finance_app.application_code", "status": 1}}]
        branches["selected_total"] = [{"$match": records_match}, {"$count": "value"}]
    result = (await db.commission_entries.aggregate([*plan, {"$facet": branches}], maxTimeMS=20000, allowDiskUse=True).to_list(1))[0]
    if "selected_items" in result:
        selection.result = {"items": [{"id": row["id"], "reference": row.get("reference") or "Application reference unavailable", "status": row.get("status"), "route": "/applications/" + row["application_id"]} for row in result["selected_items"]],
            "total": result["selected_total"][0]["value"] if result["selected_total"] else 0, "page": selection.page, "page_size": 20}

    def amount(key):
        return Decimal(str(result[key][0]["amount"])) if result[key] else Decimal(0)
    balance = result["balances"][0] if result["balances"] else {"earned": 0, "approved": 0, "paid": 0, "payable": 0}
    balance = {key: Decimal(str(value)) for key, value in balance.items() if key != "_id"}
    legacy_paid_missing_date = bool(result["legacy_paid"]) and filters.date_range != "all_time"
    bounded = filters.date_range != "all_time"
    unknown_earnings = bounded and bool(result["undated_postings"] or result["undated_legacy"])
    unknown_adjustments = bounded and bool(result["undated_adjustments"])
    unknown_payments = bounded and bool(result["undated_payments"])
    payment_total = amount("payments") + (amount("legacy_paid") if filters.date_range == "all_time" else 0)
    definition = "Current balance of whole validated ledgers with an earning in the selected period (posting calculation date; legacy ledger creation date). Not period cash flow."
    cards = [
        metric("commission_earned_activity", "Commission earned activity", None if unknown_earnings or unknown_adjustments else rupees(amount("postings") + amount("legacy_earned") + amount("adjustments")), "INR", "Stored postings by calculated_at plus authorized adjustments by decision date; legacy earnings use ledger creation date. No commission rules are recalculated.", "/referral-partners/reports"),
        metric("commission_paid_activity", "Partner payments", None if legacy_paid_missing_date or unknown_payments else rupees(payment_total), "INR", "Confirmed payments by payment_date. Unavailable for a bounded period when legacy paid ledgers lack payment dates.", "/referral-partners/reports"),
        metric("commission_adjustments", "Commission adjustments", None if unknown_adjustments else rupees(amount("adjustments")), "INR", "Authorized stored adjustment deltas by decision timestamp.", "/referral-partners/reports"),
        metric("commission_pending", "Pending approval · ledger cohort", None if unknown_earnings else rupees(balance["earned"] - balance["approved"]), "INR", definition, "/referral-partners/reports"),
        metric("commission_payable", "Payable · ledger cohort", None if unknown_earnings else rupees(balance["payable"]), "INR", definition + " Existing hold rules exclude held amounts from payable.", "/referral-partners/reports"),
        metric("commission_outstanding", "Outstanding · ledger cohort", None if unknown_earnings else rupees(balance["earned"] - balance["paid"]), "INR", definition, "/referral-partners/reports"),
    ]
    # Confirmed Partner disbursements include cases without a commission ledger
    # (for example, a missing commission rule). Reuse the same provenance query
    # over synthetic read rows; nothing is inserted into the ledger.
    events = [{"$match": {"case_type": "loan", "is_deleted": False}},
        {"$unwind": "$loan_details.partner_disbursements"},
        {"$match": {"loan_details.partner_disbursements.amount_minor": {"$gt": 0}, **period(filters, "loan_details.partner_disbursements.confirmed_at")}},
        {"$replaceRoot": {"newRoot": {"_id": "$_id", "case_id": {"$toString": "$_id"}, "partner_id": "$loan_details.partner_disbursements.partner_id", "is_deleted": {"$literal": False},
            "portal_ledger": {"$literal": False}, "postings": [{"referral_id": "$loan_details.partner_disbursements.referral_id"}], "_confirmed_amount": "$loan_details.partner_disbursements.amount_minor"}}},
        *plan,
        {"$group": {"_id": "$case_id", "amount": {"$sum": {"$toDecimal": "$_confirmed_amount"}}, "application_id": {"$first": {"$toString": "$_finance_app._id"}}, "reference": {"$first": "$_finance_app.application_code"}}},
    ]
    event_facets = {"totals": [{"$group": {"_id": None, "count": {"$sum": 1}, "amount": {"$sum": {"$toDecimal": "$amount"}}}}]}
    if selection and selection.key in {"partner_confirmed_cases", "partner_confirmed_amount"}:
        event_facets["items"] = [{"$sort": {"_id": 1}}, {"$skip": (selection.page - 1) * 20}, {"$limit": 20}]
    event_result = (await db.application_workflows.aggregate([*events, {"$facet": event_facets}], maxTimeMS=20000, allowDiskUse=True).to_list(1))[0]
    confirmed = event_result["totals"][0] if event_result["totals"] else {"count": 0, "amount": 0}
    if "items" in event_result:
        selection.result = {"items": [{"id": row["_id"], "reference": row.get("reference") or "Application reference unavailable", "route": "/applications/" + row["application_id"]} for row in event_result["items"]], "total": confirmed["count"], "page": selection.page, "page_size": 20}
    cards += [metric("partner_confirmed_cases", "Confirmed Partner disbursed cases", confirmed["count"], "unique loan cases", "Actual positive Partner disbursement events, by confirmed_at, with existing referral-provenance checks. Includes missing-rule cases without commission ledgers. Multiple tranches count a case once.", "/referral-partners/reports"),
        metric("partner_confirmed_amount", "Confirmed Partner disbursed amount", rupees(confirmed["amount"]), "INR", "Actual positive confirmed Partner disbursement event amounts, by confirmation date. Not added to Daily or Loan Case totals.", "/referral-partners/reports")]
    exception_scope = await ApplicationRepository(db)._ownership_scope({"assigned_to": employee}) if employee else {}
    if filters.product_category:
        exception_scope["product_category"] = filters.product_category
    exception_plan = [{"$match": {"is_deleted": False, "status": "open", "kind": "commission_rule_or_attribution", **period(filters, "created_at"), **({"partner_id": partner} if partner else {})}},
        {"$lookup": {"from": "applications", "let": {"id": oid("$application_id")}, "pipeline": [{"$match": {**exception_scope, "$expr": {"$eq": ["$_id", "$$id"]}}}, *application_source_stages(filters.source_id), {"$project": {"application_code": 1}}], "as": "application"}},
    ]
    if employee or filters.product_category or filters.source_id:
        exception_plan.append({"$match": {"application.0": {"$exists": True}}})
    exception_branches = {"total": [{"$count": "value"}]}
    if selection and selection.key == "commission_exceptions":
        exception_branches["items"] = [{"$sort": {"_id": 1}}, {"$skip": (selection.page - 1) * 20}, {"$limit": 20}, {"$project": {"_id": 0, "id": {"$toString": "$_id"}, "reference": {"$first": "$application.application_code"}, "application_id": {"$toString": {"$first": "$application._id"}}, "name": "$reason", "status": 1}}]
    exceptions = (await db.partner_exceptions.aggregate([*exception_plan, {"$facet": exception_branches}], maxTimeMS=15000).to_list(1))[0]
    exception_total = exceptions["total"][0]["value"] if exceptions["total"] else 0
    if "items" in exceptions:
        selection.result = {"items": [{**row, "reference": row.get("reference") or "Application reference unavailable", "route": "/applications/" + row["application_id"] if row.get("application_id") else None} for row in exceptions["items"]], "total": exception_total, "page": selection.page, "page_size": 20}
    cards.append(metric("commission_exceptions", "Open commission exceptions", exception_total, "exceptions", "Existing open commission-rule/attribution exceptions, by exception creation date and exact application ownership. No reconciliation is run.", "/referral-partners/reports"))
    from app.features.dashboard.activity import actor_labels

    top = [{"partner_id": row["partner_id"], "name": row.get("name"), "reference": row.get("reference"), "amount": rupees(row["amount_minor"])} for row in result["top_partners"]]
    if unknown_earnings:
        top = []
    unknown_dates = [f"{result[key][0]['value']} {key.replace('_', ' ')}" for key in ("undated_postings", "undated_legacy", "undated_adjustments", "undated_payments") if result[key]]
    return {"cards": cards, "top_partners": top, "activities": await actor_labels(db, result["activity"]), "notes": [definition, "Financial metrics validate existing referral provenance, posting-to-disbursement references and Partner authorization. Legacy paid records without payment dates prevent a reliable bounded-period payment total.", *(["Timestamp review required: " + "; ".join(unknown_dates) + ". Affected period amounts are unavailable."] if unknown_dates and bounded else [])]}
