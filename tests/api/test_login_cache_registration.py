"""Reuse unchanged registration assertions against an owned disposable server."""
# ruff: noqa: F401
import pytest
from app.features.auth.indexes import ensure_auth_indexes
from test_customer_pin_registration import (
    registration,
    test_concurrent_completion_only_one_account,
    test_invalid_details_do_not_send,
    test_register_login_and_single_use,
)
from test_partner_account_creation_mongo import partner_replica_db as replica_fixture

partner_replica_db = replica_fixture

# The existing registration fixture still captures mocked SMS transport. Its
# database is this owned process, rather than any environment-configured server.
@pytest.fixture
async def pin_mongo(partner_replica_db):
    await ensure_auth_indexes(partner_replica_db)
    yield partner_replica_db
