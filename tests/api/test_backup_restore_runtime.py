# ruff: noqa: F811
"""Actual Database Tools rehearsal against two owned disposable databases."""

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from bson import Decimal128, ObjectId
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401


@pytest.mark.skipif(
    not os.environ.get("AFS_MONGO_TOOLS_PATH"),
    reason="Opt-in verified MongoDB Database Tools",
)
async def test_real_database_archive_restore_checksum_and_no_implicit_drop(
    real_invoice_db, tmp_path
):
    db = real_invoice_db
    root = Path(__file__).resolve().parents[2]
    target_name = "afs_restore_test_" + uuid4().hex
    target = db.client[target_name]
    await db.leads.insert_many(
        [
            {
                "_id": ObjectId(),
                "name": "Synthetic archive",
                "at": datetime(2026, 11, 30, tzinfo=UTC),
                "amount": Decimal128("123.45"),
            },
            {"_id": ObjectId(), "name": "Second synthetic row"},
        ]
    )
    await db.leads.create_index("name", unique=True)
    await db.auto_assignment_settings.insert_one(
        {"_id": "default", "distribution_pending": True, "sequence": 7}
    )
    baseline = await db.leads.find({}).sort("_id", 1).to_list(10)
    env = {
        **os.environ,
        "MONGO_URI": os.environ["AFS_INVOICE_TEST_MONGO_URI"],
        "PATH": os.environ["AFS_MONGO_TOOLS_PATH"] + os.pathsep + os.environ["PATH"],
    }

    async def command(script, *args):
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(root / "scripts" / script),
            *map(str, args),
            cwd=root,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 120)
        return process.returncode, output.decode(errors="replace")

    try:
        code, output = await command("backup.py", tmp_path, "--database", db.name)
        assert code == 0, output
        (archive,) = tmp_path.glob("*.archive.gz")
        code, output = await command(
            "restore.py", archive, "--target-database", target_name
        )
        assert code == 0 and "Dry run only" in output, output
        assert target_name not in await db.client.list_database_names()
        code, output = await command(
            "restore.py", archive, "--target-database", target_name, "--apply"
        )
        assert code == 0, output
        assert await target.leads.find({}).sort("_id", 1).to_list(10) == baseline
        assert (await target.leads.index_information())["name_1"]["unique"]
        assert await target.auto_assignment_settings.find_one(
            {"_id": "default"}
        ) == await db.auto_assignment_settings.find_one({"_id": "default"})
        code, _ = await command(
            "restore.py",
            archive,
            "--target-database",
            target_name,
            "--apply",
            "--drop",
            "--confirm-target",
            "different_target",
        )
        assert code == 2
        archive.write_bytes(archive.read_bytes() + b"tampered")
        code, output = await command(
            "restore.py", archive, "--target-database", target_name, "--apply"
        )
        assert code != 0 and "checksum mismatch" in output
        assert await target.leads.find({}).sort("_id", 1).to_list(10) == baseline
        (
            root / "docs/screenshots/afs-final-permission/backup-restore-results.json"
        ).write_text(
            '{"real_tools":true,"bson_types_preserved":true,"unique_index_restored":true,"durable_request_restored":true,"dry_run_no_writes":true,"checksum_mismatch_refused":true,"implicit_drop_refused":true}'
        )
    finally:
        assert target_name.startswith("afs_restore_test_")
        await db.client.drop_database(target_name)
