"""GET-request-only ownership work reuse; nothing survives an HTTP request."""

from contextvars import ContextVar
from copy import deepcopy
from functools import wraps

_reads: ContextVar[dict | None] = ContextVar("ownership_read_scope", default=None)


class OwnershipReadScopeMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        token = _reads.set({} if scope["type"] == "http" and scope.get("method") == "GET" else None)
        try:
            await self.app(scope, receive, send)
        finally:
            _reads.reset(token)


def reuse_scope(method):
    @wraps(method)
    async def wrapped(self, employee_id):
        cache = _reads.get()
        key = (id(self.db), method.__name__, employee_id)
        if cache is not None and key in cache:
            return deepcopy(cache[key])
        value = await method(self, employee_id)
        if cache is not None:
            cache[key] = deepcopy(value)
        return value
    return wrapped
