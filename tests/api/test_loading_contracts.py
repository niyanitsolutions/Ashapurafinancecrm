"""Response parity for deferred decoration and shared badge count plans."""

from datetime import date

import pytest
from app.core.exceptions import ConflictError
from app.features.access_control.models import RolePermission
from app.features.daily_operations.service import DailyOperationsService
from app.features.leads.document_collection import (
    CollectionFilters,
    filter_options,
    grouped,
)
from bson import ObjectId
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_performance_endpoints import baseline_module
from test_unified_operations import seed_identity, seed_team

mock_db = mongo_fixture
partner_replica_db = replica_fixture


async def test_collection_filters_children_and_options_match_head(mock_db):
    db = mock_db
    owner, team = await seed_team(db)
    customer, app = await seed_identity(db, "Loading Contract Customer")
    eid = team[0][0].require_id()
    await db.customers.update_one(
        {"_id": ObjectId(customer.require_id())}, {"$set": {"primary_employee_id": eid}}
    )
    await db.applications.update_one(
        {"_id": ObjectId(app.require_id())},
        {
            "$set": {
                "assigned_to": eid,
                "assigned_by": owner.require_id(),
                "submission_source": "customer_portal",
            }
        },
    )
    # Exercise assignment audit fallback, including an independently matched date.
    await db.audit_logs.insert_one(
        {
            "event_type": "application_assigned",
            "user_id": owner.require_id(),
            "created_at": app.created_at,
            "metadata": {"application_id": app.require_id()},
        }
    )
    # Preserve the existing unique-user profile fallback even for older rows
    # whose customer_id was never persisted. It must not manufacture a new group.
    legacy = app.model_dump(exclude={"id"})
    legacy.update(customer_id=None, application_code="LEGACY-LOADING-CONTRACT")
    await db.applications.insert_one(legacy)
    bank = str(ObjectId())
    await db.daily_follow_ups.insert_one(
        {
            "application_id": app.require_id(),
            "is_deleted": False,
            "assigned_to": eid,
            "due_date": app.created_at,
            "status": "FOLLOW-UP PENDING",
            "banks": [{"option_id": bank, "name": "Synthetic Bank"}],
            "history": [],
            "import_key": "loading-parity-followup",
        }
    )
    await db.application_documents.insert_one(
        {
            "application_id": app.require_id(),
            "document_type_id": str(ObjectId()),
            "is_deleted": False,
            "is_current": True,
            "document_status": "available",
            "verification_status": "pending",
        }
    )
    old = baseline_module("backend/app/features/leads/document_collection.py")
    assert (await old.grouped(db, owner, CollectionFilters(), 1, 200, None)).data[
        "total"
    ] == 1
    variants = [
        {},
        {"search": "rAmEsH"},
        {"search": "9000079999"},
        {"search": "ramesh@example.com"},
        {"search": app.application_code},
        {"customer_id": customer.require_id()},
        {"product_id": app.product_id},
        {"assigned_to": eid},
        {"assigned_by": owner.require_id()},
        {"branch_id": team[0][0].branch_id},
        {"designation_id": team[0][0].designation_id},
        {"follow_up_status": "FOLLOW-UP PENDING"},
        {"follow_up_employee": eid},
        {"follow_up_from": date(2000, 1, 1)},
        {"overdue": True},
        {"bank_id": bank},
        {"assigned_from": date(2000, 1, 1)},
        {"application_status": "submitted"},
        {"customer_status": "not_recorded"},
        {"source_id": "submission:customer_portal"},
        *[
            {"document_status": value}
            for value in ["missing", "submitted", "pending", "verified", "rejected"]
        ],
    ]
    for actor in [owner, team[0][1], team[1][1]]:
        assert (await filter_options(db, actor)).data == (
            await old.filter_options(db, actor)
        ).data
        for values in variants:
            filters = CollectionFilters(**values)
            for group_key in [None, customer.require_id()]:
                expected = (
                    await old.grouped(db, actor, filters, 1, 200, group_key)
                ).data
                actual = (await grouped(db, actor, filters, 1, 200, group_key)).data
                assert actual == expected, (actor.role, values, group_key)


async def test_shared_badges_equal_individual_counts(mock_db, monkeypatch):
    owner, team = await seed_team(mock_db)
    permission = await mock_db.permissions.find_one(
        {"module": "daily_operations", "resource": "follow-ups"}
    )
    role = await mock_db.employee_roles.find_one(
        {"employee_id": team[0][0].require_id()}
    )
    grant = RolePermission(
        role_id=role["role_id"],
        permission_id=str(permission["_id"]),
        granted_actions=["view"],
    )
    await mock_db.role_permissions.insert_one(grant.model_dump(exclude={"id"}))
    service = DailyOperationsService(mock_db)
    for actor in [owner, team[0][1]]:
        calls = []
        collection_type = type(mock_db.daily_follow_ups)
        aggregate = collection_type.aggregate

        def observed(collection, plan, calls=calls, aggregate=aggregate, **kwargs):
            if collection.name == "daily_follow_ups":
                calls.append(plan)
            return aggregate(collection, plan, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(collection_type, "aggregate", observed)
            counts = await service.follow_up_totals(actor, page=1, page_size=1)
        assert len(calls) == 2  # Five workflow totals must not repeat five full scans.
        for workflow in ["normal", "reeligible", "disburse", "topup", "rejected"]:
            expected = await service.list_records(
                "follow-ups",
                actor,
                workflow=workflow,
                customer_view=workflow not in {"disburse", "topup"},
                count_only=True,
            )
            assert counts[workflow] == expected["total"]


async def test_page_hydration_conflict_is_explicit(mock_db, monkeypatch):
    from app.features.leads import document_collection as module

    owner, _ = await seed_team(mock_db)
    _, app = await seed_identity(mock_db, "Concurrent Read Customer")
    original = module.pipeline

    async def concurrent_change(*args, **kwargs):
        if kwargs.get("record_ids"):
            await mock_db.applications.update_one(
                {"_id": ObjectId(app.require_id())}, {"$set": {"is_deleted": True}}
            )
        return await original(*args, **kwargs)

    monkeypatch.setattr(module, "pipeline", concurrent_change)
    with pytest.raises(ConflictError, match="Records changed while loading"):
        await grouped(mock_db, owner, CollectionFilters(), 1, 200, None)


async def test_string_followup_index_is_additive_and_idempotent(mock_db):
    from app.features.customer.performance_indexes import INDEXES, inspect_index

    name = "perf_followup_application_string"
    assert INDEXES[name] == ("daily_follow_ups", [("application_id", 1)])
    collection, keys, matches = await inspect_index(mock_db, name)
    assert not matches
    await mock_db[collection].create_index(keys, name=name)
    assert (await inspect_index(mock_db, name))[2] == [name]
    assert "application_oid_1" in await mock_db[collection].index_information()


async def test_page_decoration_distinguishes_lead_and_application_ids(mock_db):
    from app.features.leads.models import Lead

    owner, _ = await seed_team(mock_db)
    _, app = await seed_identity(mock_db, "Application Customer")
    lead = Lead(
        lead_code="LOADING-COLLISION-LEAD",
        full_name="Distinct Lead",
        mobile="9700000444",
        source_id=str(ObjectId()),
        product_category="loan",
        product_id=str(ObjectId()),
        stage="document_collection",
    )
    await mock_db.leads.insert_one(
        {"_id": ObjectId(app.require_id()), **lead.model_dump(exclude={"id"})}
    )
    old = baseline_module("backend/app/features/leads/document_collection.py")
    expected = (
        await old.grouped(mock_db, owner, CollectionFilters(), 1, 200, None)
    ).data
    actual = (await grouped(mock_db, owner, CollectionFilters(), 1, 200, None)).data
    assert actual == expected
    assert actual["total"] == 2


async def test_registration_only_rows_preserve_parent_and_child_responses(mock_db):
    from app.features.auth.models import User

    owner, _ = await seed_team(mock_db)
    user = User(mobile="9700000555", role="customer", is_mobile_verified=True)
    uid = str(
        (
            await mock_db.users.insert_one(
                {
                    **user.model_dump(exclude={"id"}),
                    "registration_method": "mobile_pin",
                }
            )
        ).inserted_id
    )
    previous = baseline_module("backend/app/features/leads/document_collection.py")
    for group_key in [None, "account:" + uid]:
        expected = (
            await previous.grouped(
                mock_db, owner, CollectionFilters(), 1, 200, group_key
            )
        ).data
        actual = (
            await grouped(mock_db, owner, CollectionFilters(), 1, 200, group_key)
        ).data
        assert actual == expected
        assert actual["total"] == 1


async def test_dashboard_count_and_document_drilldown_match_head(mock_db, monkeypatch):
    from app.features.dashboard import analytics as module
    from app.features.dashboard.analytics import analytics
    from app.utils.datetime import utc_now
    from test_dashboard_analytics import criteria

    owner, _ = await seed_team(mock_db)
    await seed_identity(mock_db, "Dashboard Read Customer")
    previous = baseline_module("backend/app/features/dashboard/analytics.py")
    now = utc_now()
    monkeypatch.setattr(previous, "utc_now", lambda: now)
    monkeypatch.setattr(module, "utc_now", lambda: now)
    for drilldown in [None, "document_collection"]:
        expected = await previous.analytics(
            mock_db, owner, criteria(), drilldown=drilldown
        )
        actual = await analytics(mock_db, owner, criteria(), drilldown=drilldown)
        assert actual == expected


async def test_employee_report_metrics_match_head_with_mixed_daily_workflows(mock_db):
    from datetime import UTC, datetime

    from app.features.dashboard.performance import employee_performance
    from test_dashboard_analytics import criteria
    from test_unified_transfer_badges import daily

    owner, team = await seed_team(mock_db)
    eid = team[0][0].require_id()
    permission = await mock_db.permissions.find_one(
        {"module": "daily_operations", "resource": "follow-ups"}
    )
    role = await mock_db.employee_roles.find_one({"employee_id": eid})
    grant = RolePermission(
        role_id=role["role_id"],
        permission_id=str(permission["_id"]),
        granted_actions=["view"],
    )
    await mock_db.role_permissions.insert_one(grant.model_dump(exclude={"id"}))
    customer, app = await seed_identity(mock_db, "Financial Read Customer")
    await mock_db.customers.update_one(
        {"_id": ObjectId(customer.require_id())}, {"$set": {"primary_employee_id": eid}}
    )
    await mock_db.applications.update_one(
        {"_id": ObjectId(app.require_id())}, {"$set": {"assigned_to": eid}}
    )
    rows = [await daily(mock_db, owner, eid, index) for index in range(4)]
    for index, values in [
        (1, {"status": "REJECTED", "rejection_reason": "Synthetic reason"}),
        (2, {"status": "Re-Eligible", "reeligible_state": "ready"}),
        (
            3,
            {
                "status": "DISBURSE",
                "approved_bank_name": "Synthetic Bank",
                "approved_amount": 100000,
                "disbursed_amount": 50000,
                "disbursed_at": datetime(2026, 1, 1, tzinfo=UTC),
                "topup_enabled": True,
                "topup_period": "custom",
                "topup_eligibility_date": datetime(2026, 1, 2, tzinfo=UTC),
                "application_id": app.require_id(),
                "application_oid": ObjectId(app.require_id()),
                "customer_id": customer.require_id(),
                "customer_oid": ObjectId(customer.require_id()),
            },
        ),
    ]:
        await mock_db.daily_follow_ups.update_one(
            {"_id": ObjectId(rows[index]["id"])}, {"$set": values}
        )
    previous = baseline_module("backend/app/features/dashboard/performance.py")
    for actor in [owner, team[0][1], team[1][1]]:
        expected = await previous.employee_performance(mock_db, actor, criteria())
        actual = await employee_performance(mock_db, actor, criteria())
        assert actual == expected
        if actor.require_id() in {owner.require_id(), team[0][1].require_id()}:
            own = next(row for row in actual["items"] if row["employee_id"] == eid)
            assert own["followups"] == 2
            assert own["rejected"] == own["reeligible"] == 1
            assert own["daily_disburse"] == own["topup"] == 1
        else:
            assert {row["employee_id"] for row in actual["items"]} == {
                team[1][0].require_id()
            }
