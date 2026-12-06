# ruff: noqa: F811
"""Real responsive Chromium journey, using only a disposable loopback database."""

import asyncio
import json
import os
from pathlib import Path

import pytest
import uvicorn
from app.config.database import get_database
from app.features.auth.indexes import ensure_auth_indexes
from app.features.daily_operations.catalog import install_catalog
from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
from app.features.daily_operations.service import (
    DailyOperationsService,
    ensure_daily_operations_indexes,
)
from app.features.leads.indexes import ensure_lead_indexes
from app.security.password import hash_password
from bson import ObjectId
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401
from test_unified_operations import seed_identity, seed_team


@pytest.mark.skipif(
    os.environ.get("AFS_TARGETED_BROWSER") != "1",
    reason="Opt-in isolated browser journey",
)
async def test_targeted_responsive_disbursement_and_topup(client, real_invoice_db):
    db = real_invoice_db
    await ensure_auth_indexes(db)
    await ensure_lead_indexes(db)
    await ensure_daily_operations_indexes(db)
    await install_catalog(db)
    owner, employees = await seed_team(db)
    from app.features.daily_operations.bank_options import BankOptions

    await BankOptions(DailyOperationsService(db)).change(owner, name="Synthetic Bank")
    await db.users.update_one(
        {"_id": ObjectId(owner.id)},
        {"$set": {"password_hash": hash_password("InitialPass1!")}},
    )
    _customer, app = await seed_identity(db, "Synthetic Customer")
    await db.loan_products.insert_one(
        {
            "_id": ObjectId(app.product_id),
            "name": "Personal Loan",
            "is_deleted": False,
            "status": "active",
        }
    )
    await db.applications.update_one(
        {"_id": ObjectId(app.id)}, {"$set": {"assigned_to": employees[0][0].id}}
    )
    row = await open_linked(
        DailyOperationsService(db),
        OpenLinkedRequest(
            entity="application", record_id=app.id, require_submitted=True
        ),
        owner,
    )
    server_app = client._transport.app
    server_app.dependency_overrides[get_database] = lambda: db
    server = uvicorn.Server(
        uvicorn.Config(
            server_app, host="127.0.0.1", port=18780, log_level="error", lifespan="off"
        )
    )
    task = asyncio.create_task(server.serve())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        root = Path(__file__).resolve().parents[2]
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/targeted-improvements-ui-check.mjs"),
            cwd=root,
            env={
                **os.environ,
                "AFS_TARGETED_FIXTURE": json.dumps(
                    {"record_id": row["id"], "app_id": app.id}
                ),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 180)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await db.daily_follow_ups.count_documents({}) == 1
        assert await db.applications.count_documents({}) == 1
        print(output.decode(errors="replace"))
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task
