"""Register the assigned application document permission without granting access."""

import asyncio
import sys
from pathlib import Path
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config.database import get_database
from app.features.access_control.models import Permission


async def register_permission(db: AsyncIOMotorDatabase[Any]) -> None:
    permission = Permission(
        module="customer",
        resource="application_documents",
        actions=["view", "download"],
        label="Assigned application documents",
        node_type="page",
    )
    await db.permissions.update_one(
        {"module": permission.module, "resource": permission.resource},
        {"$setOnInsert": permission.model_dump(by_alias=True, exclude={"id"})},
        upsert=True,
    )


if __name__ == "__main__":
    asyncio.run(register_permission(get_database()))
