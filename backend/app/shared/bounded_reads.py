"""Drain a bounded cursor before doing application-side or related DB work."""

import inspect
import logging

from bson import ObjectId
from pymongo.errors import CursorNotFound

BATCH_SIZE = 100


def stable_sort(sort=None):
    order = list(sort or [])
    return order if any(key == "_id" for key, _ in order) else [*order, ("_id", 1)]


async def close_cursor(cursor):
    result = cursor.close()
    if inspect.isawaitable(result):
        await result


async def page(cursor, limit):
    try:
        return await cursor.to_list(length=limit)
    finally:
        await close_cursor(cursor)


async def batches(collection, query, projection, *, size=BATCH_SIZE):
    """Stable _id keysets; never yield while a server cursor remains open.

    A lost cursor can retry only its un-emitted page, once. Persistent failure
    propagates; callers never receive a silently truncated successful response.
    No blanket cursor-timeout change or concurrent consumption is used.
    """
    after = None
    while True:
        scope = query if after is None else {"$and": [query, {"_id": {"$gt": after}}]}
        for attempt in range(2):
            cursor = collection.find(scope, projection).sort("_id", 1).limit(size).batch_size(size)
            try:
                rows = await page(cursor, size)
                break
            except CursorNotFound:
                if attempt:
                    raise
                logging.getLogger(__name__).warning("MongoDB cursor lost during bounded read; retrying only the un-emitted page", extra={"collection": getattr(collection, "name", "unknown"), "batch_size": size})
        if not rows:
            return
        yield rows
        after = rows[-1]["_id"]
        if len(rows) < size:
            return


async def selected(collection, query, projection):
    """Only for a bounded ID selection, not an arbitrary collection scan."""
    result = []
    async for rows in batches(collection, query, projection):
        result.extend(rows)
    return result


async def names(collection, ids, field):
    keys = [ObjectId(value) for value in set(ids) if ObjectId.is_valid(value)]
    if not keys:
        return {}
    rows = await selected(collection, {"_id": {"$in": keys}, "is_deleted": False}, {field: 1})
    return {str(row["_id"]): row[field] for row in rows}
