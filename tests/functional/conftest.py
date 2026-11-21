"""HTTP-only functional fixtures, except for resetting the mock adapter."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock":
        from app.deps import get_repo
        get_repo().reset()
    with TestClient(app) as test_client:
        yield test_client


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
