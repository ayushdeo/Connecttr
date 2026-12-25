from fastapi import APIRouter, HTTPException, Header, Depends
from pydantic import BaseModel
import hmac
import logging

from app.services.intent_service import run_intent_pipeline

router = APIRouter(prefix="/pipeline", tags=["pipeline"])

from app.core.config import API_SECRET  # validated at startup in prod


def verify_api_key(x_api_key: str = Header(None)):
    if not hmac.compare_digest((x_api_key or "").encode(), API_SECRET.encode()):
        raise HTTPException(status_code=401, detail="Invalid API Key")
    return x_api_key


class IntentReq(BaseModel):
    campaign_id: str
    org_id: str


@router.post("/classify", dependencies=[Depends(verify_api_key)])
def trigger_intent(body: IntentReq):
    """Trigger the intent classification & email push pipeline."""
    try:
        result = run_intent_pipeline(campaign_id=body.campaign_id, org_id=body.org_id)
        return {"ok": True, "result": result}
    except Exception:
        logging.getLogger("nexus").exception("Intent pipeline failed")
        raise HTTPException(status_code=500, detail="The pipeline failed; see the server log")
