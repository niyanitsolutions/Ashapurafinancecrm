"""KYC-only transaction ownership, including uncertain commit acknowledgement.

Do not use an auto-committing context around the callback: the installed Motor
with_transaction implementation exits that context before its commit retry loop.
"""

import asyncio
import time

from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.read_preferences import ReadPreference
from pymongo.write_concern import WriteConcern


async def publish_transaction(session, callback):
    deadline = time.monotonic() + 15
    while True:
        session.start_transaction(
            read_concern=ReadConcern("snapshot"),
            write_concern=WriteConcern("majority"),
            read_preference=ReadPreference.PRIMARY,
        )
        try:
            result = await callback(session)
        except BaseException as exc:
            if session.in_transaction:
                await session.abort_transaction()
            if (
                isinstance(exc, PyMongoError)
                and exc.has_error_label("TransientTransactionError")
                and time.monotonic() < deadline
            ):
                await asyncio.sleep(0.025)
                continue
            raise
        while True:
            try:
                await session.commit_transaction()
                return result
            except PyMongoError as exc:
                if (
                    exc.has_error_label("UnknownTransactionCommitResult")
                    and time.monotonic() < deadline
                ):
                    # Same session + transaction number: never rerun committed writes.
                    await asyncio.sleep(0.025)
                    continue
                if exc.has_error_label("TransientTransactionError") and time.monotonic() < deadline:
                    # Mongo explicitly declares the transaction aborted/retryable.
                    if session.in_transaction:
                        await session.abort_transaction()
                    break
                raise
