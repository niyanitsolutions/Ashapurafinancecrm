"""Read-only Partner Portal rollout preflight; never backfills financial or KYC facts.

Run from backend with PYTHONPATH=backend and the intended staging configuration:
    python ../scripts/partner_portal_preflight.py
No index, record, role or permission is changed by this command.
"""

import argparse
import asyncio
import json
from urllib.parse import parse_qs, urlsplit

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import ValidationError
from pymongo.errors import PyMongoError

from app.config.settings import Settings


def _placeholder(value):
    return not value or value == "change-me" or value.startswith(("__", "${", "REPLACE_"))


def _https_origin(value, *, trailing_slash=False):
    try:
        parsed = urlsplit(value)
        _ = parsed.port
        return bool(parsed.scheme == "https" and parsed.hostname and not parsed.hostname.endswith(".invalid")
                    and parsed.username is None and parsed.password is None and not parsed.query and not parsed.fragment
                    and parsed.path in ({"", "/"} if trailing_slash else {""}) and not any(c.isspace() for c in value))
    except ValueError:
        return False


def _private_database_configuration(uri):
    try:
        parsed = urlsplit(uri)
        query = {key.lower(): value[-1].lower() for key, value in parse_qs(parsed.query).items()}
        tls = parsed.scheme == "mongodb+srv" or query.get("tls", query.get("ssl")) == "true"
        authenticated = bool(parsed.username and parsed.password and not _placeholder(parsed.password)) or query.get("authmechanism") in {"mongodb-aws", "mongodb-x509", "gssapi"}
        timeouts = all(0 < int(query.get(key, "0")) <= 120000 for key in ("connecttimeoutms", "sockettimeoutms"))
        return parsed.scheme in {"mongodb", "mongodb+srv"} and bool(parsed.hostname) and tls and authenticated and timeouts
    except (ValueError, TypeError):
        return False


def _private_cache_configuration(uri):
    try:
        parsed = urlsplit(uri)
        return parsed.scheme == "rediss" and bool(parsed.hostname and parsed.password) and not _placeholder(parsed.password)
    except ValueError:
        return False


def inspect_release_configuration(settings):
    """Return fixed labels only: never serialize configuration or credentials."""
    issues = []
    for failed, reason in (
        (settings.app_env != "production", "APP_ENV must be production for a release check"),
        (settings.debug, "DEBUG must be false"),
        (settings.otp_mode != "production", "OTP_MODE must be production"),
        (settings.registration_otp_bypass, "Retired registration bypass flag must be false"),
        (len(settings.jwt_secret_key) < 32 or _placeholder(settings.jwt_secret_key), "Production JWT secret must be injected"),
        (len(settings.encryption_key) < 32 or _placeholder(settings.encryption_key), "Dedicated persistent encryption key must be injected"),
        (_placeholder(settings.s3_bucket_name), "Private S3 bucket must be configured"),
        (not _https_origin(settings.frontend_base_url, trailing_slash=True), "Frontend origin must be a valid HTTPS origin"),
        (not settings.cors_origin_list or any(not _https_origin(origin) or "*" in origin for origin in settings.cors_origin_list), "CORS must list explicit valid HTTPS origins without paths or credentials"),
        (settings.frontend_base_url.rstrip("/") not in {origin.rstrip("/") for origin in settings.cors_origin_list}, "Frontend origin must match an allowed CORS origin"),
        (any(value in {"*", "0.0.0.0/0", "::/0"} for value in settings.trusted_proxy_ip_list), "Trusted proxies must not include all clients"),
        (not _private_database_configuration(getattr(settings, "mongo_uri", "")), "MongoDB release configuration requires authenticated TLS and bounded connect/socket timeouts"),
        (not _private_cache_configuration(getattr(settings, "redis_url", "")), "Redis release configuration requires authenticated TLS"),
    ):
        if failed:
            issues.append(reason)
    return {"configuration_blockers": issues, "production_approval": "not_established"}


async def inspect_partner_rollout(db):
    hello = await db.client.admin.command("hello")
    report = {"transactions_supported": bool(hello.get("setName") or hello.get("msg") == "isdbgrid"), "database": db.name, "conflicts": [], "existing_indexes": {}}
    report["missing_unique_indexes"] = []
    for collection, field in (("users", "mobile"), ("referral_partners", "user_id"), ("referral_leads", "lead_id"), ("commission_entries", "case_id")):
        indexes = await db[collection].index_information()
        report["existing_indexes"][collection] = list(indexes)
        if not any(index.get("unique") is True and list(index["key"]) == [(field, 1)]
                   and not index.get("partialFilterExpression") and not index.get("sparse")
                   for index in indexes.values()):
            report["missing_unique_indexes"].append({"collection": collection, "field": field})
        duplicate = await db[collection].aggregate([{"$match": {field: {"$type": "string"}}}, {"$group": {"_id": "$" + field, "count": {"$sum": 1}}}, {"$match": {"count": {"$gt": 1}}}, {"$count": "groups"}]).to_list(1)
        if duplicate:
            report["conflicts"].append({"collection": collection, "field": field, "duplicate_groups": duplicate[0]["groups"]})
    report["partners_requiring_kyc_review"] = await db.referral_partners.count_documents({"is_deleted": False, "kyc_status": {"$ne": "approved"}})
    report["historical_commission_entries_preserved"] = await db.commission_entries.count_documents({"portal_ledger": {"$ne": True}})
    report["existing_partner_request_keys"] = await db.applications.count_documents({"partner_attribution.request_key": {"$type": "string"}})
    request_index = (await db.applications.index_information()).get("partner_application_request", {})
    report["partner_request_index_valid"] = (
        request_index.get("unique") is True
        and list(request_index.get("key", [])) == [("user_id", 1), ("partner_attribution.request_key", 1)]
        and request_index.get("partialFilterExpression") == {"partner_attribution.request_key": {"$type": "string"}}
    )
    duplicate_requests = await db.applications.aggregate([
        {"$match": {"partner_attribution.request_key": {"$type": "string"}}},
        {"$group": {"_id": {"user": "$user_id", "request": "$partner_attribution.request_key"}, "count": {"$sum": 1}}},
        {"$match": {"count": {"$gt": 1}}}, {"$count": "groups"},
    ]).to_list(1)
    report["duplicate_partner_request_groups"] = duplicate_requests[0]["groups"] if duplicate_requests else 0
    report["release_scope"] = "loan_partner_only"
    report["partner_insurance_status"] = "NOT READY - EXCLUDED FROM LOAN-ONLY RELEASE"
    report["paid_commission_recovery"] = "EXCLUDED BY APPROVED POLICY"
    report["open_partner_exceptions"] = await db.partner_exceptions.count_documents({"status": "open", "is_deleted": False})
    form = await db.partner_kyc_forms.find_one({"published": True}, sort=[("created_at", -1)])
    report["published_kyc_policy_configured"] = bool(
        form and form.get("agreement_ids") and form.get("retention_policy_approved") is True
        and form.get("retention_policy") and 1 <= form.get("retention_days", 0) <= 3650
    )
    agreement_ids = form.get("agreement_ids", []) if form else []
    report["published_agreements_available"] = False
    if isinstance(agreement_ids, list) and 1 <= len(agreement_ids) <= 20 and all(ObjectId.is_valid(value) for value in agreement_ids):
        report["published_agreements_available"] = await db.partner_kyc_documents.count_documents({
            "_id": {"$in": [ObjectId(value) for value in agreement_ids]}, "kind": "agreement",
            "is_deleted": False, "s3_key": {"$type": "string"},
        }) == len(set(agreement_ids))
    report["technical_launch_blockers"] = []
    for failed, reason in (
        (not report["transactions_supported"], "MongoDB replica set or mongos required"),
        (bool(report["conflicts"]), "Resolve identity or ledger duplicate groups without deleting history"),
        (bool(report["missing_unique_indexes"]), "Required canonical unique indexes are missing or conditional"),
        (not report["partner_request_index_valid"], "Partner request idempotency index is missing or incompatible"),
        (bool(report["duplicate_partner_request_groups"]), "Resolve duplicate Partner request groups before index rollout"),
        (not report["published_kyc_policy_configured"], "Owner must publish approved KYC retention configuration and agreements"),
        (not report["published_agreements_available"], "Published agreement metadata or private object references are unavailable"),
    ):
        if failed:
            report["technical_launch_blockers"].append(reason)
    # A read-only database inspection cannot certify private storage, workers,
    # legal approval, disaster recovery, release scope or staging acceptance.
    report["production_approval"] = "not_established"
    report["financial_backfill_performed"] = False
    report["kyc_approval_backfill_performed"] = False
    report["ready_for_index_rollout_review"] = report["transactions_supported"] and not report["conflicts"]
    return report


async def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-only", action="store_true", help="Offline configuration check; no database or storage requests")
    parser.add_argument("--env-file", default=".env", help="Explicit runtime env file; process environment takes precedence")
    args = parser.parse_args(argv)
    try:
        settings = Settings(_env_file=args.env_file)
    except ValidationError:
        # Pydantic exception bodies include input values. Never print secrets.
        print(json.dumps({"configuration_blockers": ["Runtime settings validation failed; verify required variables, secret injection and DEBUG"], "production_approval": "not_established"}))
        return 1
    configuration = inspect_release_configuration(settings)
    if args.config_only or configuration["configuration_blockers"]:
        print(json.dumps(configuration, indent=2))
        return 1 if configuration["configuration_blockers"] else 0
    connection = None
    try:
        connection = AsyncIOMotorClient(settings.mongo_uri, tz_aware=True, serverSelectionTimeoutMS=5000)
        report = await inspect_partner_rollout(connection[settings.mongo_db_name])
        report.update(configuration)
        print(json.dumps(report, indent=2))
        return 0 if not report["technical_launch_blockers"] else 1
    except (PyMongoError, ValueError):
        print(json.dumps({"technical_launch_blockers": ["Database preflight failed; verify authorized target connectivity, privileges and topology"], "production_approval": "not_established"}))
        return 1
    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
