"""Exact Owner/all-Employee parity against HEAD for reordered read-only plans."""

from app.features.daily_operations.service import DailyOperationsService
from app.features.employee_transfers.views import listing
from test_performance_endpoints import baseline_module
from test_table_performance import mock_db as mongo_fixture
from test_table_performance import partner_replica_db as replica_fixture
from test_table_performance import seed_matrix

mock_db = mongo_fixture
partner_replica_db = replica_fixture


async def test_transfer_display_joins_keep_every_filter_and_actor_scope(mock_db):
    owner, team = await seed_matrix(mock_db, 12)
    original = baseline_module("backend/app/features/employee_transfers/views.py")
    for actor in [owner, *(user for _, user in team)]:
        for filters in [None, {"bank": "Synthetic Bank"}, {"loan_type": "Personal Loan"}, {"employee_name": team[0][0].display_name}, {"status": "NEXT FOLLOW UP"}]:
            for count_only in [False, True]:
                args = {"active_only": True, "page": 1, "page_size": 3, "filters": filters, "count_only": count_only}
                expected = await original.listing(mock_db, actor, **args)
                assert await listing(mock_db, actor, **args) == expected
        # Search still uses the complete joined cohort, including permitted mobile.
        for search in ["Synthetic", "97009", "not found"]:
            args = {"active_only": True, "search": search, "page": 2, "page_size": 3}
            assert await listing(mock_db, actor, **args) == await original.listing(mock_db, actor, **args)


async def test_early_workflow_filters_keep_totals_rows_financials_and_all_employees(mock_db):
    owner, team = await seed_matrix(mock_db, 12)
    original = baseline_module("backend/app/features/daily_operations/service.py")
    for actor in [owner, *(user for _, user in team)]:
        for workflow in ["normal", "reeligible", "disburse", "topup", "rejected"]:
            for page in [1, 2]:
                args = {"workflow": workflow, "customer_view": True, "page": page, "page_size": 2}
                expected = await original.DailyOperationsService(mock_db).list_records("follow-ups", actor, **args)
                actual = await DailyOperationsService(mock_db).list_records("follow-ups", actor, **args)
                assert actual == expected
