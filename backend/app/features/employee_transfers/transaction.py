"""Join existing follow-up helpers to the transfer's single Mongo transaction."""

from contextlib import AbstractAsyncContextManager


class JoinedSession(AbstractAsyncContextManager):
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def start_transaction(self):
        return self


class JoinedClient:
    def __init__(self, session):
        self.session = session

    async def start_session(self):
        return JoinedSession(self.session)


class Collection:
    def __init__(self, collection, session):
        self.collection, self.session = collection, session

    def __getattr__(self, name):
        member = getattr(self.collection, name)
        if name in {
            "find",
            "find_one",
            "insert_one",
            "insert_many",
            "update_one",
            "update_many",
            "find_one_and_update",
            "count_documents",
            "aggregate",
        }:

            def bound(*args, **kwargs):
                supplied = kwargs.get("session")
                kwargs["session"] = (
                    supplied.session
                    if isinstance(supplied, JoinedSession)
                    else supplied or self.session
                )
                return member(*args, **kwargs)

            return bound
        return member


class TransactionDB:
    def __init__(self, db, session):
        self.db, self.session = db, session
        self.client = JoinedClient(session)
        self.name = db.name

    def __getitem__(self, name):
        return Collection(self.db[name], self.session)

    def __getattr__(self, name):
        return self[name]
