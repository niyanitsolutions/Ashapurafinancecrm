"""Serialize an Employee assignment with reviewed deactivation."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from bson import ObjectId
from pymongo.errors import OperationFailure

from app.core.exceptions import ConflictError, ValidationError


@asynccontextmanager
async def assignment_transaction(db: Any, employee_id: str) -> AsyncIterator[Any]:
    try:
        async with await db.client.start_session() as session, session.start_transaction():
            employee = await db.employees.find_one_and_update(
                {"_id": ObjectId(employee_id), "is_deleted": False, "status": "active"},
                {"$inc": {"assignment_epoch": 1}},
                session=session,
            )
            if not employee:
                raise ValidationError("Choose an active employee for assignment.")
            if not await db.users.find_one_and_update(
                {
                    "_id": ObjectId(employee["user_id"]),
                    "is_deleted": False,
                    "status": "active",
                    "$or": [
                        {"role": "employee"},
                        {
                            "role": {"$in": ["customer", "referral_partner"]},
                            "employee_access.enabled": True,
                        },
                    ],
                },
                {"$inc": {"assignment_epoch": 1}},
                session=session,
            ):
                raise ValidationError("The employee login is unavailable for assignment.")
            yield session
    except OperationFailure as error:
        if error.code == 112 or error.has_error_label("TransientTransactionError"):
            raise ConflictError(
                "Employee or assignment changed. Refresh and review before retrying."
            ) from None
        raise
