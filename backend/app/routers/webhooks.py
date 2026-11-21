from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import PlainTextResponse

from ..deps import Repo
from ..schemas import EventSubPayload, SimulatorRequest, SimulatorResponse, WebhookResult

router = APIRouter(tags=["eventsub"])


@router.post("/webhooks/eventsub", response_model=WebhookResult, responses={
    200: {"content": {"text/plain": {"schema": {"type": "string"}}}},
})
def eventsub(
    body: EventSubPayload,
    repo: Repo,
    message_id: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Id")] = None,
    message_type: Annotated[str | None, Header(alias="Twitch-Eventsub-Message-Type")] = None,
    subscription_type: Annotated[str | None, Header(alias="Twitch-Eventsub-Subscription-Type")] = None,
):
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
