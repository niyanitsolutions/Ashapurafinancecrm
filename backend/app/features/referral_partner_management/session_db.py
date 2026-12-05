"""Bind existing canonical repositories to a Partner transaction without changing their defaults."""

from fastapi.routing import APIRoute
from pymongo.errors import DuplicateKeyError, OperationFailure

from app.core.exceptions import ConflictError


class PartnerRoute(APIRoute):
    """A rolled-back concurrent Partner transaction is safe to retry by its key."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request):
            try:
                return await handler(request)
            except DuplicateKeyError as exc:
                raise ConflictError("A concurrent Partner request already claimed this record. Reload and retry with the same request key.") from exc
            except OperationFailure as exc:
                if exc.has_error_label("TransientTransactionError"):
                    raise ConflictError("The record changed concurrently. Reload and retry with the same request key.") from exc
                raise

        return guarded


class SessionCollection:
    def __init__(self, collection, session):
        self.collection = collection
        self.session = session

    def __getattr__(self, name):
        member = getattr(self.collection, name)
        if name in {"find", "find_one", "insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "delete_one", "delete_many", "count_documents", "aggregate"}:
            def call(*args, **kwargs):
                if kwargs.get("session") is None:
                    kwargs["session"] = self.session
                return member(*args, **kwargs)
            return call
        return member


class PartnerSessionDB:
    def __init__(self, database, session):
        self.database = database
        self.session = session
        self.client = database.client
        self.name = database.name

    def __getitem__(self, name):
        return SessionCollection(self.database[name], self.session)

    def __getattr__(self, name):
        return self[name]
