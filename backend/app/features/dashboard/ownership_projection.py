"""Aggregation counterpart of OwnershipReadBatch.project for dashboard grouping.

No assignments are written. Exact identity references, legacy conflict detection,
registration ownership and operational transfer exceptions match the existing
customer read model. Oracle tests compare this projection with that read model.
"""


def oid(value):
    return {"$convert": {"input": value, "to": "objectId", "onError": None, "onNull": None}}


def first(field, default=None):
    return {"$ifNull": [{"$first": field}, default]}


def null(field):
    return {"$ifNull": [field, None]}


def ownership_stages():
    related = {"$or": [
        {"$and": [{"$ne": ["$$cid", None]}, {"$eq": ["$customer_id", "$$cid"]}]},
        {"$and": [{"$eq": [null("$customer_id"), None]}, {"$ne": ["$$uid", None]}, {"$eq": ["$user_id", "$$uid"]}]},
    ]}
    return [
        {"$lookup": {"from": "customers", "let": {"cid": null("$customer_id"), "uid": null("$user_id")},
            "pipeline": [{"$match": {"is_deleted": False, "$expr": {"$cond": [
                {"$ne": ["$$cid", None]}, {"$eq": ["$_id", oid("$$cid")]},
                {"$and": [{"$ne": ["$$uid", None]}, {"$eq": ["$user_id", "$$uid"]}]},
            ]}}}, {"$limit": 2}, {"$project": {"user_id": 1, "primary_employee_id": 1, "converted_from_lead_id": 1}}], "as": "_owners_profiles"}},
        {"$set": {"_owners_customer": first("$_owners_profiles")}},
        {"$set": {"_owners_uid": {"$ifNull": ["$_owners_customer.user_id", null("$user_id")]}, "_owners_cid": {"$convert": {"input": "$_owners_customer._id", "to": "string", "onError": None, "onNull": None}}}},
        {"$lookup": {"from": "users", "let": {"uid": oid("$_owners_uid")}, "pipeline": [{"$match": {"is_deleted": False, "$expr": {"$eq": ["$_id", "$$uid"]}}}, {"$project": {"role": 1, "registration_primary_employee_id": 1}}], "as": "_owners_users"}},
        {"$set": {"_owners_user": first("$_owners_users")}},
        {"$set": {"_owners_fixed": {"$ifNull": ["$_owners_customer.primary_employee_id", null("$_owners_user.registration_primary_employee_id")]},
            "_owners_known": {"$or": [{"$ne": ["$_owners_customer", None]}, {"$eq": ["$_owners_user.role", "customer"]}]},
            "_owners_invalid": {"$or": [
                {"$gt": [{"$size": "$_owners_profiles"}, 1]},
                {"$and": [{"$ne": [null("$customer_id"), None]}, {"$eq": ["$_owners_customer", None]}]},
                {"$and": [{"$ne": [null("$customer_id"), None]}, {"$ne": [null("$user_id"), None]}, {"$ne": ["$user_id", "$_owners_customer.user_id"]}]},
            ]}}},
        {"$lookup": {"from": "applications", "let": {"cid": "$_owners_cid", "uid": "$_owners_uid", "known": "$_owners_known", "fixed": "$_owners_fixed"}, "pipeline": [
            {"$match": {"is_deleted": False, "$expr": {"$and": ["$$known", related, {"$or": [
                {"$eq": ["$$fixed", None]},
                {"$and": [{"$ne": [null("$customer_id"), None]}, {"$ne": [null("$user_id"), None]}, {"$ne": ["$user_id", "$$uid"]}]},
            ]}]}}},
            {"$group": {"_id": None, "owners": {"$addToSet": "$assigned_to"}, "ids": {"$addToSet": {"$toString": "$_id"}}, "leads": {"$addToSet": "$lead_id"},
                "invalid": {"$max": {"$cond": [{"$and": [{"$ne": [null("$customer_id"), None]}, {"$ne": [null("$user_id"), None]}, {"$ne": ["$user_id", "$$uid"]}]}, 1, 0]}}}},
        ], "as": "_owners_apps"}},
        {"$set": {"_owners_apps": first("$_owners_apps", {"owners": [], "ids": [], "leads": [], "invalid": 0})}},
        {"$lookup": {"from": "leads", "let": {"cid": "$_owners_cid", "uid": "$_owners_uid", "fixed": "$_owners_fixed", "known": "$_owners_known", "leads": {"$setUnion": ["$_owners_apps.leads", [{"$ifNull": ["$_owners_customer.converted_from_lead_id", None]}]]}}, "pipeline": [
            {"$match": {"is_deleted": False, "$expr": {"$and": ["$$known", {"$eq": ["$$fixed", None]}, {"$or": [
                {"$and": [{"$ne": ["$$cid", None]}, {"$eq": ["$customer_id", "$$cid"]}]},
                {"$in": [{"$toString": "$_id"}, "$$leads"]},
                {"$and": [{"$eq": ["$$cid", None]}, {"$eq": [null("$customer_id"), None]}, {"$eq": ["$user_id", "$$uid"]}]},
            ]}]}}}, {"$group": {"_id": None, "owners": {"$addToSet": "$assigned_to"}}},
        ], "as": "_owners_leads"}},
        {"$lookup": {"from": "application_workflows", "let": {"ids": "$_owners_apps.ids", "cid": "$_owners_cid", "fixed": "$_owners_fixed"}, "pipeline": [
            {"$match": {"is_deleted": False, "case_type": "loan", "$expr": {"$and": [{"$eq": ["$$fixed", None]}, {"$ne": ["$$cid", None]}, {"$in": ["$application_id", "$$ids"]}]}}},
            {"$group": {"_id": None, "owners": {"$addToSet": "$assigned_to"}}},
        ], "as": "_owners_cases"}},
        {"$set": {"_owners_candidates": {"$setDifference": [{"$setUnion": ["$_owners_apps.owners", first("$_owners_leads.owners", []), first("$_owners_cases.owners", [])]}, [None, ""]]}}},
        {"$set": {"_owners_conflict": {"$or": ["$_owners_invalid", {"$gt": ["$_owners_apps.invalid", 0]}, {"$and": [{"$eq": ["$_owners_fixed", None]}, {"$gt": [{"$size": "$_owners_candidates"}, 1]}]}]}}},
        {"$set": {"assigned_to": {"$cond": ["$_owners_conflict", None, {"$cond": [
            {"$or": [{"$not": ["$_owners_known"]}, {"$and": [{"$ne": [null("$active_work_transfer_id"), None]}, {"$eq": ["$assignment_origin", "employee_transfer"]}]}]}, null("$assigned_to"),
            {"$ifNull": ["$_owners_fixed", {"$cond": [{"$eq": [{"$size": "$_owners_candidates"}, 1]}, {"$first": "$_owners_candidates"}, None]}]},
        ]}]}}},
    ]
