"""Non-destructive index rollout and historical-data preflight."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from test_partner_account_creation_mongo import partner_replica_db  # noqa: F401

from app.features.referral_partner_management.indexes import (
    ensure_referral_partner_management_indexes,
)


async def test_real_rollout_preserves_legacy_indexes_and_historical_rows(partner_replica_db):
    db = partner_replica_db
    await ensure_referral_partner_management_indexes(db)
    profile = {"user_id": "historical-user", "full_name": "Historical Partner", "is_deleted": False}
    profile_id = (await db.referral_partners.insert_one(profile)).inserted_id
    entry = {"case_id": "historical-case", "partner_id": str(profile_id), "commission_amount": 1234.56, "status": "paid", "payment_reference": "HISTORICAL-REFERENCE", "is_deleted": False}
    entry_id = (await db.commission_entries.insert_one(entry)).inserted_id
    original_profile = await db.referral_partners.find_one({"_id": profile_id})
    original_entry = await db.commission_entries.find_one({"_id": entry_id})
    before = await db.commission_entries.index_information()
    await ensure_referral_partner_management_indexes(db)  # idempotent additive rollout
    assert await db.commission_entries.index_information() == before
    assert before["case_id_1"]["unique"] is True
    assert (await db.referral_leads.index_information())["lead_id_1"]["unique"] is True
    spec = importlib.util.spec_from_file_location("partner_portal_preflight", Path(__file__).resolve().parents[2] / "scripts/partner_portal_preflight.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = await module.inspect_partner_rollout(db)
    assert result["transactions_supported"] is True
    assert result["partners_requiring_kyc_review"] == 1
    assert result["historical_commission_entries_preserved"] == 1
    assert not result["financial_backfill_performed"] and not result["kyc_approval_backfill_performed"]
    assert await db.referral_partners.find_one({"_id": profile_id}) == original_profile
    assert await db.commission_entries.find_one({"_id": entry_id}) == original_entry


def release_preflight():
    spec = importlib.util.spec_from_file_location("partner_release_preflight", Path(__file__).resolve().parents[2] / "scripts/partner_portal_preflight.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release_settings(**changes):
    return SimpleNamespace(**{
        "app_env": "production", "debug": False, "otp_mode": "production",
        "registration_otp_bypass": False, "jwt_secret_key": "synthetic-jwt-secret-" * 3,
        "encryption_key": "synthetic-encryption-key-" * 3, "s3_bucket_name": "synthetic-private-bucket",
        "frontend_base_url": "https://crm.example.test", "cors_origin_list": ["https://crm.example.test"],
        "trusted_proxy_ip_list": ["127.0.0.1"], **changes,
        "mongo_uri": changes.get("mongo_uri", "mongodb://test:synthetic@db.example.test/?tls=true&connectTimeoutMS=5000&socketTimeoutMS=30000"),
        "redis_url": changes.get("redis_url", "rediss://:synthetic@cache.example.test/0"),
    })


@pytest.mark.parametrize("changes", [
    {"app_env": "development"}, {"debug": True}, {"otp_mode": "development"},
    {"jwt_secret_key": "change-me"}, {"encryption_key": ""}, {"s3_bucket_name": ""},
    {"cors_origin_list": ["*"]}, {"frontend_base_url": "http://localhost:5173"},
    {"trusted_proxy_ip_list": ["0.0.0.0/0"]}, {"registration_otp_bypass": True},
    {"cors_origin_list": ["https://user:secret@crm.example.test"]},
    {"cors_origin_list": ["https://crm.example.test/path"]},
    {"frontend_base_url": "https://crm.example.invalid"},
    {"jwt_secret_key": "__REQUIRED_SECRET_PLACEHOLDER_DO_NOT_USE__"},
    {"mongo_uri": "mongodb://localhost:27017"},
    {"mongo_uri": "mongodb://test:synthetic@db.example.test/?tls=true"},
    {"redis_url": "redis://localhost:6379"},
])
def test_release_configuration_blocks_unsafe_values_without_disclosing_them(changes):
    result = release_preflight().inspect_release_configuration(release_settings(**changes))
    assert result["configuration_blockers"]
    assert result["production_approval"] == "not_established"
    assert "synthetic-jwt-secret" not in json.dumps(result)
    assert "synthetic-encryption-key" not in json.dumps(result)


async def test_offline_release_check_does_not_connect_or_claim_production_approval(monkeypatch, capsys):
    module = release_preflight()
    monkeypatch.setattr(module, "Settings", lambda **kwargs: release_settings())

    def no_connection(*args, **kwargs):
        raise AssertionError("Offline preflight must not connect")

    monkeypatch.setattr(module, "AsyncIOMotorClient", no_connection)
    assert await module.main(["--config-only"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == {"configuration_blockers": [], "production_approval": "not_established"}


async def test_release_settings_error_does_not_disclose_secret_input(monkeypatch, capsys):
    module = release_preflight()

    def invalid_settings(**kwargs):
        raise ValidationError.from_exception_data("Settings", [{
            "type": "value_error", "loc": ("jwt_secret_key",), "input": "secret-must-not-appear",
            "ctx": {"error": ValueError("secret-must-not-appear")},
        }])

    monkeypatch.setattr(module, "Settings", invalid_settings)
    assert await module.main(["--config-only"]) == 1
    output = capsys.readouterr().out
    assert "secret-must-not-appear" not in output
    assert json.loads(output)["configuration_blockers"]


async def test_database_preflight_error_is_secret_safe(monkeypatch, capsys):
    module = release_preflight()
    monkeypatch.setattr(module, "Settings", lambda **kwargs: release_settings())

    def invalid_connection(*args, **kwargs):
        raise ValueError("secret-connection-value")

    monkeypatch.setattr(module, "AsyncIOMotorClient", invalid_connection)
    assert await module.main([]) == 1
    output = capsys.readouterr().out
    assert "secret-connection-value" not in output
    assert json.loads(output)["technical_launch_blockers"]


async def test_real_loan_release_check_requires_indexes_policy_and_excludes_insurance(partner_replica_db):
    db = partner_replica_db
    module = release_preflight()
    result = await module.inspect_partner_rollout(db)
    assert result["missing_unique_indexes"]
    assert result["partner_request_index_valid"] is False
    assert result["technical_launch_blockers"]
    await ensure_referral_partner_management_indexes(db)
    await db.users.create_index("mobile", unique=True)
    agreement_id = (await db.partner_kyc_documents.insert_one({"kind": "agreement", "is_deleted": False, "s3_key": "synthetic-private-object"})).inserted_id
    await db.partner_kyc_forms.insert_one({"form_version": 1, "published": True, "agreement_ids": [str(agreement_id)], "retention_policy_approved": True, "retention_policy": "Synthetic test policy, not legal approval", "retention_days": 365})
    before = {name: await db[name].find({}).to_list(None) for name in await db.list_collection_names()}
    result = await module.inspect_partner_rollout(db)
    assert result["technical_launch_blockers"] == []
    assert result["production_approval"] == "not_established"
    assert {name: await db[name].find({}).to_list(None) for name in before} == before
    await db.application_workflows.insert_many([{"case_type": "insurance", "current_status": "policy_issued", "is_deleted": False} for _ in range(1001)])
    result = await module.inspect_partner_rollout(db)
    assert result["release_scope"] == "loan_partner_only"
    assert result["partner_insurance_status"] == "NOT READY - EXCLUDED FROM LOAN-ONLY RELEASE"
    assert "insurance_scan_strategy" not in result
    assert result["technical_launch_blockers"] == []


async def test_real_preflight_duplicate_values_stay_private(partner_replica_db):
    # The normal fixture intentionally creates identity unique indexes. Simulate
    # a pre-index legacy database in a separate namespace on this owned server.
    db = partner_replica_db.client["afs_partner_preflight_duplicates_test"]
    await db.users.insert_many([{"mobile": "private-mobile-value"}, {"mobile": "private-mobile-value"}])
    await db.applications.insert_many([{"user_id": "private-user", "partner_attribution": {"request_key": "private-request"}} for _ in range(2)])
    result = await release_preflight().inspect_partner_rollout(db)
    assert result["conflicts"] == [{"collection": "users", "field": "mobile", "duplicate_groups": 1}]
    assert result["duplicate_partner_request_groups"] == 1
    assert "private-mobile-value" not in json.dumps(result)
    assert "private-user" not in json.dumps(result)
    assert "private-request" not in json.dumps(result)
    assert await db.users.count_documents({}) == 2
    assert await db.applications.count_documents({}) == 2
