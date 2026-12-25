"""Overview cohorts equal existing read definitions on owned real MongoDB."""
from app.features.auth.models import User
from app.features.dashboard.analytics import analytics
from app.features.dashboard.overview import overview
from app.features.dashboard.performance import employee_performance
from bson import ObjectId
from test_dashboard_analytics import criteria
from test_employee_transfers import mock_db as db_fixture
from test_employee_transfers import partner_replica_db as replica_fixture
from test_employee_transfers import seed
from test_unified_transfer_badges import daily

mock_db = db_fixture
partner_replica_db = replica_fixture


async def test_cohorts_match_existing_metrics_and_compact_performance(mock_db):
    people, _ = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await daily(mock_db, owner, people[0][1])
    before = {name: await mock_db[name].find({}).to_list(None) for name in await mock_db.list_collection_names()}
    report = await overview(mock_db, owner, criteria("this_month"))
    assert not ({"applications", "loans", "insurance"} & report["sections"].keys())
    for name, scope in (("selected", "this_month"), ("total", "all_time"), ("today", "today")):
        original = await analytics(mock_db, owner, criteria(scope))
        sections = report["sections"] if name == "selected" else report["periods"][name]
        for section, result in sections.items():
            assert {card["key"]: card["value"] for card in result["cards"]} == {
                card["key"]: card["value"] for card in original["sections"][section]["cards"]}
    full = await employee_performance(mock_db, owner, criteria())
    compact = await employee_performance(mock_db, owner, criteria(), compact=True)
    assert compact["total"] == full["total"]
    assert {row["employee_id"]: row.get("followups") for row in compact["items"]} == {
        row["employee_id"]: row.get("followups") for row in full["items"]}
    for name, documents in before.items():
        assert await mock_db[name].find({}).to_list(None) == documents


async def test_employee_cannot_broaden_scope_and_labels_resolve(mock_db):
    people, _ = await seed(mock_db)
    actor, employee = people[0]
    report = await overview(mock_db, actor, criteria(), employee)
    assert set(report["sections"]) == {"daily"}
    assert report["employee_id"] == employee
    assert "FOLLOW UP PENDING" in report["status_labels"]
    import pytest
    from app.core.exceptions import ForbiddenError
    with pytest.raises(ForbiddenError):
        await overview(mock_db, actor, criteria(), people[1][1])
