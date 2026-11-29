import hashlib
import hmac
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError

from ..config import get_settings
from ..deps import Repo
from ..schemas import EventSubPayload, SimulatorRequest, SimulatorResponse, WebhookResult

router = APIRouter(tags=["eventsub"])


@router.post("/webhooks/eventsub", response_model=WebhookResult, responses={
    200: {"content": {"text/plain": {"schema": {"type": "string"}}}},
})
async def eventsub(
    request: Request,
    repo: Repo,
    message_id: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Id")] = None,
    message_timestamp: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Timestamp")] = None,
    signature: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Signature")] = None,
    message_type: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Type")] = None,
    subscription_type: Annotated[str | None, Header(alias="Twitch-Eventsub-Subscription-Type")] = None,
):
    raw_body = await request.body()
    settings = get_settings()
    if signature is not None or settings.webhook_signature_required:
        if not message_id or not message_timestamp or not signature:
            raise HTTPException(403, "Invalid Twitch EventSub signature")
        expected = "sha256=" + hmac.new(
            settings.effective_webhook_secret.encode("utf-8"),
            (message_id + message_timestamp).encode("utf-8") + raw_body,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise HTTPException(403, "Invalid Twitch EventSub signature")

    if message_type == "revocation":
        return JSONResponse({"status": "revoked"}, status_code=200)

    try:
        body = EventSubPayload.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(422, detail=exc.errors()) from exc

    if message_type == "webhook_callback_verification":
        if body.challenge is None:
            raise HTTPException(400, "Verification requires a challenge")
        return PlainTextResponse(body.challenge)
    if message_type not in (None, "notification"):
        raise HTTPException(400, "Unsupported EventSub message type")
    kind = subscription_type or body.subscription.get("type")
    if not isinstance(kind, str):
        raise HTTPException(400, "EventSub subscription type is required")
    return repo.ingest(message_id or body.notification_id or uuid4().hex, kind, body.event)


@router.post("/simulator/emit", response_model=SimulatorResponse)
def simulate(body: SimulatorRequest, repo: Repo):
    return repo.simulate(body.broadcaster_id, body.event_type)
