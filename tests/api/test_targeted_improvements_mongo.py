# ruff: noqa: F811
"""Disposable loopback replica-set checks for targeted feature integration."""

import pytest
from app.features.daily_operations.service import ensure_daily_operations_indexes
from app.features.leads.indexes import ensure_lead_indexes
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401
from test_leads import _lead_master_data
from test_targeted_improvements import (
    test_independent_concurrent_rotations_and_retry as _rotation,
)
from test_targeted_improvements import (
    test_move_idempotent_and_preserves_application as _move,
)
from test_targeted_improvements import (
    test_saved_disbursement_lists_totals_history_and_duplicate_version as _save,
)
from test_targeted_improvements import (
    test_server_topup_date_and_disabled_filters as _topup,
)
from test_unified_operations import seed_team


async def setup(db):
    await ensure_lead_indexes(db)
    await ensure_daily_operations_indexes(db)
    owner, employees = await seed_team(db)
    return db, owner, employees, await _lead_master_data(db)


async def test_real_independent_rotations(real_invoice_db):
    await _rotation(await setup(real_invoice_db))


async def test_real_move_integrity_and_retry(real_invoice_db):
    await _move(await setup(real_invoice_db))


async def test_real_disbursement_atomic_version_history_and_totals(real_invoice_db):
    await _save(await setup(real_invoice_db))


@pytest.mark.parametrize(
    "offset,enabled,period,expected",
    [
        (-1, True, "custom", 1),
        (0, True, "custom", 1),
        (1, True, "custom", 0),
        (-1, False, "custom", 0),
        (-1, True, "no", 0),
    ],
)
async def test_real_topup_boundaries(
    real_invoice_db, monkeypatch, offset, enabled, period, expected
):
    await _topup(
        await setup(real_invoice_db), monkeypatch, offset, enabled, period, expected
    )
