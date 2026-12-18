# app/main.py
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
import os, logging, sys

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

FRONTEND_ORIGIN = config.FRONTEND_ORIGIN


from app.api.campaigns import router as campaigns_router
from app.api.campaign_store import campaign_store_router
from app.api.email_hub import router as emailhub_router

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter

app = FastAPI(title="Connecttr Backend")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# --- Security Headers Middleware ---
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    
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

from starlette.middleware.sessions import SessionMiddleware
from app.core.config import SECRET_KEY

# Ensure SessionMiddleware is secure
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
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

from app.api.meetings import router as meetings_router
app.include_router(meetings_router)

from app.api.analytics import router as analytics_router
app.include_router(analytics_router)

from app.api.auth import router as auth_router
app.include_router(auth_router)

from app.api.orgs import router as orgs_router
app.include_router(orgs_router)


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
