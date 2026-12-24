"""Explicit, separately approved deployment only. Never called at startup.

Run --plan to inspect definitions and existing key patterns without mutation.
Run --apply NAME for one reviewed index; all are non-unique/additive.
"""

import argparse
import asyncio
import json

from app.config.database import close_client, get_database

INDEXES = {
    "perf_followup_application_string": ("daily_follow_ups", [("application_id", 1)]),
    "perf_customer_owner": ("customers", [("primary_employee_id", 1), ("is_deleted", 1), ("_id", 1)]),
    "perf_registration_owner": ("users", [("registration_primary_employee_id", 1), ("is_deleted", 1), ("_id", 1)]),
    "perf_submitted_case_sync": ("applications", [("status", 1), ("product_category", 1), ("is_deleted", 1), ("_id", 1)]),
    "perf_portal_messages": ("communication_history", [("recipient", 1), ("is_deleted", 1), ("created_at", -1), ("_id", 1)]),
}


async def inspect_index(db, name):
    collection, keys = INDEXES[name]
    existing = await db[collection].index_information()
    equivalent = [key for key, value in existing.items() if list(value["key"]) == keys and not any(value.get(option) for option in ["sparse", "partialFilterExpression", "collation"])]
    if name in existing and name not in equivalent:
        raise RuntimeError(f"Index name {name} has a conflicting definition; review manually.")
    return collection, keys, equivalent


async def main(args):
    try:
        db = get_database()
        for name in [args.apply] if args.apply else INDEXES:
            collection, keys, equivalent = await inspect_index(db, name)
            print(json.dumps({"name": name, "collection": collection, "keys": keys, "equivalent_indexes": equivalent, "mode": "apply" if args.apply else "plan"}))
            if args.apply and not equivalent:
                await db[collection].create_index(keys, name=name)
                print(json.dumps({"name": name, "created": True}))
    finally:
        await close_client()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", choices=INDEXES)
    try:
        asyncio.run(main(parser.parse_args()))
    except Exception as exc:  # noqa: BLE001 - CLI must not print configuration/connection secrets
        raise SystemExit(f"Index operation failed ({type(exc).__name__}); no connection details logged. Review approved operational diagnostics before retrying.") from None
