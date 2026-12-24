"""Customer-grouped, server-paginated Document Collection read model.

The pipeline scopes before joining, filters before grouping, and never repairs data.
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.config.database import get_database
from app.core.exceptions import ConflictError
from app.core.response import ApiResponse
from app.features.access_control.permission_engine import require_permission
from app.features.auth.models import User
from app.features.customer.identity_name import mongo_application_name
from app.features.leads.constants import LeadStage
from app.features.leads.service import LeadService
from app.utils.helpers import to_object_id

router = APIRouter()
Db = Annotated[AsyncIOMotorDatabase[Any], Depends(get_database)]
Actor = Annotated[User, require_permission("leads", "leads", "view")]


class CollectionFilters(BaseModel):
    search: str = Field(default="", max_length=120)
    customer_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    assigned_to: str | None = None
    assigned_by: str | None = None
    assigned_from: date | None = None
    assigned_until: date | None = None
    product_id: str | None = None
    product_category: str | None = None
    application_status: str | None = None
    created_from: date | None = None
    created_until: date | None = None
    source_id: str | None = None
    branch_id: str | None = None
    follow_up_from: date | None = None
    follow_up_until: date | None = None
    overdue: bool = False
    follow_up_status: str | None = None
    follow_up_employee: str | None = None
    document_status: str | None = None
    designation_id: str | None = None
    customer_status: str | None = None
    bank_id: str | None = None


def lookup(collection: str, local: str, alias: str) -> list[dict[str, Any]]:
    return lookups((collection, local, alias))


def lookups(*joins: tuple[str, str, str]) -> list[dict[str, Any]]:
    """Batch independent joins to stay within the production 50-stage limit.

    Resolve aliases together only after all lookups. Joins whose local field uses
    another alias must remain in a later batch.
    """
    return [
        {
            "$set": {
                ("_join" if len(joins) == 1 else "_join_" + alias): {
                    "$convert": {
                        "input": "$" + local,
                        "to": "objectId",
                        "onError": None,
                        "onNull": None,
                    }
                }
                for _, local, alias in joins
            }
        },
        *({
            "$lookup": {
                "from": collection,
                "localField": "_join" if len(joins) == 1 else "_join_" + alias,
                "foreignField": "_id",
                "as": alias,
            }
        } for collection, _, alias in joins),
        {"$set": {alias: {"$arrayElemAt": ["$" + alias, 0]} for _, _, alias in joins}},
    ]


def date_range(start: date | None, end: date | None) -> dict[str, datetime]:
    result = {}
    if start:
        result["$gte"] = datetime.combine(start, datetime.min.time(), UTC) - timedelta(
            hours=5, minutes=30
        )
    if end:
        result["$lt"] = datetime.combine(
            end + timedelta(days=1), datetime.min.time(), UTC
        ) - timedelta(hours=5, minutes=30)
    return result


def draft_mobile() -> dict[str, Any]:
    """Display-only draft contact; never join identities or update verified mobile."""
    value: Any = {
        "$ifNull": [
            "$customer.mobile",
            {"$ifNull": ["$lead.mobile", "$account.mobile"]},
        ]
    }
    keys = {
        "$map": {
            "input": {
                "$filter": {
                    "input": {"$ifNull": ["$schema.fields", []]},
                    "as": "field",
                    "cond": {"$ne": ["$$field.hidden", True]},
                }
            },
            "as": "field",
            "in": "$$field.key",
        }
    }
    for key in reversed(
        ("mobile", "mobile_number", "mobile_number_linked_with_bank_account")
    ):
        contact = "$form_data." + key
        valid = {
            "$regexMatch": {
                "input": {
                    "$convert": {
                        "input": contact,
                        "to": "string",
                        "onError": "",
                        "onNull": "",
                    }
                },
                "regex": r"^[6-9][0-9]{9}$",
            }
        }
        value = {
            "$cond": [
                {"$and": [{"$eq": ["$status", "draft"]}, {"$in": [key, keys]}, valid]},
                contact,
                value,
            ]
        }
    return value


def registration_rows() -> dict[str, Any]:
    """Unassigned, read-only accounts, scoped by the caller before unioning."""
    return {
        "$unionWith": {
            "coll": "users",
            "pipeline": [
                {
                    "$match": {
                        "role": "customer",
                        "status": "active",
                        "is_deleted": False,
                        "is_mobile_verified": True,
                        "registration_method": "mobile_pin",
                    }
                },
                {"$set": {"user_id": {"$toString": "$_id"}}},
                {
                    "$lookup": {
                        "from": "applications",
                        "let": {"uid": "$user_id"},
                        "pipeline": [
                            {"$match": {"$expr": {"$eq": ["$user_id", "$$uid"]}}},
                            {"$limit": 1},
                            {"$project": {"_id": 1}},
                        ],
                        "as": "registered_apps",
                    }
                },
                {"$match": {"registered_apps.0": {"$exists": False}}},
                {
                    "$lookup": {
                        "from": "leads",
                        "let": {"uid": "$user_id"},
                        "pipeline": [
                            {
                                "$match": {
                                    "is_deleted": False,
                                    "stage": "document_collection",
                                    "$expr": {"$eq": ["$user_id", "$$uid"]},
                                }
                            },
                            {"$limit": 1},
                        ],
                        "as": "registered_leads",
                    }
                },
                {"$match": {"registered_leads.0": {"$exists": False}}},
                # Whitelist only list metadata. Auth secrets never enter downstream facets.
                {
                    "$project": {
                        "user_id": 1,
                        "created_at": 1,
                        "is_deleted": 1,
                        "submission_source": "$registration_source",
                        "record_kind": {"$literal": "account"},
                        "assigned_to": {"$literal": None},
                        "status": {"$literal": "not_recorded"},
                    }
                },
            ],
        }
    }


async def pipeline(
    db: AsyncIOMotorDatabase[Any], actor: User, f: CollectionFilters, *, filter_choices: bool = False,
    decorate: bool = True, record_ids: dict[str, list] | None = None,
) -> list[dict[str, Any]]:
    assigned, _ = await LeadService(db)._scope_query(
        actor, f.assigned_to, LeadStage.DOCUMENT_COLLECTION
    )
    match: dict[str, Any] = {"is_deleted": False, "status": {"$in": ["draft", "submitted"]}}
    if assigned:
        # Use the same actor-derived employee scope as the existing intake list.
        match["assigned_to"] = None if assigned == "__unassigned__" else assigned
    from app.features.customer.repository import ApplicationRepository
    from app.features.leads.repository import LeadRepository

    match = await ApplicationRepository(db)._ownership_scope(match)
    if record_ids is not None:
        match["_id"] = {"$in": record_ids.get("application", [])}
    p: list[dict[str, Any]] = [{"$match": match}]
    lead_match = {"is_deleted": False, "stage": "document_collection"}
    if assigned:
        lead_match["assigned_to"] = None if assigned == "__unassigned__" else assigned
    lead_match = await LeadRepository(db)._ownership_scope(lead_match)
    if record_ids is not None:
        lead_match["_id"] = {"$in": record_ids.get("lead", [])}
    p += [
        {
            "$unionWith": {
                "coll": "leads",
                "pipeline": [
                    {"$match": lead_match},
                    {"$set": {"record_id": {"$toString": "$_id"}}},
                    {
                        "$lookup": {
                            "from": "applications",
                            "let": {
                                "lid": "$record_id",
                                "cid": "$customer_id",
                                "pid": "$product_id",
                            },
                            "pipeline": [
                                {
                                    "$match": {
                                        "is_deleted": False,
                                        "$expr": {
                                            "$or": [
                                                {"$eq": ["$lead_id", "$$lid"]},
                                                {
                                                    "$and": [
                                                        {"$ne": ["$$cid", None]},
                                                        {"$eq": ["$customer_id", "$$cid"]},
                                                        {"$eq": ["$product_id", "$$pid"]},
                                                    ]
                                                },
                                            ]
                                        },
                                    }
                                },
                                {"$limit": 1},
                                {"$project": {"_id": 1}},
                            ],
                            "as": "linked_apps",
                        }
                    },
                    {"$match": {"linked_apps.0": {"$exists": False}}},
                    {
                        "$set": {
                            "lead_id": "$record_id",
                            "record_kind": "lead",
                            "application_code": "$lead_code",
                            "status": "draft",
                        }
                    },
                ],
            }
        }
    ]
    if (not assigned or assigned == "__unassigned__") and await LeadService(db)._has_broad_visibility(actor):
        registration = registration_rows()
        if record_ids is not None:
            registration["$unionWith"]["pipeline"][0]["$match"]["_id"] = {"$in": record_ids.get("account", [])}
        p.append(registration)
    from app.features.employee_transfers.placement import placement_stages

    # Union branches have now established their original status/product values.
    # Reject row-local filter misses before joins; identity/ownership and every
    # original final predicate still execute before grouping and pagination.
    early = {
        field: getattr(f, field)
        for field in ("product_id", "product_category", "application_status")
        if getattr(f, field)
    }
    if "application_status" in early:
        early["status"] = early.pop("application_status")
    created = date_range(f.created_from, f.created_until)
    if created:
        early["created_at"] = created
    if early:
        p.append({"$match": early})
    p += await placement_stages(db)
    lead_join = lookup("leads", "lead_id", "lead")
    lead_join[0]["$set"]["record_id"] = {"$toString": "$_id"}
    p += lead_join
    p += [
        {
            "$lookup": {
                "from": "application_workflows",
                "localField": "record_id",
                "foreignField": "application_id",
                "as": "cases",
            }
        },
        {
            "$match": {
                "cases": {
                    "$not": {
                        "$elemMatch": {
                            "is_deleted": False,
                            "$or": [
                                {"moved_to_loan_management_at": {"$ne": None}},
                                {"case_type": "insurance", "current_status": {"$ne": "fresh_lead"}},
                            ],
                        }
                    }
                }
            }
        },
        {
            "$match": {
                "$or": [
                    {"lead_id": None},
                    {"lead.stage": "document_collection", "lead.is_deleted": False},
                ]
            }
        },
    ]
    p += lookups(("customers", "customer_id", "customer"), ("users", "user_id", "account"))
    # Resolve a missing profile reference only through a unique exact user link.
    p += [{"$lookup": {"from": "customers", "let": {"uid": "$user_id", "missing_profile": {"$eq": [{"$ifNull": ["$customer_id", None]}, None]}},
                       "pipeline": [{"$match": {"is_deleted": False, "$expr": {"$and": [
                           "$$missing_profile",
                           {"$ne": [{"$ifNull": ["$$uid", None]}, None]},
                           {"$eq": ["$user_id", "$$uid"]}]}}}, {"$limit": 2}],
                       "as": "user_customers"}},
          {"$set": {"customer": {"$cond": [{"$and": [
              {"$eq": [{"$ifNull": ["$customer_id", None]}, None]},
              {"$eq": [{"$size": "$user_customers"}, 1]}]},
              {"$first": "$user_customers"}, "$customer"]}}}]

    # A mismatched reference must not expose the other customer's contact/identity.
    p += [
        {
            "$set": {
                "account": {"$cond": [{"$and": [{"$eq": ["$account.role", "customer"]}, {"$ne": ["$account.is_deleted", True]}]}, "$account", None]},
                "customer": {
                    "$cond": [
                        {
                            "$and": [
                                {
                                    "$or": [
                                        {"$eq": ["$customer.user_id", "$user_id"]},
                                        {
                                            "$and": [
                                                {"$eq": ["$record_kind", "lead"]},
                                                {
                                                    "$eq": [
                                                        "$customer.converted_from_lead_id",
                                                        "$record_id",
                                                    ]
                                                },
                                            ]
                                        },
                                    ]
                                },
                                {"$ne": ["$customer.is_deleted", True]},
                            ]
                        },
                        "$customer",
                        None,
                    ]
                }
            }
        }
    ]
    joins = []
    if decorate or filter_choices or f.branch_id or f.designation_id:
        joins.append(("employees", "assigned_to", "employee"))
    if decorate or filter_choices:
        joins += [("loan_products", "product_id", "loan_product"), ("insurance_products", "product_id", "insurance_product")]
    if decorate:
        joins.append(("referral_partners", "partner_attribution.partner_id", "referral_partner"))
    if joins:
        p += lookups(*joins)
    p += [
        *([{
            "$lookup": {
                "from": "application_documents",
                "localField": "record_id",
                "foreignField": "application_id",
                "as": "documents",
            }
        }] if f.document_status else []),
        {
            "$lookup": {
                "from": "daily_follow_ups",
                "localField": "record_id",
                "foreignField": "application_id",
                "as": "followups",
                # These joins are filter/placement metadata, not detail records.
                # Keep history sources for placement, without copying comments,
                # financial payloads and full audit snapshots into every row.
                "pipeline": [{"$project": {
                    "is_deleted": 1, "history.source": 1, "status": 1,
                    "assigned_to": 1, "due_date": 1, "banks": 1,
                }}],
            }
        },
        {
            "$set": {
                **({"documents": {
                    "$filter": {
                        "input": "$documents",
                        "as": "doc",
                        "cond": {
                            "$and": [
                                {"$ne": ["$$doc.is_deleted", True]},
                                {"$ne": ["$$doc.is_current", False]},
                                {"$ne": ["$$doc.document_status", "not_available"]},
                            ]
                        },
                    }
                }} if f.document_status else {}),
                "followups": {
                    "$filter": {
                        "input": "$followups",
                        "as": "follow",
                        "cond": {"$ne": ["$$follow.is_deleted", True]},
                    }
                },
            }
        },
    ]
    if decorate or f.search.strip() or f.document_status == "missing":
        p += lookup("application_form_definitions", "form_definition_id", "schema")
    needs_assignment_history = filter_choices or bool(f.assigned_by or f.assigned_from or f.assigned_until)
    p += [
        {
            "$set": {
                "name": {"$cond": [{"$eq": ["$record_kind", "account"]}, "Name unavailable", mongo_application_name(prefer_draft=True) if decorate or f.search.strip() else "$customer.full_name"]},
                "mobile": draft_mobile() if decorate or f.search.strip() else {"$ifNull": ["$customer.mobile", "$account.mobile"]},
                "account_status": {"$switch": {"branches": [{"case": {"$eq": ["$record_kind", "account"]}, "then": None}, {"case": {"$and": [{"$eq": ["$status", "draft"]}, {"$ne": [{"$ifNull": ["$record_kind", "application"]}, "lead"]}]}, "then": "draft"}], "default": "$customer.status"}},
                "product_name": {"$ifNull": ["$loan_product.name", "$insurance_product.name"]},
                "group_key": {
                    "$cond": [
                        {"$ne": [{"$ifNull": ["$customer._id", None]}, None]},
                        {"$toString": "$customer._id"},
                        {"$cond": [{"$ne": [{"$ifNull": ["$account._id", None]}, None]}, {"$concat": ["account:", {"$toString": "$account._id"}]}, {"$concat": ["application:", "$record_id"]}]},
                    ]
                },
                "assigned_at": {"$ifNull": ["$assigned_at", "$lead.assigned_at"]},
                "assigned_by": {"$ifNull": ["$assigned_by", "$lead.assigned_by"]},
            }
        }
    ]
    p += [
        {
            "$lookup": {
                "from": "audit_logs",
                "let": {"rid": "$record_id", "needs_history": {"$or": [
                    {"$eq": [{"$ifNull": ["$assigned_by", None]}, None]},
                    {"$eq": [{"$ifNull": ["$assigned_at", None]}, None]},
                ]}},
                "pipeline": [
                    {
                        "$match": {
                            "event_type": {
                                "$in": [
                                    "application_assigned",
                                    "crm_auto_assigned",
                                    "crm_bulk_assigned",
                                ]
                            },
                            "$expr": {"$and": ["$$needs_history", {
                                "$or": [
                                    {"$eq": ["$metadata.application_id", "$$rid"]},
                                    {
                                        "$and": [
                                            {"$eq": ["$metadata.collection", "applications"]},
                                            {"$eq": ["$metadata.record_id", "$$rid"]},
                                        ]
                                    },
                                ]
                            }]},
                        }
                    },
                    {"$sort": {"created_at": -1, "_id": -1}},
                    {"$limit": 1},
                    {"$project": {"created_at": 1, "user_id": 1}},
                ],
                "as": "assignment_audit",
            }
        },
        {
            "$set": {
                "assigned_by": {
                    "$ifNull": ["$assigned_by", {"$arrayElemAt": ["$assignment_audit.user_id", 0]}]
                },
                "assigned_at": {
                    "$ifNull": [
                        "$assigned_at",
                        {"$arrayElemAt": ["$assignment_audit.created_at", 0]},
                    ]
                },
            }
        },
    ] if needs_assignment_history else []
    source_join = lookup("lead_sources", "lead.source_id", "source") if decorate or filter_choices else [{"$set": {}}]
    source_join[0]["$set"]["name"] = {"$cond": [
        {"$and": [{"$eq": ["$record_kind", "lead"]}, {"$eq": ["$name", "Name unavailable"]}]},
        {"$ifNull": ["$lead.full_name", "$name"]}, "$name",
    ]}
    p += source_join
    if filter_choices:
        p += lookups(("branches", "employee.branch_id", "branch"), ("users", "assigned_by", "assigner_user"))
    p += [
        {
            "$lookup": {
                "from": "employees",
                "localField": "assigned_by",
                "foreignField": "user_id",
                "as": "assigner_employee",
            }
        }
    ] if filter_choices else []
    criteria: dict[str, Any] = {"followups.history.source": {"$ne": "document_collection_moved"}}
    mapping = {
        "product_id": "product_id",
        "product_category": "product_category",
        "application_status": "status",
        "branch_id": "employee.branch_id",
        "assigned_by": "assigned_by",
        "designation_id": "employee.designation_id",
        "customer_status": "account_status",
    }
    for key, target in mapping.items():
        value = getattr(f, key)
        if value:
            criteria[target] = value
    if f.customer_status == "not_recorded":
        criteria["account_status"] = None
    if f.source_id:
        if f.source_id.startswith("submission:"):
            criteria["submission_source"] = f.source_id.removeprefix("submission:")
            criteria["lead.source_id"] = None
        else:
            criteria["lead.source_id"] = f.source_id
    if f.customer_id:
        criteria["group_key"] = f.customer_id.lower()
    for target, start, end in [
        ("created_at", f.created_from, f.created_until),
        ("assigned_at", f.assigned_from, f.assigned_until),
    ]:
        bounds = date_range(start, end)
        if bounds:
            criteria[target] = bounds
    follow: dict[str, Any] = {}
    if f.follow_up_status:
        follow["status"] = f.follow_up_status
    if f.follow_up_employee:
        follow["assigned_to"] = f.follow_up_employee
    follow_dates = date_range(f.follow_up_from, f.follow_up_until)
    if f.overdue:
        follow_dates["$lt"] = datetime.now(UTC)
    if follow_dates:
        follow["due_date"] = follow_dates
    if follow:
        criteria["followups"] = {"$elemMatch": follow}
    if f.bank_id:
        criteria["followups.banks.option_id"] = f.bank_id
    if f.document_status in {"pending", "verified", "rejected"}:
        criteria["documents.verification_status"] = f.document_status
    elif f.document_status == "submitted":
        criteria["documents.0"] = {"$exists": True}
    elif f.document_status == "missing":
        p += [
            {
                "$set": {
                    "missing_required": {
                        "$setDifference": [
                            {
                                "$map": {
                                    "input": {
                                        "$filter": {
                                            "input": {
                                                "$ifNull": ["$schema.required_documents", []]
                                            },
                                            "as": "req",
                                            "cond": {"$eq": ["$$req.required", True]},
                                        }
                                    },
                                    "as": "req",
                                    "in": "$$req.document_type_id",
                                }
                            },
                            {
                                "$map": {
                                    "input": "$documents",
                                    "as": "doc",
                                    "in": "$$doc.document_type_id",
                                }
                            },
                        ]
                    }
                }
            }
        ]
        criteria["missing_required.0"] = {"$exists": True}
    if f.search.strip():
        pattern = {"$regex": re.escape(f.search.strip()), "$options": "i"}
        criteria["$or"] = [
            {key: pattern}
            for key in [
                "name",
                "customer.customer_code",
                "application_code",
                "lead.lead_code",
                "customer.mobile",
                "customer.email",
                "mobile",
                "pending_profile.email",
            ]
        ]
    if criteria:
        p += [{"$match": criteria}]
    # Keep the deployment's existing stage budget when adding transfer placement.
    compact = []
    for stage in p:
        if "$match" in stage and compact and "$match" in compact[-1]:
            compact[-1] = {"$match": {"$and": [compact[-1]["$match"], stage["$match"]]}}
        else:
            compact.append(stage)
    return compact


@router.get("/document-collection/grouped")
async def grouped(
    db: Db,
    actor: Actor,
    filters: Annotated[CollectionFilters, Depends()],
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=200),
    group_key: str | None = Query(None, max_length=80),
) -> ApiResponse[dict[str, Any]]:
    # Eligibility, search and grouping still examine the entire permitted cohort.
    # Display-only joins are hydrated only for the selected page, never used to
    # limit search or change customer/application counts.
    p = await pipeline(db, actor, filters, decorate=False)
    if group_key:
        p += [
            {"$match": {"group_key": group_key}},
            {"$sort": {"submitted_at": -1, "created_at": -1, "_id": -1}},
            {
                "$facet": {
                    "items": [
                        {"$skip": (page - 1) * page_size},
                        {"$limit": page_size},
                        {
                            "$project": {
                                "_id": 0,
                                "id": "$record_id",
                                "record_kind": 1,
                                "lead_id": 1,
                                "lead_code": "$lead.lead_code",
                                "application_code": 1,
                                "product_name": 1,
                                "product_category": 1,
                                "status": 1,
                                "assigned_to": 1,
                                "assigned_to_name": "$employee.display_name",
                                "submitted_at": 1,
                                "created_at": 1,
                                "customer_id": {"$toString": "$customer._id"},
                                "customer_code": "$customer.customer_code",
                                "customer_name": "$name",
                                "mobile": 1,
                                "source_name": {"$cond": [{"$eq": ["$submission_source", "qr_customer"]}, "QR Customer", "$source.name"]},
                                "source_id": "$lead.source_id",
                                "submission_source": 1,
                                "customer_status": "$account_status",
                            }
                        },
                    ],
                    "count": [{"$count": "total"}],
                }
            },
        ]
    else:
        p += [
            {"$sort": {"submitted_at": -1, "created_at": -1, "_id": -1}},
            {
                "$group": {
                    "_id": "$group_key",
                    "name": {"$first": "$name"},
                    "customer_code": {"$first": "$customer.customer_code"},
                    "mobile": {"$first": "$mobile"},
                    "submission_source": {"$first": "$submission_source"},
                    "application_count": {
                        "$sum": {"$cond": [{"$in": ["$record_kind", ["lead", "account"]]}, 0, 1]}
                    },
                    "latest_submission": {"$max": "$submitted_at"},
                    "created_at": {"$max": "$created_at"},
                    "primary": {
                        "$first": {"$cond": [{"$eq": ["$record_kind", "account"]}, None, {
                            "id": "$record_id",
                            "record_kind": "$record_kind",
                            "lead_id": "$lead_id",
                            "application_code": "$application_code",
                            "product_name": "$product_name",
                            "product_category": "$product_category",
                            "status": "$status",
                            "assigned_to": "$assigned_to",
                            "assigned_to_name": "$employee.display_name",
                            "source_name": {"$cond": [{"$ne": [{"$ifNull": ["$partner_attribution.partner_id", None]}, None]}, "Referral Partner", {"$cond": [{"$eq": ["$submission_source", "qr_customer"]}, "QR Customer", "$source.name"]}]},
                            "referred_by": "$referral_partner.full_name",
                            "partner_reference": "$referral_partner.partner_code",
                            "submission_mode": "$partner_attribution.submission_mode",
                            "submission_source": "$submission_source",
                            "customer_status": "$account_status",
                            "customer_name": "$name",
                            "mobile": "$mobile",
                            "created_at": "$created_at",
                        }]}
                    },
                }
            },
            {"$sort": {"created_at": -1, "_id": -1}},
            {
                "$facet": {
                    "items": [
                        {"$skip": (page - 1) * page_size},
                        {"$limit": page_size},
                        {"$set": {"id": "$_id"}},
                        {"$unset": "_id"},
                    ],
                    "count": [{"$count": "total"}],
                }
            },
        ]
    rows = await db.applications.aggregate(p, allowDiskUse=True).to_list(1)
    data = rows[0] if rows else {"items": [], "count": []}
    page_details = [item if group_key else item.get("primary") for item in data["items"]]
    page_details = [row for row in page_details if row and row.get("id")]
    ids = {kind: [to_object_id(row["id"]) for row in page_details if (row.get("record_kind") or "application") == kind]
           for kind in ("application", "lead", "account")}
    if page_details:
        detailed = await pipeline(db, actor, filters, record_ids=ids)
        if group_key:
            formatter = p[-1]["$facet"]["items"][-1]["$project"]
            detailed.append({"$project": formatter})
        else:
            formatter = next(stage["$group"]["primary"]["$first"] for stage in p if "$group" in stage)
            detailed.append({"$project": {"_id": 0, "primary": formatter}})
        hydrated = await db.applications.aggregate(detailed, allowDiskUse=True).to_list(len(page_details))
        hydrated = [row if group_key else row["primary"] for row in hydrated]

        def detail_key(row):
            return row.get("record_kind") or "application", row["id"]

        by_id = {detail_key(row): row for row in hydrated if row}
        if set(by_id) != {detail_key(row) for row in page_details}:
            raise ConflictError("Records changed while loading. Refresh the page and retry.")
        if group_key:
            data["items"] = [by_id[detail_key(row)] for row in data["items"]]
        else:
            for item in data["items"]:
                if item.get("primary"):
                    item["primary"] = by_id[detail_key(item["primary"])]
                    item["name"] = item["primary"].get("customer_name")
                    item["mobile"] = item["primary"].get("mobile")
    from app.features.customer.ownership_reads import OwnershipReadBatch
    from app.shared.bounded_reads import selected

    details = [item if group_key else item.get("primary") for item in data["items"]]
    details = [row for row in details if row and row.get("id") and row.get("record_kind") != "account"]
    sources = {}
    for kind, collection in (("lead", "leads"), ("application", "applications")):
        ids = [to_object_id(row["id"]) for row in details if (row.get("record_kind") == "lead") == (kind == "lead")]
        if ids:
            sources.update({(kind, str(row["_id"])): row for row in await selected(db[collection], {"_id": {"$in": ids}, "is_deleted": False}, {"customer_id": 1, "user_id": 1, "assigned_to": 1, "assignment_origin": 1, "active_work_transfer_id": 1})})
    ownership = await OwnershipReadBatch(db).load(list(sources.values()))
    projected = {}
    for detail in details:
        source = sources.get(("lead" if detail.get("record_kind") == "lead" else "application", detail["id"]))
        if source and source.get("customer_id"):
            effective = ownership.project(source)
            detail["assigned_to"] = effective["assigned_to"]
            detail["assignment_review_required"] = effective["assignment_review_required"]
            projected[detail["id"]] = detail
    ids = {row.get("assigned_to") for row in projected.values()} - {None}
    employees = {str(row["_id"]): row.get("display_name") for row in await selected(db.employees, {"_id": {"$in": [to_object_id(eid) for eid in ids]}}, {"display_name": 1})} if ids else {}
    for detail in projected.values():
        detail["assigned_to_name"] = employees.get(detail.get("assigned_to"))
    return ApiResponse[dict[str, Any]].ok(
        {
            "items": data["items"],
            "total": data["count"][0]["total"] if data["count"] else 0,
            "page": page,
            "page_size": page_size,
        }
    )


@router.get("/document-collection/filter-options")
async def filter_options(db: Db, actor: Actor) -> ApiResponse[dict[str, Any]]:
    p = await pipeline(db, actor, CollectionFilters(), filter_choices=True, decorate=False)
    dimensions = {
        "product_id": ("$product_id", "$product_name"),
        "assigned_to": ("$assigned_to", "$employee.display_name"),
        "assigned_by": (
            "$assigned_by",
            {
                "$ifNull": [
                    {"$arrayElemAt": ["$assigner_employee.display_name", 0]},
                    "$assigner_user.role",
                ]
            },
        ),
        "source_id": ("$lead.source_id", "$source.name"),
        "branch_id": ("$employee.branch_id", "$branch.name"),
        "follow_up_status": ("$followups.status", "$followups.status"),
        "follow_up_employee": ("$followups.assigned_to", "$followups.assigned_to"),
        "submission_sources": ("$submission_source", "$submission_source"),
        "bank_id": ("$followups.banks.option_id", "$followups.banks.name"),
    }
    facets = {}
    for key, (value, label) in dimensions.items():
        prefix: list[dict[str, Any]] = (
            [{"$unwind": "$followups"}]
            if key in {"follow_up_status", "follow_up_employee", "bank_id"}
            else []
        )
        if key == "bank_id":
            prefix.append({"$unwind": "$followups.banks"})
        if key == "submission_sources":
            prefix.append({"$match": {"lead.source_id": None}})
        facets[key] = prefix + [
            {"$group": {"_id": value, "label": {"$first": label}}},
            {"$match": {"_id": {"$nin": [None, ""]}}},
            {"$limit": 1000},
            {"$project": {"_id": 0, "value": "$_id", "label": 1}},
        ]
    rows = await db.applications.aggregate(p + [{"$facet": facets}], allowDiskUse=True).to_list(1)
    data = rows[0] if rows else {}
    from bson import ObjectId

    from app.features.daily_operations.status_options import COMPANY, INITIAL

    actor_ids = [
        o["value"] for o in data.get("assigned_by", []) if ObjectId.is_valid(o.get("value"))
    ]
    staff = {
        str(u["_id"]): u
        async for u in db.users.find(
            {
                "_id": {"$in": [ObjectId(value) for value in actor_ids]},
                "role": {"$in": ["owner", "employee"]},
                "is_deleted": False,
            },
            {"role": 1},
        )
    }
    names = {
        e["user_id"]: e["display_name"]
        async for e in db.employees.find(
            {"user_id": {"$in": list(staff)}, "is_deleted": False},
            {"user_id": 1, "display_name": 1},
        )
    }
    names.update(
        {
            o["user_id"]: o["full_name"]
            async for o in db.owner_profiles.find(
                {"user_id": {"$in": list(staff)}, "is_deleted": False},
                {"user_id": 1, "full_name": 1},
            )
        }
    )
    data["assigned_by"] = [
        {"value": value, "label": names.get(value) or staff[value]["role"].title()}
        for value in actor_ids
        if value in staff
    ]
    follow_ids = [
        o["value"] for o in data.get("follow_up_employee", []) if ObjectId.is_valid(o.get("value"))
    ]
    data["follow_up_employee"] = [
        {"value": str(e["_id"]), "label": e["display_name"]}
        async for e in db.employees.find(
            {"_id": {"$in": [ObjectId(value) for value in follow_ids]}, "is_deleted": False},
            {"display_name": 1},
        )
    ]
    values = [o["value"] for o in data.get("follow_up_status", [])]
    catalogue = {
        o["value"]: o["name"]
        async for o in db.daily_followup_status_options.find(
            {"company_id": COMPANY, "value": {"$in": values}}, {"value": 1, "name": 1}
        )
    }
    builtins = {value: value.title() for value, _ in INITIAL}
    data["follow_up_status"] = [
        {
            "value": value,
            "label": catalogue.get(value) or builtins.get(value) or "Unavailable follow-up status",
        }
        for value in values
    ]
    sources = {
        str(o["_id"]): o["name"]
        async for o in db.lead_sources.find(
            {"is_deleted": False, "status": "active"}, {"name": 1}
        ).limit(1000)
    }
    sources.update(
        {
            o["value"]: o.get("label") or "Source unavailable"
            for o in data.get("source_id", [])
            if o["value"] not in sources
        }
    )
    data["source_id"] = [{"value": key, "label": label} for key, label in sources.items()]
    for item in data.pop("submission_sources", []):
        value = item.get("value")
        if value and value != "unknown":
            data["source_id"].append(
                {"value": "submission:" + value, "label": "QR Customer" if value == "qr_customer" else value.replace("_", " ").title()}
            )
    for key in data:
        for option in data[key]:
            if not option.get("label"):
                option["label"] = key.removesuffix("_id").replace("_", " ").title() + " unavailable"
        data[key] = sorted(data[key], key=lambda option: str(option.get("label", "")).casefold())
    return ApiResponse[dict[str, Any]].ok(data)
