"""HTTP-only functional fixtures, except for resetting the mock adapter."""

import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.deps import SESSION_COOKIE, sign_token
from app.main import app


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
def emit(client):
    def create(event_type="message", broadcaster_id="u_shroud"):
        response = client.post("/api/simulator/emit", json={
            "broadcaster_id": broadcaster_id, "event_type": event_type,
        })
        assert response.status_code == 200, response.text
        return response.json()["event"]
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
        response = client.post("/api/webhooks/eventsub", headers={
            "Twitch-Eventsub-Message-Id": uuid4().hex,
            "Twitch-Eventsub-Message-Type": "notification",
        }, json={"subscription": {"type": "channel.chat.message"}, "event": event})
        assert response.status_code == 200, response.text
        return {"event_id": response.json()["event_id"], "message_id": message_id}
    return create
