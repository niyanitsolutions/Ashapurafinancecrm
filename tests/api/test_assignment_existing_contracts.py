"""Run unchanged workspace and grouped-read contracts on an owned Mongo replica."""

import pytest
from test_document_collection_http import (  # noqa: F401 - unchanged HTTP regression
    test_grouped_http_records_empty_pagination_filters_and_counts,
)
from test_followup_resolution_batch import (  # noqa: F401 - unchanged history/identity regressions
    test_application_workspace_atomic_idempotent_and_two_applications_separate,
    test_existing_historical_reference_blocks_creation_of_second_workspace,
    test_manual_entry_cannot_bypass_matching_identity_even_on_another_day,
    test_owner_application_link_keeps_record_history_and_can_undo,
    test_owner_linked_sibling_applications_keep_independent_activity_keys,
    test_review_decisions_preserve_rejected_records_and_require_owner,
    test_workspace_audit_failures_roll_back,
    workspace,
)
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture

partner_replica_db = replica_fixture


@pytest.fixture
async def pin_mongo(partner_replica_db):
    return partner_replica_db


@pytest.fixture
async def real_invoice_db(partner_replica_db):
    return partner_replica_db
