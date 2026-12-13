import hashlib
import hmac
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError

from ..config import get_settings
from ..deps import Repo
from ..repositories.base import RepositoryError
from ..schemas import EventSubPayload, MockEmitRequest, WebhookResult
from ..services.eventsub import fetch_channel_info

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
    event_payload = body.event
    if kind == "stream.online" and isinstance(body.event, dict):
        event_payload = dict(body.event)
        if not event_payload.get("title") or not (
            event_payload.get("game_name") or event_payload.get("category_name")
        ):
            broadcaster_id = event_payload.get("broadcaster_user_id")
            if isinstance(broadcaster_id, str) and settings.twitch_configured:
                title, game_name = await run_in_threadpool(fetch_channel_info, broadcaster_id, settings)
                if not event_payload.get("title") and title:
                    event_payload["title"] = title
                if not (event_payload.get("game_name") or event_payload.get("category_name")) and game_name:
                    event_payload["game_name"] = game_name
    return await run_in_threadpool(
        repo.ingest, message_id or body.notification_id or uuid4().hex, kind, event_payload
    )


@router.post("/simulator/emit", response_model=WebhookResult)
async def simulator_emit(request: Request, repo: Repo):
    settings = get_settings()
    if settings.data_backend != "mock":
        raise RepositoryError(404, "Not Found")

    raw_body = await request.body()
    try:
        body = MockEmitRequest.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(422, detail=exc.errors()) from exc

    broadcaster = repo.get_user(body.broadcaster_id)
    event_payload: dict[str, Any] = {
        "broadcaster_user_id": body.broadcaster_id,
        "broadcaster_user_login": broadcaster["user_login"] if broadcaster else body.broadcaster_id,
        "broadcaster_user_name": broadcaster["user_name"] if broadcaster else body.broadcaster_id,
    }

    if body.subscription_type == "stream.online":
        if body.title:
            event_payload["title"] = body.title
        if body.game_name:
            event_payload["game_name"] = body.game_name
    elif body.subscription_type == "stream.offline":
        pass
    else:
        event_payload["is_anonymous"] = body.is_anonymous
        if not body.is_anonymous:
            viewer_id = (body.user_id or "").strip() or "u_viewer1"
            viewer = repo.get_user(viewer_id)
            viewer_login = viewer["user_login"] if viewer else viewer_id
            viewer_name = viewer["user_name"] if viewer else viewer_id
            if body.subscription_type == "channel.chat.message":
                event_payload["chatter_user_id"] = viewer_id
                event_payload["chatter_user_login"] = viewer_login
                event_payload["chatter_user_name"] = viewer_name
            else:
                event_payload["user_id"] = viewer_id
                event_payload["user_login"] = viewer_login
                event_payload["user_name"] = viewer_name

        if body.subscription_type == "channel.chat.message":
            text = body.message if body.message is not None else "Hello from Mock Event Simulator!"
            event_payload["message"] = {"text": text}
            event_payload["message_id"] = f"msg_{uuid4().hex}"
            if body.color is not None:
                event_payload["color"] = body.color
            if body.reply_to_event_id is not None:
                target = str(body.reply_to_event_id)
                parent_message_id = target
                for item in repo.messages(limit=10000)["items"]:
                    if str(item["event_id"]) == target or str(item["message_id"]) == target:
                        parent_message_id = item["message_id"]
                        break
                event_payload["reply"] = {"parent_message_id": parent_message_id}
        elif body.subscription_type in ("channel.subscribe", "channel.subscription.end"):
            event_payload["tier"] = body.tier or "1000"
            event_payload["is_gift"] = body.is_gift
        elif body.subscription_type == "channel.subscription.gift":
            event_payload["tier"] = body.tier or "1000"
            event_payload["total"] = body.total if body.total is not None else 1
        elif body.subscription_type == "channel.cheer":
            event_payload["bits"] = body.bits if body.bits is not None else 100
            event_payload["message"] = body.message or ""

    return await run_in_threadpool(
        repo.ingest, body.notification_id or uuid4().hex, body.subscription_type, event_payload
    )
