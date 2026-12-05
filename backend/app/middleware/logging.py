import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.config.settings import get_settings
from app.middleware.request_id import get_request_id

access_logger = logging.getLogger("afs.access")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000
        path = request.url.path
        sensitive_prefix = get_settings().api_v1_prefix + "/partner-links/"
        if path.startswith(sensitive_prefix):
            _, separator, suffix = path[len(sensitive_prefix):].partition("/")
            path = sensitive_prefix + "[redacted]" + (separator + suffix if separator else "")
        access_logger.info(
            "%s %s -> %s (%.1fms) [%s]",
            request.method,
            path,
            response.status_code,
            duration_ms,
            get_request_id(),
        )
        return response
