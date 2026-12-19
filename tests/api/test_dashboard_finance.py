"""Dashboard finance compared with the existing financial read validators."""

from decimal import Decimal

from app.features.auth.models import User
from app.features.dashboard.analytics import analytics
from app.features.dashboard.partner_finance import validated_ledgers
from app.features.referral_partner_management.finance import PartnerFinance
from app.features.referral_partner_management.reporting import portal_metrics
from bson import ObjectId
from test_dashboard_analytics import criteria, values
from test_global_financial_visibility import global_world as world_fixture
from test_portal_sync_visibility import mock_db as db_fixture
from test_portal_sync_visibility import partner_replica_db as replica_fixture
from test_portal_sync_visibility import private_store as store_fixture

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
global_world = world_fixture


async def test_dashboard_ledger_provenance_and_balances_match_existing_finance(mock_db, global_world):
    existing = PartnerFinance(mock_db)
    rows = await mock_db.commission_entries.find({"is_deleted": False}).to_list(20)
    assert len(rows) == 8
    expected = {row["_id"] for row in rows if await existing.ledger_application(row)}
    actual = {row["_id"] for row in await mock_db.commission_entries.aggregate(
        [*await validated_ledgers(mock_db), {"$project": {"_id": 1}}]).to_list(20)}
    assert actual == expected and len(actual) == 8
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    baseline = await portal_metrics(mock_db)
    result = await analytics(mock_db, owner, criteria())
    metrics = values(result)
    assert Decimal(metrics["commission_outstanding"]) * 100 == baseline["outstanding_minor"]
    assert Decimal(metrics["commission_pending"]) * 100 == baseline["pending_approval_minor"]
    assert Decimal(metrics["commission_payable"]) * 100 == baseline["payable_minor"]
    assert metrics["partner_confirmed_cases"] == baseline["disbursed_loans"] == 8
    assert Decimal(metrics["partner_confirmed_amount"]) * 100 == baseline["eligible_disbursed_minor"]
    other = await mock_db.employees.find_one({"employee_code": "TEST-1"}, {"_id": 1})
    filtered = values(await analytics(mock_db, owner, criteria(), str(other["_id"])))
    assert Decimal(filtered["commission_outstanding"]) == 0
    assert filtered["partner_confirmed_cases"] == 0
    records = await analytics(mock_db, owner, criteria(), drilldown="commission_earned_activity")
    assert records["drilldown"]["total"] == 8
    assert all(row["route"].startswith("/applications/") for row in records["drilldown"]["items"])
    # A persisted posting with tampered source references must not inflate a report.
    await mock_db.commission_entries.update_one({"_id": rows[0]["_id"]}, {"$set": {"postings.0.eligible_amount_minor": -1}})
    changed = await mock_db.commission_entries.find_one({"_id": rows[0]["_id"]})
    assert await existing.ledger_application(changed) is None
    actual = await mock_db.commission_entries.aggregate([
        *await validated_ledgers(mock_db), {"$project": {"_id": 1}}]).to_list(20)
    assert len(actual) == 7 and rows[0]["_id"] not in {row["_id"] for row in actual}
