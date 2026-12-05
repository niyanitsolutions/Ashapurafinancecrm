"""Bound only new Partner KYC/referral request bodies before multipart parsing."""

from starlette.responses import JSONResponse

from app.core.response import ApiResponse


class PartnerUploadLimitsMiddleware:
    def __init__(self, app, api_prefix="/api/v1"):
        self.app = app
        self.prefix = api_prefix + "/referral-partners/"

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        bounded = path.startswith((self.prefix + "kyc/", self.prefix + "me/kyc", self.prefix + "me/referrals"))
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"} or not bounded:
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        limit = 11 * 1024 * 1024 if b"multipart/form-data" in headers.get(b"content-type", b"") else 256 * 1024
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                response = JSONResponse(ApiResponse.fail(code="partner_request_too_large", message="Partner upload or form exceeds the allowed size.").model_dump(mode="json"), status_code=413)
                return await response(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body"):
                break
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
