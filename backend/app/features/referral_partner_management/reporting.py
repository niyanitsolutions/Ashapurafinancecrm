"""Read models over canonical referrals, Loan Cases and the existing ledger."""

from app.utils.helpers import to_object_id


def referral_pipeline(query):
    return [{"$match": query}, {"$addFields": {"application_id_string": {"$toString": "$_id"}}},
            {"$lookup": {"from": "application_workflows", "localField": "application_id_string", "foreignField": "application_id", "as": "cases"}},
            {"$addFields": {"case": {"$arrayElemAt": ["$cases", 0]}}}]


async def portal_metrics(db, partner_id=None):
    query = {"is_deleted": False, "partner_attribution.partner_id": {"$exists": True}}
    ledger_query = {"is_deleted": False}
    if partner_id:
        query["partner_attribution.partner_id"] = partner_id
        ledger_query["partner_id"] = partner_id
    pipeline = referral_pipeline(query)
    pipeline += [{"$group": {"_id": {"referral": "$partner_attribution.state", "case": "$case.current_status"}, "count": {"$sum": 1}}}]
    counts = {"total_referrals": 0, "draft_referrals": 0, "submitted_referrals": 0, "under_review": 0, "document_collection": 0, "approved_applications": 0, "disbursed_loans": 0, "rejected_applications": 0}
    async for row in db.applications.aggregate(pipeline):
        state = row["_id"].get("referral")
        case = row["_id"].get("case")
        count = row["count"]
        counts["total_referrals"] += count
        if state == "draft":
            counts["draft_referrals"] += count
        else:
            counts["submitted_referrals"] += count
        if case == "disbursed":
            counts["disbursed_loans"] += count
        elif case == "rejected":
            counts["rejected_applications"] += count
        elif case == "send_for_disbursement":
            counts["approved_applications"] += count
        elif state == "submitted_to_afs" and case in {None, "new_customer", "documents_pending"}:
            counts["document_collection"] += count
        elif state != "draft":
            counts["under_review"] += count
    financial = {"earned_minor": 0, "pending_approval_minor": 0, "payable_minor": 0, "paid_minor": 0, "adjustments_minor": 0, "eligible_disbursed_minor": 0}
    from app.features.referral_partner_management.finance import PartnerFinance

    finance = PartnerFinance(db)
    valid_ids = []
    async for ledger in db.commission_entries.find(ledger_query):
        if await finance.ledger_application(ledger):
            valid_ids.append(ledger["_id"])
    ledger_query = {**ledger_query, "_id": {"$in": valid_ids}}
    projection = {"earned": {"$ifNull": ["$earned_minor", {"$multiply": ["$commission_amount", 100]}]},
                  "approved": {"$ifNull": ["$approved_minor", {"$cond": [{"$in": ["$status", ["approved", "paid"]]}, {"$multiply": ["$commission_amount", 100]}, 0]}]},
                  "paid": {"$ifNull": ["$paid_minor", {"$cond": [{"$eq": ["$status", "paid"]}, {"$multiply": ["$commission_amount", 100]}, 0]}]}, "on_hold": 1}
    async for row in db.commission_entries.aggregate([{"$match": ledger_query}, {"$project": projection}, {"$group": {"_id": None, "earned": {"$sum": "$earned"}, "approved": {"$sum": "$approved"}, "paid": {"$sum": "$paid"}, "payable": {"$sum": {"$cond": ["$on_hold", 0, {"$subtract": ["$approved", "$paid"]}]}}}}]):
        financial.update(earned_minor=round(row["earned"]), pending_approval_minor=round(row["earned"] - row["approved"]), payable_minor=round(row["payable"]), paid_minor=round(row["paid"]))
    adjustment_query = {**ledger_query, "portal_ledger": True}
    async for row in db.commission_entries.aggregate([{"$match": adjustment_query}, {"$unwind": "$decisions"}, {"$match": {"decisions.action": "adjust"}}, {"$group": {"_id": None, "amount": {"$sum": "$decisions.amount_minor"}}}]):
        financial["adjustments_minor"] = row["amount"]
    # Financial base comes from confirmed Loan Case events, including events with
    # a missing rule. Summing ledger bases would omit those real disbursements.
    case_query = {"case_type": "loan", "is_deleted": False, "loan_details.partner_disbursements.partner_id": {"$exists": True}}
    if partner_id:
        case_query["loan_details.partner_disbursements.partner_id"] = partner_id
    counts["disbursed_loans"] = 0
    async for case in db.application_workflows.find(case_query):
        application = await db.applications.find_one({"_id": to_object_id(case["application_id"])})
        amount = 0
        for event in (case.get("loan_details") or {}).get("partner_disbursements", []):
            if not event.get("partner_id") or not event.get("referral_id"):
                continue
            if partner_id and event.get("partner_id") != partner_id:
                continue
            if await finance.referral_attribution(application, partner_id=event.get("partner_id"), referral_id=event.get("referral_id")):
                amount += event["amount_minor"]
        if amount:
            financial["eligible_disbursed_minor"] += amount
            counts["disbursed_loans"] += 1
    result = {**counts, **financial}
    result["canonical_referrals"] = counts["total_referrals"]
    result["historical_referral_leads"] = await db.referral_leads.count_documents({"is_deleted": False, **({"partner_id": partner_id} if partner_id else {})})
    result["total_referrals"] += result["historical_referral_leads"]
    result["outstanding_minor"] = financial["earned_minor"] - financial["paid_minor"]
    result["open_commission_exceptions"] = await db.partner_exceptions.count_documents({"status": "open", "kind": "commission_rule_or_attribution", "is_deleted": False, **({"partner_id": partner_id} if partner_id else {})})
    if not partner_id:
        result["partner_counts"] = {}
        async for row in db.referral_partners.aggregate([{"$match": {"is_deleted": False}}, {"$group": {"_id": {"account": "$approval_status", "kyc": {"$ifNull": ["$kyc_status", "pending"]}}, "count": {"$sum": 1}}}]):
            key = row["_id"]["account"] + ":" + row["_id"]["kyc"]
            result["partner_counts"][key] = row["count"]
        result["total_partners"] = sum(result["partner_counts"].values())
        result["open_exceptions"] = await db.partner_exceptions.count_documents({"status": "open", "is_deleted": False})
    return result


async def referral_report(db, query, skip, limit, *, case_status=None, commission_status=None):
    pipeline = referral_pipeline(query)
    if case_status:
        pipeline.append({"$match": {"case.current_status": case_status}})
    if commission_status:
        pipeline += [{"$addFields": {"case_id_string": {"$toString": "$case._id"}}},
                     {"$lookup": {"from": "commission_entries", "localField": "case_id_string", "foreignField": "case_id", "as": "ledger_rows"}},
                     {"$addFields": {"ledger": {"$ifNull": [{"$arrayElemAt": ["$ledger_rows", 0]}, None]}}}]
        earned = {"$ifNull": ["$ledger.earned_minor", 0]}
        approved = {"$ifNull": ["$ledger.approved_minor", 0]}
        paid = {"$ifNull": ["$ledger.paid_minor", 0]}
        filters = {
            "none": {"ledger": None}, "on_hold": {"ledger.on_hold": True},
            "pending_approval": {"ledger.on_hold": {"$ne": True}, "$expr": {"$gt": [earned, approved]}},
            "payable": {"ledger.on_hold": {"$ne": True}, "$expr": {"$gt": [approved, paid]}},
            "paid": {"$expr": {"$and": [{"$gt": [earned, 0]}, {"$eq": [earned, paid]}]}},
            "adjusted": {"ledger.decisions.action": "adjust"},
            "reversed": {"ledger.decisions.action": "adjust", "$expr": {"$eq": [earned, 0]}},
        }
        pipeline.append({"$match": filters[commission_status]})
    counts = await db.applications.aggregate([*pipeline, {"$count": "total"}]).to_list(1)
    total = counts[0]["total"] if counts else 0
    rows = await db.applications.aggregate([*pipeline, {"$sort": {"created_at": -1}}, {"$skip": skip}, {"$limit": limit}, {"$project": {"form_data": 0, "pending_profile": 0, "cases": 0}}]).to_list(limit)
    products = {str(row["_id"]): row["name"] async for row in db.loan_products.find({"_id": {"$in": [to_object_id(item["product_id"]) for item in rows]}}, {"name": 1})}
    customers = {str(row["_id"]): row["full_name"] async for row in db.customers.find({"_id": {"$in": [to_object_id(item["customer_id"]) for item in rows if item.get("customer_id")]}}, {"full_name": 1})}
    partners = {str(row["_id"]): row["full_name"] async for row in db.referral_partners.find({"_id": {"$in": [to_object_id(item["partner_attribution"]["partner_id"]) for item in rows]}}, {"full_name": 1})}
    ledger = {row["case_id"]: row async for row in db.commission_entries.find({"case_id": {"$in": [str(item["case"]["_id"]) for item in rows if item.get("case")]}, "is_deleted": False}, {"earned_minor": 1, "approved_minor": 1, "paid_minor": 1, "case_id": 1, "on_hold": 1})}
    result = []
    for row in rows:
        case = row.get("case") or {}
        amounts = ledger.get(str(case.get("_id")), {})
        result.append({"application_id": str(row["_id"]), "application_code": row["application_code"], "version": row["version"], "partner_id": row["partner_attribution"]["partner_id"],
                       "partner_name": partners.get(row["partner_attribution"]["partner_id"]), "customer_name": customers.get(row.get("customer_id")), "product_name": products.get(row["product_id"]),
                       "origin": row["partner_attribution"]["origin"], "submission_mode": row["partner_attribution"]["submission_mode"], "created_at": row["created_at"],
                       "referral_status": row["partner_attribution"]["state"], "application_status": case.get("current_status"), "case_id": str(case["_id"]) if case else None,
                       "eligible_disbursed_minor": sum(item["amount_minor"] for item in (case.get("loan_details") or {}).get("partner_disbursements", [])),
                       "earned_minor": amounts.get("earned_minor", 0), "approved_minor": amounts.get("approved_minor", 0), "paid_minor": amounts.get("paid_minor", 0), "on_hold": amounts.get("on_hold", False)})
    return result, total


async def referral_groups(db, group_by, skip, limit):
    query = {"is_deleted": False, "partner_attribution.partner_id": {"$exists": True}}
    field = "$partner_attribution.partner_id" if group_by == "partner" else "$product_id"
    pipeline = referral_pipeline(query) + [
        {"$unwind": {"path": "$case.loan_details.partner_disbursements", "preserveNullAndEmptyArrays": True}},
        {"$group": {"_id": "$_id", "group_id": {"$first": field}, "case_status": {"$first": "$case.current_status"}, "confirmed_minor": {"$sum": "$case.loan_details.partner_disbursements.amount_minor"}}},
        {"$group": {"_id": "$group_id", "referrals": {"$sum": 1}, "disbursed_loans": {"$sum": {"$cond": [{"$eq": ["$case_status", "disbursed"]}, 1, 0]}}, "eligible_disbursed_minor": {"$sum": "$confirmed_minor"}}},
    ]
    counted = await db.applications.aggregate([*pipeline, {"$count": "total"}]).to_list(1)
    rows = await db.applications.aggregate([*pipeline, {"$sort": {"referrals": -1, "_id": 1}}, {"$skip": skip}, {"$limit": limit}]).to_list(limit)
    collection = db.referral_partners if group_by == "partner" else db.loan_products
    label = "full_name" if group_by == "partner" else "name"
    names = {str(item["_id"]): item.get(label, "Unavailable") async for item in collection.find({"_id": {"$in": [to_object_id(row["_id"]) for row in rows]}}, {label: 1})}
    return [{"id": row["_id"], "name": names.get(row["_id"], "Historical record"), **{key: value for key, value in row.items() if key != "_id"}} for row in rows], counted[0]["total"] if counted else 0
