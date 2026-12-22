"""Bound only this feature's envelopes before JSON/multipart parsing."""

from starlette.responses import JSONResponse

from app.core.response import ApiResponse


class ReviewBodyLimitsMiddleware:
    def __init__(self, app, api_prefix="/api/v1"):
        self.app = app
        self.prefix = api_prefix

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        preview = path == self.prefix + "/google-reviews/suggestions/preview"
        public = path.startswith(self.prefix + "/public/reviews/")
        if scope["type"] != "http" or scope.get("method") != "POST" or not (preview or public):
            await self.app(scope, receive, send)
            return
        limit = 1048576 + 65536 if preview else 65536
        try:
            length = int(dict(scope.get("headers", [])).get(b"content-length", b"0"))
        except ValueError:
            length = limit + 1
        body = bytearray()
        if 0 <= length <= limit:
            while True:
                item = await receive()
                if item["type"] == "http.disconnect":
                    return
                body.extend(item.get("body", b""))
                if len(body) > limit:
                    break
                if not item.get("more_body", False):
                    delivered = False

                    async def replay():
                        nonlocal delivered
                        if delivered:
                            return await receive()
                        delivered = True
                        return {"type": "http.request", "body": bytes(body), "more_body": False}

                    await self.app(scope, replay, send)
                    return
        response = ApiResponse.fail(
            code="review_upload_too_large", message="The request exceeds the supported size."
        )
        await JSONResponse(response.model_dump(mode="json"), status_code=413)(scope, receive, send)
