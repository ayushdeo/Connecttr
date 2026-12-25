from limits import parse
from slowapi import Limiter
from slowapi.util import get_remote_address

# Per client address. Costly and sensitive routes set their own limits with
# @limiter.limit; within_overall_limit covers everything (called from app/main.py).
# slowapi's default_limits are not used: its middleware can't see routes added with
# include_router in current FastAPI and silently skips them.
# Counts live in this process's memory: running several API processes needs a shared
# store (storage_uri="redis://...").
limiter = Limiter(key_func=get_remote_address)

# High enough for an office sharing one address, low enough to stop scraping and guessing
OVERALL = parse("600/minute")


def within_overall_limit(request) -> bool:
    path = request.url.path
    # health checks, and webhooks: authenticated, and they arrive in bursts
    if path in ("/", "/health") or path.startswith("/emailhub/webhooks/"):
        return True
    return limiter.limiter.hit(OVERALL, "overall", get_remote_address(request))
