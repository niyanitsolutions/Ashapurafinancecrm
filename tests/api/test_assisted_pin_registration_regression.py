"""Run unchanged PIN/registration contracts on a test-owned MongoDB replica."""

import pytest
from app.features.auth.indexes import ensure_auth_indexes
from test_customer_pin_registration import registration as registration_fixture
from test_customer_pin_registration import (  # noqa: F401 - collect unchanged regression tests
    test_concurrent_completion_only_one_account,
    test_expiry_wrong_mobile_and_no_proof,
    test_failed_audit_insert_rolls_back_user_and_proof,
    test_invalid_details_do_not_send,
    test_no_account_disclosure_until_otp_ownership,
    test_otp_expiry_resend_and_attempt_limits,
    test_register_login_and_single_use,
    test_registration_cannot_skip_detail_validation_via_pin_start,
    test_registration_never_claims_historical_lead_by_mobile_only,
    test_rejected_sms_never_claims_sent_or_creates_account,
)
from test_partner_shared_workflow import partner_replica_db as replica_fixture
from test_pin_mongo_integration import (  # noqa: F401 - collect existing concurrent Mongo check
    test_real_mongo_concurrent_resend_verify_complete_and_login,
)

registration = registration_fixture
partner_replica_db = replica_fixture


@pytest.fixture
async def pin_mongo(partner_replica_db):
    await ensure_auth_indexes(partner_replica_db)
    return partner_replica_db
