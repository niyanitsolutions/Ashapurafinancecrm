"""Unit-only session adapter for mongomock; real Mongo tests prove transaction integrity.

This deliberately does not emulate MongoDB locking, write concern or rollback. Tests
that assert atomicity/concurrency must use the disposable replica-set fixtures.
"""

import asyncio
from functools import wraps
from weakref import WeakKeyDictionary

import mongomock
from mongomock_motor import AsyncMongoMockClient

_locks = WeakKeyDictionary()


class UnitSession:
    def __init__(self, lock):
        self.lock = lock
        self.in_transaction = False

    async def commit_transaction(self):
        self.in_transaction = False

    async def abort_transaction(self):
        self.in_transaction = False

    async def with_transaction(self, callback, **kwargs):
        # Only serialize mock callbacks. Rollback/commit guarantees are never
        # inferred from this adapter; fault and concurrency suites use real replicas.
        async with self.lock:
            return await callback(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def start_transaction(self, **kwargs):
        self.in_transaction = True
        return self


def enable_unit_sessions(monkeypatch):
    async def start_session(self):
        return UnitSession(_locks.setdefault(self, asyncio.Lock()))

    monkeypatch.setattr(
        AsyncMongoMockClient, "start_session", start_session, raising=False
    )
    # Strip only this synthetic session, never a real Motor/PyMongo session.
    for name in (
        "insert_one",
        "insert_many",
        "find_one",
        "find",
        "find_one_and_update",
        "update_one",
        "update_many",
        "delete_one",
        "delete_many",
        "count_documents",
        "aggregate",
    ):
        original = getattr(mongomock.collection.Collection, name)

        def adapt(method):
            @wraps(method)
            def call(*args, **kwargs):
                if isinstance(kwargs.get("session"), UnitSession):
                    kwargs.pop("session")
                return method(*args, **kwargs)

            return call

        monkeypatch.setattr(mongomock.collection.Collection, name, adapt(original))
