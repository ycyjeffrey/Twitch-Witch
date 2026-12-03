from datetime import datetime, timedelta, timezone

import pytest


def test_message_keyword_channel_chatter_filters(client, login_as, chat, token):
    first = chat(f"Unique {token} GG")
    chat(f"Unique {token} GG", broadcaster_id="u_pokimane")
    chat(f"Unique {token} GG", user_id="u_gamer99")
    login_as("u_viewer1")
    response = client.get("/api/messages", params={
        "keyword": token.upper(), "broadcaster_id": "u_shroud", "chatter_id": "u_viewer1",
        "viewer_user_id": "u_viewer1",
    })
    assert response.status_code == 200
    assert response.json()["total"] == 1
    item = response.json()["items"][0]
    assert item["event_id"] == first["event_id"]
    assert {"event_id", "message_id", "user_id", "user_name", "color", "broadcaster_id",
            "broadcaster_name", "message", "reply_to_event_id", "has_thread", "is_collected", "occurred_at"} == set(item)


def test_message_pagination_has_unpaginated_total(client, chat, token):
    for number in range(4):
        chat(f"{token} page {number}")
    full = client.get("/api/messages", params={"keyword": token}).json()
    page = client.get("/api/messages", params={"keyword": token, "limit": 2, "offset": 1}).json()
    assert page["total"] == full["total"] == 4
    assert page["items"] == full["items"][1:3]
    assert client.get("/api/messages", params={"keyword": token, "offset": 10}).json() == {"total": 4, "items": []}


def test_message_date_only_range_includes_entire_day(client, chat, token):
    chat(token)
    today = datetime.now(timezone.utc).date().isoformat()
    response = client.get("/api/messages", params={"keyword": token, "start_date": today, "end_date": today})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    assert client.get("/api/messages", params={"keyword": token, "end_date": yesterday}).json()["total"] == 0


def test_message_timestamp_range(client, chat, token):
    before = datetime.now(timezone.utc)
    chat(token)
    after = datetime.now(timezone.utc)
    response = client.get("/api/messages", params={"keyword": token, "start_date": before.isoformat(), "end_date": after.isoformat()})
    assert response.status_code == 200
    assert response.json()["total"] == 1


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"offset": -1}, {"start_date": "not-a-date"},
    {"start_date": "2026-11-20", "end_date": "2026-11-19"},
])
def test_invalid_message_filters(client, params):
    assert client.get("/api/messages", params=params).status_code == 422


def test_recursive_seed_thread_from_leaf_includes_root_and_siblings(client, login_as):
    login_as("u_viewer1")
    response = client.get("/api/messages/ev_msg_4/thread", params={"viewer_user_id": "u_viewer1"})
    assert response.status_code == 200
    body = response.json()
    assert body["root_event_id"] == "ev_msg_1" and body["focal_event_id"] == "ev_msg_4"
    nodes = body["nodes"]
    assert nodes[0]["event_id"] == "ev_msg_1" and nodes[0]["depth"] == 0
    by_id = {node["event_id"]: node for node in nodes}
    assert [by_id[f"ev_msg_{number}"]["depth"] for number in range(1, 5)] == [0, 1, 2, 3]
    assert "ev_msg_5" in by_id
    positions = {node["event_id"]: position for position, node in enumerate(nodes)}
    for node in nodes[1:]:
        parent = by_id[node["reply_to_event_id"]]
        assert parent["depth"] + 1 == node["depth"]
        assert positions[parent["event_id"]] < positions[node["event_id"]]


def test_ingested_replies_form_thread_and_collection_is_per_viewer(client, login_as, chat, token):
    root = chat(token)
    child = chat(f"Reply {token}", parent_message_id=root["message_id"])
    grandchild = chat(f"Nested {token}", parent_message_id=child["message_id"])
    login_as("u_viewer1")
    client.post("/api/collections", json={"user_id": "u_viewer1", "event_id": child["event_id"]}).raise_for_status()
    try:
        thread = client.get(f'/api/messages/{grandchild["event_id"]}/thread', params={"viewer_user_id": "u_viewer1"}).json()
        assert thread["root_event_id"] == root["event_id"]
        assert [node["depth"] for node in thread["nodes"]] == [0, 1, 2]
        assert thread["nodes"][1]["is_collected"] is True
        login_as("u_chatfan")
        other = client.get(f'/api/messages/{child["event_id"]}/thread', params={"viewer_user_id": "u_chatfan"}).json()
        assert not any(node["is_collected"] for node in other["nodes"])
        messages = client.get("/api/messages", params={"keyword": token}).json()["items"]
        assert all(item["has_thread"] for item in messages)
    finally:
        login_as("u_viewer1")
        client.delete(f'/api/collections/{child["event_id"]}', params={"user_id": "u_viewer1"})


def test_standalone_message_thread(client, chat, token):
    message = chat(token)
    result = client.get(f'/api/messages/{message["event_id"]}/thread').json()
    assert result["root_event_id"] == result["focal_event_id"] == message["event_id"]
    assert len(result["nodes"]) == 1 and result["nodes"][0]["depth"] == 0
    assert client.get("/api/messages", params={"keyword": token}).json()["items"][0]["has_thread"] is False


def test_unknown_message_or_nonmessage_thread_returns_404(client, emit):
    assert client.get("/api/messages/missing/thread").status_code == 404
    event = emit("cheer")
    assert client.get(f'/api/messages/{event["event_id"]}/thread').status_code == 404
    assert client.get("/api/messages", params={"broadcaster_id": "missing"}).status_code == 404


def test_search_treats_sql_wildcards_and_quotes_as_literal_text(client, chat, token):
    literal = f"{token} 100%_wildcard\\literal ' OR 1=1 --"
    expected = chat(literal)
    chat(f"{token} 100xxwildcard literal")
    response = client.get("/api/messages", params={"keyword": literal})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["event_id"] == expected["event_id"]


def test_seed_message_id_round_trips_into_eventsub_parent_lookup(client, chat, token):
    messages = client.get("/api/messages", params={
        "keyword": "clutch", "broadcaster_id": "u_shroud", "limit": 500,
    }).json()["items"]
    parent = next(item for item in messages if item["event_id"] == "ev_msg_1")
    child = chat(token, parent_message_id=parent["message_id"])
    tree = client.get(f'/api/messages/{child["event_id"]}/thread').json()
    assert tree["root_event_id"] == "ev_msg_1"
    assert next(node["reply_to_event_id"] for node in tree["nodes"]
                if node["event_id"] == child["event_id"]) == "ev_msg_1"
