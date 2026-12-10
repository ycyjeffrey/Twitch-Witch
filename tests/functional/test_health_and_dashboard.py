import os

import pytest


def test_health_contract(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    expected_mode = "mock" if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock" else "database"
    assert response.json() == {"status": "ok", "mode": expected_mode, "postgres": True, "mongodb": True}


def test_users_include_anchor_roles(client):
    response = client.get("/api/users")
    assert response.status_code == 200
    users = {item["user_id"]: item for item in response.json()["users"]}
    assert {"u_shroud", "u_pokimane", "u_xqc", "u_viewer1", "u_gamer99", "u_chatfan", "u_nightowl", "u_subking"} <= users.keys()
    assert users["u_shroud"]["is_broadcaster"] is True
    assert users["u_viewer1"]["is_broadcaster"] is False
    assert all({"user_id", "user_login", "user_name", "is_broadcaster", "collection_status"} <= item.keys() for item in users.values())


@pytest.mark.parametrize("period,days", [("7d", 7), ("15d", 15), ("30d", 30)])
def test_dashboard_period_and_shape(client, login_as, period, days):
    login_as("u_shroud")
    response = client.get("/api/dashboard", params={"broadcaster_id": "u_shroud", "period": period})
    assert response.status_code == 200
    body = response.json()
    assert body["broadcaster_id"] == "u_shroud" and body["period"] == period
    assert set(body["metrics"]) == {"total_events", "messages", "followers", "total_subscriptions"}
    assert all(set(metric) == {"value", "change_pct"} for metric in body["metrics"].values())
    assert len(body["event_activity"]) == days
    assert sum(day["count"] for day in body["event_activity"]) == body["metrics"]["total_events"]["value"]
    by_type = body["event_activity_by_type"]
    expected_types = {"message", "follow", "sub", "sub_end", "gifting_sub", "cheer"}
    assert set(by_type) == expected_types
    assert all(len(series) == days for series in by_type.values())
    assert sum(day["count"] for day in by_type["message"]) == body["metrics"]["messages"]["value"]
    assert sum(day["count"] for day in by_type["follow"]) == body["metrics"]["followers"]["value"]
    assert sum(day["count"] for day in by_type["sub"]) == body["metrics"]["total_subscriptions"]["value"]
    assert all(event["broadcaster_id"] == "u_shroud" for event in body["recent_events"])
    assert all(event["event_type"] != "message" for event in body["recent_events"])


def test_dashboard_reflects_ingestion_and_channel_scope(client, login_as, emit):
    def metrics(broadcaster):
        login_as(broadcaster)
        return client.get("/api/dashboard", params={"broadcaster_id": broadcaster}).json()["metrics"]
    before, other = metrics("u_shroud"), metrics("u_pokimane")
    emit("message")
    after_msg = metrics("u_shroud")
    assert after_msg["messages"]["value"] == before["messages"]["value"] + 1
    assert after_msg["total_events"]["value"] == before["total_events"]["value"]
    emit("follow")
    after_follow = metrics("u_shroud")
    assert after_follow["messages"]["value"] == after_msg["messages"]["value"]
    assert after_follow["total_events"]["value"] == after_msg["total_events"]["value"] + 1
    assert after_follow["followers"]["value"] == after_msg["followers"]["value"] + 1
    assert metrics("u_pokimane") == other


def test_dashboard_rejects_missing_broadcaster_and_invalid_period(client, login_as):
    assert client.get("/api/dashboard").status_code == 401
    login_as("u_pokimane")
    assert client.get("/api/dashboard", params={"broadcaster_id": "missing"}).status_code == 403
    login_as("u_shroud")
    assert client.get("/api/dashboard", params={"broadcaster_id": "u_shroud", "period": "1d"}).status_code == 422
    default_resp = client.get("/api/dashboard")
    assert default_resp.status_code == 200
    assert default_resp.json()["broadcaster_id"] == "u_shroud"


def test_cors_preflight_and_interactive_docs(client):
    response = client.options("/api/messages", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] in ("*", "http://localhost:5173")
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/messages/{event_id}/thread" in paths
    assert "delete" not in paths["/api/events"]
