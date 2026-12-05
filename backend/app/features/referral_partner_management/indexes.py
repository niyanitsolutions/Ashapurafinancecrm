from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase


async def ensure_referral_partner_management_indexes(db: AsyncIOMotorDatabase[Any]) -> None:
    await db["referral_partners"].create_index("user_id", unique=True)
    await db["referral_partners"].create_index("approval_status")

    await db["referral_leads"].create_index("lead_id", unique=True)
    await db["referral_leads"].create_index("partner_id")

    await db["commission_rules"].create_index([("product_category", 1), ("partner_id", 1)])

    await db["commission_entries"].create_index("case_id", unique=True)
    await db["commission_entries"].create_index([("partner_id", 1), ("status", 1)])

    await db.partner_kyc.create_index("partner_id", unique=True)
    await db.partner_kyc.create_index([("status", 1), ("updated_at", -1)])
    await db.partner_kyc_forms.create_index("form_version", unique=True)
    await db.partner_kyc_forms.create_index([("published", 1), ("created_at", -1)])
    await db.partner_kyc_documents.create_index([("partner_id", 1), ("created_at", -1)])
    await db.partner_kyc_documents.create_index("retention_until")
    await db.partner_kyc.create_index("retention_until")
    await db.partner_kyc_submissions.create_index([("partner_id", 1), ("version", 1)], unique=True)
    await db.partner_agreement_views.create_index([("partner_id", 1), ("document_id", 1)], unique=True)
    await db.partner_agreement_acceptances.create_index([("partner_id", 1), ("accepted_at", -1)])
    await db.partner_customer_links.create_index("token_hash", unique=True)
    await db.partner_customer_links.create_index([("partner_id", 1), ("created_at", -1)])
    await db.applications.create_index([("partner_attribution.partner_id", 1), ("created_at", -1)])
    await db.applications.create_index([("user_id", 1), ("partner_attribution.request_key", 1)], unique=True,
                                       partialFilterExpression={"partner_attribution.request_key": {"$type": "string"}}, name="partner_application_request")
    await db.commission_rules.create_index("request_key", unique=True, partialFilterExpression={"portal_rule": True}, name="partner_rule_request")
    await db.commission_rules.create_index([("portal_rule", 1), ("partner_id", 1), ("product_id", 1), ("effective_from", 1)])
    await db.partner_rule_supersessions.create_index("rule_id", unique=True)
    await db.partner_exceptions.create_index([("status", 1), ("created_at", -1)])
    await db.partner_payment_receipts.create_index("request_key", unique=True)
    await db.audit_logs.create_index([("metadata.partner_id", 1), ("created_at", -1)])
    await db.application_workflows.create_index("loan_details.partner_disbursements.partner_id")
