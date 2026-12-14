"""Shared manual/retention purge. Audit/financial/shared identities are never cascaded."""

import asyncio
import hashlib

from bson import ObjectId

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.features.bin.registry import get_resource
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.shared.audit_log import write_audit_log
from app.utils.datetime import utc_now


async def purge(db, entry_id, actor=None, now=None):
    if not ObjectId.is_valid(entry_id):
        raise ValidationError("Invalid Bin entry ID.")
    now = now or utc_now()
    entry = await db.bin_entries.find_one({"_id": ObjectId(entry_id)})
    if entry and entry.get("resource_key") == "registered_customers":
        from app.features.customer.registered_accounts import purge as purge_account
        return await purge_account(db, entry_id, actor, now)

    async def apply(session):
        bound = PartnerSessionDB(db, session)
        entry = await bound.bin_entries.find_one({"_id": ObjectId(entry_id)})
        if not entry:
            raise NotFoundError("Bin entry not found.")
        if entry.get("purged_at"):
            return
        if entry.get("restored_at"):
            raise ConflictError("Restored records cannot be permanently deleted.")
        if actor is None and entry["purge_at"] > now:
            raise ConflictError("Retention has not expired.")
        resource = get_resource(entry["resource_key"])
        rid = entry["document_id"]
        if entry["target_collection"] != resource.collection:
            raise ConflictError("Bin target requires review.")
        row = await bound[resource.collection].find_one({"_id": ObjectId(rid)})
        if row and not resource.matches(row):
            raise ConflictError("Bin target requires review.")
        if row and not row.get("is_deleted"):
            raise ConflictError("Record is no longer in Bin.")
        if row and (
            row.get("retention_hold")
            or (row.get("retention_until") and row["retention_until"] > now)
        ):
            raise ValidationError("This record is under a retention hold.")
        if row and (
            (row.get("loan_details") or {}).get("disbursed_amount")
            or (row.get("insurance_details") or {}).get("amount_paid")
            or row.get("exam_fee_paid")
        ):
            raise ValidationError("Financial history requires retention review.")
        if row and resource.purge_guard:
            await resource.purge_guard(row, bound)
        refs = [
            {field: rid}
            for field in [
                "customer_id",
                "application_id",
                "lead_id",
                "employee_id",
                "assigned_to",
                "user_id",
                "loan_case_id",
                "case_id",
                "insurance_case_id",
                "partner_id",
                "advisor_id",
            ]
        ]
        if row and resource.key in {"customers", "applications"} and row.get("user_id"):
            refs.append({"user_id": row["user_id"]})
        for name in [
            "invoices",
            "payments",
            "commission_entries",
            "loan_disbursements",
            "advisor_business",
            "insurance_payment_transactions",
            "daily_progress_entries",
            "partner_kyc_documents",
            "partner_kyc_submissions",
        ]:
            if await bound[name].find_one({"$or": refs}, {"_id": 1}):
                raise ValidationError(
                    "Financial/compliance history requires retention review; nothing was deleted."
                )
        if row and resource.key in {"customers", "leads", "employees", "applications"}:
            fk = {
                "customers": "customer_id",
                "leads": "lead_id",
                "employees": "assigned_to",
                "applications": "application_id",
            }[resource.key]
            for name in ["applications", "leads", "application_workflows"]:
                if name == resource.collection:
                    continue
                if await bound[name].find_one({fk: rid}, {"_id": 1}):
                    raise ValidationError(
                        "Dependent CRM records must be reviewed and purged first."
                    )
            if resource.key == "employees" and await bound.auto_assignment_settings.find_one(
                {"employee_ids": rid}
            ):
                raise ValidationError(
                    "Remove this employee from the saved assignment pool before permanent deletion."
                )
        child = list(resource.child_collections)
        if resource.key == "insurance_cases":
            child += [("insurance_case_additional_documents", "insurance_case_id")]
        if resource.key == "leads":
            child += [("secure_links", "lead_id")]
        if resource.key == "employees":
            child += [
                ("employee_documents", "employee_id"),
                ("employee_roles", "employee_id"),
                ("temporary_access", "employee_id"),
                ("geo_exceptions", "employee_id"),
            ]
        if resource.key == "customers":
            child += [("customer_notes", "customer_id")]
        keys = []
        recruitment_paths = [
            f"documents.{field}.s3_key"
            for field in ["pan", "aadhaar", "bank_proof", "qualification", "photo"]
        ]
        if row and resource.key == "recruitment_leads":
            documents = row.get("documents") or {}
            for field in ["pan", "aadhaar", "bank_proof", "qualification", "photo"]:
                document = documents.get(field) or {}
                if document.get("s3_key"):
                    keys.append((document["s3_key"], document.get("s3_version_id")))
            signature = documents.get("signature") or {}
            if signature.get("method") in {"draw", "upload"} and signature.get("value"):
                keys.append((signature["value"], None))
        for name, fk in child:
            async for doc in bound[name].find({fk: rid}):
                if doc.get("retention_hold") or (
                    doc.get("retention_until") and doc["retention_until"] > now
                ):
                    raise ValidationError("A dependent document has a retention hold.")
                keys += [
                    (doc.get(k), doc.get("s3_version_id"))
                    for k in ["s3_key", "file_s3_key"]
                    if doc.get(k)
                ]
            await bound[name].delete_many({fk: rid})
        if row and row.get("photo_s3_key"):
            keys.append((row["photo_s3_key"], None))
        # Daily business history remains intact as an explicitly detached activity.
        field = {
            "customers": "customer_id",
            "applications": "application_id",
            "leads": "lead_id",
            "loan_cases": "case_id",
            "insurance_cases": "case_id",
        }.get(resource.key)
        if field:
            daily = await bound.daily_follow_ups.find({field: rid}).to_list(None)
            if any(r.get("approved_amount") or r.get("status") == "DISBURSE" for r in daily):
                raise ValidationError("A linked disbursement requires retention review.")
            for follow in daily:
                unset = {field: "", field.replace("_id", "_oid"): ""}
                if resource.key in {"applications", "leads", "loan_cases", "insurance_cases"}:
                    unset["working_key"] = ""
                await bound.daily_follow_ups.update_one(
                    {"_id": follow["_id"]},
                    {
                        "$unset": unset,
                        "$push": {
                            "purged_source_references": {
                                "collection": resource.collection,
                                "id": rid,
                                "at": now,
                            }
                        },
                        "$inc": {"version": 1},
                    },
                )
        if resource.key == "employees" and await bound.daily_follow_ups.find_one(
            {"assigned_to": rid}
        ):
            raise ValidationError(
                "Daily ownership still references this employee. Reassign it explicitly first."
            )
        if (
            row
            and resource.key in {"employees", "customers"}
            and ObjectId.is_valid(row.get("user_id"))
        ):
            uid = row["user_id"]
            user = await bound.users.find_one({"_id": ObjectId(uid)})
            others = []
            for name in ["employees", "customers", "referral_partners", "applications", "leads"]:
                found = await bound[name].find_one(
                    {
                        "user_id": uid,
                        **({"_id": {"$ne": row["_id"]}} if name == resource.collection else {}),
                    }
                )
                if found:
                    others.append(name)
            if user and not others and user.get("role") in {"customer", "employee"}:
                await bound.users.delete_one({"_id": user["_id"]})
                await bound.sessions.update_many(
                    {"user_id": uid},
                    {"$set": {"status": "revoked", "end_reason": "bin_permanent_delete"}},
                )
            elif user and resource.key == "employees":
                await bound.users.update_one(
                    {"_id": user["_id"]}, {"$unset": {"employee_access": ""}}
                )
                await bound.sessions.update_many(
                    {"user_id": uid, "active_role": "employee"},
                    {"$set": {"status": "revoked", "end_reason": "bin_permanent_delete"}},
                )
        await bound[resource.collection].delete_one({"_id": ObjectId(rid), "is_deleted": True})
        for key, version in keys:
            shared = False
            for name in [
                "application_documents",
                "employee_documents",
                "loan_case_additional_documents",
                "insurance_case_additional_documents",
                "recruitment_leads",
                "partner_kyc_documents",
                "employees",
            ]:
                if await bound[name].find_one(
                    {
                        "$or": [
                            {field: key}
                            for field in [
                                "s3_key",
                                "photo_s3_key",
                                "file_s3_key",
                                *recruitment_paths,
                                "documents.signature.value",
                            ]
                        ]
                    }
                ):
                    shared = True
                    break
            if not shared:
                kid = hashlib.sha256(f"{entry_id}:{key}:{version}".encode()).hexdigest()
                await bound.bin_file_cleanup.update_one(
                    {"_id": kid},
                    {
                        "$setOnInsert": {
                            "key": key,
                            "version_id": version,
                            "entry_id": entry_id,
                            "done": False,
                        }
                    },
                    upsert=True,
                )
        await bound.bin_entries.update_one(
            {"_id": entry["_id"], "restored_at": None}, {"$set": {"purged_at": now}}
        )
        await write_audit_log(
            bound,
            event_type="bin_record_purged",
            user_id=actor.require_id() if actor else None,
            metadata={
                "document_id": rid,
                "collection": resource.collection,
                "bin_entry_id": entry_id,
            },
        )

    async with await db.client.start_session() as session:
        await session.with_transaction(apply)
    return {
        "purged": True,
        "files_pending": await db.bin_file_cleanup.count_documents(
            {"entry_id": entry_id, "done": False}
        ),
    }


async def cleanup_files(db):
    from app.config.storage import get_storage_config
    from app.services.storage.client import get_s3_client

    failed = 0
    async for row in (
        db.bin_file_cleanup.find({"done": False})
        .sort([("last_attempt_at", 1), ("_id", 1)])
        .limit(100)
    ):
        try:
            request = {"Bucket": get_storage_config().bucket_name, "Key": row["key"]}
            if row.get("version_id"):
                request["VersionId"] = row["version_id"]
            await asyncio.to_thread(get_s3_client().delete_object, **request)
            await db.bin_file_cleanup.update_one(
                {"_id": row["_id"]}, {"$set": {"done": True}, "$unset": {"error": ""}}
            )
        except Exception:  # noqa: BLE001 -- durable sanitized retry, no secrets in logs
            failed += 1
            await db.bin_file_cleanup.update_one(
                {"_id": row["_id"]},
                {"$set": {"error": "Storage deletion pending retry", "last_attempt_at": utc_now()}},
            )
    return failed
