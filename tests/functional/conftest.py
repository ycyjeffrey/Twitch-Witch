"""HTTP-only functional fixtures, except for resetting the mock adapter."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.deps import SESSION_COOKIE, sign_token
from app.main import app


def sign_eventsub_headers(
    raw_body: bytes,
    *,
    message_id: str | None = None,
    message_type: str | None = "notification",
    subscription_type: str | None = None,
    timestamp: str = "2026-11-30T12:00:00Z",
    secret: str | None = None,
) -> dict[str, str]:
    msg_id = message_id or uuid4().hex
    signing_secret = secret if secret is not None else get_settings().effective_webhook_secret
    signature = "sha256=" + hmac.new(
        signing_secret.encode("utf-8"),
        (msg_id + timestamp).encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "Twitch-Eventsub-Message-Id": msg_id,
        "Twitch-Eventsub-Message-Timestamp": timestamp,
        "Twitch-Eventsub-Message-Signature": signature,
    }
    if message_type is not None:
        headers["Twitch-Eventsub-Message-Type"] = message_type
    if subscription_type is not None:
        headers["Twitch-Eventsub-Subscription-Type"] = subscription_type
    return headers


def post_signed_eventsub(
    client: TestClient,
    payload: dict,
    *,
    message_id: str | None = None,
    message_type: str | None = "notification",
    subscription_type: str | None = None,
    timestamp: str = "2026-11-30T12:00:00Z",
    secret: str | None = None,
):
    raw_body = json.dumps(payload).encode("utf-8")
    headers = sign_eventsub_headers(
        raw_body,
        message_id=message_id,
        message_type=message_type,
        subscription_type=subscription_type,
        timestamp=timestamp,
        secret=secret,
    )
    return client.post("/api/webhooks/eventsub", content=raw_body, headers=headers)


def set_session_cookie(
    client: TestClient,
    user_id: str,
    login_token: str | None = None,
    broadcaster_token: str | None = None,
) -> str:
    payload: dict[str, object] = {
        "user_id": user_id,
        "exp": int(time.time()) + 3600,
    }
    if login_token is not None:
        payload["login_token"] = login_token
    if broadcaster_token is not None:
        payload["broadcaster_token"] = broadcaster_token
    signed = sign_token(payload, get_settings().auth_secret)
    client.cookies.set(SESSION_COOKIE, signed)
    return signed


@pytest.fixture
def client():
    if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock":
        from app.deps import get_repo
        get_repo().reset()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login_as(client):
    def _login(
        user_id: str | None,
        login_token: str | None = None,
        broadcaster_token: str | None = None,
    ) -> str | None:
        if user_id is None:
            client.cookies.delete(SESSION_COOKIE)
            return None
        return set_session_cookie(
            client,
            user_id,
            login_token=login_token,
            broadcaster_token=broadcaster_token,
        )

    return _login


@pytest.fixture
def token():
    return uuid4().hex


@pytest.fixture
def eventsub_post(client):
    def _post(
        payload: dict,
        *,
        message_id: str | None = None,
        message_type: str | None = "notification",
        subscription_type: str | None = None,
        timestamp: str = "2026-11-30T12:00:00Z",
        secret: str | None = None,
    ):
        return post_signed_eventsub(
            client,
            payload,
            message_id=message_id,
            message_type=message_type,
            subscription_type=subscription_type,
            timestamp=timestamp,
            secret=secret,
        )

    return _post


@pytest.fixture
def emit(client):
    def create(event_type="message", broadcaster_id="u_shroud"):
        uid = uuid4().hex
        if event_type == "message":
            text = f"Test message {uid}"
            subscription_type = "channel.chat.message"
            event_payload = {
                "broadcaster_user_id": broadcaster_id,
                "chatter_user_id": "u_viewer1",
                "chatter_user_name": "Viewer1",
                "chatter_user_login": "viewer1",
                "message_id": f"test-msg-{uid}",
                "message": {"text": text},
            }
            extra = {"message": text}
        elif event_type == "cheer":
            subscription_type = "channel.cheer"
            event_payload = {
                "broadcaster_user_id": broadcaster_id,
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "bits": 100,
                "message": f"Cheer 100 bits {uid}",
            }
            extra = {"bits": 100}
        elif event_type == "sub":
            subscription_type = "channel.subscribe"
            event_payload = {
                "broadcaster_user_id": broadcaster_id,
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "tier": "1000",
            }
            extra = {"tier": "1000"}
        elif event_type == "follow":
            subscription_type = "channel.follow"
            event_payload = {
                "broadcaster_user_id": broadcaster_id,
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "followed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            }
            extra = {}
        elif event_type == "gifting_sub":
            subscription_type = "channel.subscription.gift"
            event_payload = {
                "broadcaster_user_id": broadcaster_id,
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "total": 5,
                "tier": "1000",
            }
            extra = {"gift_total": 5, "tier": "1000"}
        else:
            raise ValueError(f"Unsupported event_type: {event_type}")

        response = post_signed_eventsub(
            client,
            {"subscription": {"type": subscription_type}, "event": event_payload},
        )
        assert response.status_code == 200, response.text
        return {
            "event_id": response.json()["event_id"],
            "event_type": event_type,
            "broadcaster_id": broadcaster_id,
            **extra,
        }
    return create


@pytest.fixture
def chat(client):
    def create(text, broadcaster_id="u_shroud", user_id="u_viewer1", parent_message_id=None):
        message_id = f"test-message-{uuid4().hex}"
        event = {
            "broadcaster_user_id": broadcaster_id,
            "chatter_user_id": user_id, "chatter_user_name": "Functional Viewer",
            "chatter_user_login": "functional_viewer",
            "message_id": message_id, "message": {"text": text},
        }
        if parent_message_id:
            event["reply"] = {"parent_message_id": parent_message_id}
        response = post_signed_eventsub(
            client,
            {"subscription": {"type": "channel.chat.message"}, "event": event},
        )
        assert response.status_code == 200, response.text
        return {"event_id": response.json()["event_id"], "message_id": message_id}
    return create
