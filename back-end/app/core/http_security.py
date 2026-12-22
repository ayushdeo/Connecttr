# app/core/http_security.py
# Response headers and the request size limit, applied to every API request.
from starlette.responses import JSONResponse

from app.core import config

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # unsubscribe links carry a token in the path: never pass it on
    "Referrer-Policy": "no-referrer",
    # The API only returns JSON plus the small unsubscribe page (inline CSS, one form).
    "Content-Security-Policy": ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'"),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    # customer and prospect data must not stay in browser or proxy caches
    "Cache-Control": "no-store",
}
if config.IS_PROD:
    HEADERS["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


def add_headers(response):
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    return response


MAX_BODY = 2 * 1024 * 1024
MAX_WEBHOOK_BODY = 40 * 1024 * 1024  # Postmark sends a reply's attachments inline


class BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Refuse oversized request bodies before they are read into memory."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = MAX_WEBHOOK_BODY if scope["path"].startswith("/emailhub/webhooks/") else MAX_BODY
        refuse = add_headers(JSONResponse({"detail": "That request is too large"}, status_code=413))
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            return await refuse(scope, receive, send)

        seen, started = 0, False

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                raise BodyTooLarge
            return message

        async def tracked(message):
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, counted, tracked)
        except BodyTooLarge:
            if started:
                raise
            await refuse(scope, receive, send)
