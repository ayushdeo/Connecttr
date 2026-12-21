# app/main.py
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import os, logging, sys
from contextlib import asynccontextmanager

# Load .env and settings before any module that reads os.environ at import.
from app.core import config
config.check_startup()

# ── Logging: emit to stdout so Render captures every line ──────────────────
logging.basicConfig(
    stream=sys.stdout,
    level=config.LOG_LEVEL,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    force=True,
)
# Quiet noisy third-party loggers
for _noisy in ("urllib3", "httpcore", "httpx", "botocore", "boto3", "pymongo", "pymongo.topology", "pymongo.connection", "pymongo.serverMonitor"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logging.getLogger("nexus").setLevel(config.LOG_LEVEL)

from app.services import error_alerts, maintenance
error_alerts.install()
if config.IS_PROD and not (os.getenv("JWT_KEY") and os.getenv("UNSUBSCRIBE_KEY")):
    logging.getLogger("nexus").warning("JWT_KEY / UNSUBSCRIBE_KEY not set: both are derived from SECRET_KEY, so "
                                       "changing SECRET_KEY will break unsubscribe links in emails already sent")

FRONTEND_ORIGIN = config.FRONTEND_ORIGIN


from app.api.campaigns import router as campaigns_router
from app.api.campaign_store import campaign_store_router
from app.api.email_hub import router as emailhub_router

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter


@asynccontextmanager
async def lifespan(_: FastAPI):
    maintenance.start()
    yield


app = FastAPI(title="Connecttr Backend", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# --- Security Headers Middleware ---
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # The API only returns JSON plus the small unsubscribe page (inline CSS, one form).
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    
    # HSTS (Production Only)
    # We can detect protocol or env var. Render sets standard headers too.
    if os.getenv("RENDER") or os.getenv("X_FORWARDED_PROTO") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        
    return response

# --- CORS ---
# STRICT: Only allow the configured production frontend origin.
FRONTEND_ORIGINS = [
    FRONTEND_ORIGIN.rstrip("/"),
]
ALLOWED_ORIGINS = [o for o in FRONTEND_ORIGINS if o]


def _origin_of(url: str) -> str:
    from urllib.parse import urlsplit
    parts = urlsplit(url or "")
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


# Pages the API serves itself (the unsubscribe form) post back to the API's own origin
TRUSTED_ORIGINS = set(ALLOWED_ORIGINS) | {o for o in [_origin_of(config.BACKEND_PUBLIC_URL)] if o}
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


# --- CSRF: cookie-authenticated writes must come from our own pages ---------------
# On the Fargate setup cookies are SameSite=None, so a hostile page could make the
# browser send them with a form post. Browsers always label cross-site requests
# (Origin / Sec-Fetch-Site); refuse those when the request carries a session.
@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    if request.method in UNSAFE_METHODS and (
            request.cookies.get("access_token") or request.cookies.get("refresh_token")):
        origin = request.headers.get("origin")
        if (origin and origin.rstrip("/") not in TRUSTED_ORIGINS) or \
                request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
    return await call_next(request)


# --- Unexpected errors: log them, show nothing internal ----------------------------
@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    # the route's pattern, not the real path: ids and tokens in it stay out of alerts
    route = getattr(request.scope.get("route"), "path", "unknown route")
    logging.getLogger("nexus").error("Unhandled error on %s %s", request.method, route, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again in a minute."},
                        status_code=500)

from starlette.middleware.sessions import SessionMiddleware

# Ensure SessionMiddleware is secure
app.add_middleware(
    SessionMiddleware,
    secret_key=config.OAUTH_SESSION_KEY,
    https_only=config.IS_PROD,  # HTTPS-only outside local dev
    same_site="lax",     # or "none" if cross-site, but usually 'lax' is safer for top-level nav unless specific cross-site needs
    max_age=3600
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True, # Required for cookies/auth
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Routers ---
# Registered before the campaign routers so /campaigns/{cid} doesn't shadow it.
@app.get("/campaigns/health")
def campaigns_health():
    return {"ok": True, "scope": "campaigns"}

app.include_router(campaigns_router)
app.include_router(campaign_store_router)
app.include_router(emailhub_router)

from app.api.sequences import router as sequences_router
app.include_router(sequences_router)

from app.api.outreach import router as outreach_router
app.include_router(outreach_router)

from app.api.mailboxes import router as mailboxes_router
app.include_router(mailboxes_router)

from app.api.public import router as public_router
app.include_router(public_router)

from app.api.privacy import router as privacy_router
app.include_router(privacy_router)

from app.api.meetings import router as meetings_router
app.include_router(meetings_router)

from app.api.analytics import router as analytics_router
app.include_router(analytics_router)

from app.api.auth import router as auth_router
app.include_router(auth_router)

from app.api.orgs import router as orgs_router
app.include_router(orgs_router)

from app.api.org_lifecycle import router as org_lifecycle_router
app.include_router(org_lifecycle_router)


from app.api.pipeline import router as pipeline_router
app.include_router(pipeline_router)

from app.api.intent_analytics import router as intent_analytics_router
app.include_router(intent_analytics_router)

# --- Health (handy for quick tests from the browser console) ---
@app.get("/")
def root():
    return {"ok": True, "service": "connecttr-backend"}

@app.get("/health")
def health():
    return {"ok": True}
