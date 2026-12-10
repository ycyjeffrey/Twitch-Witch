from concurrent.futures import ThreadPoolExecutor

import pytest


def test_keyword_counts_are_derived_from_new_messages(client, login_as, chat, token):
    login_as("u_viewer1")
    payload = {"user_id": "u_viewer1", "keyword": token, "broadcaster_id": "u_shroud"}
    response = client.post("/api/keywords", json=payload)
    assert response.status_code == 201
    keyword_id = response.json()["keyword_id"]
    try:
        assert response.json()["total_matches"] == 0
        matching = chat(f"Tracking {token.upper()}")
        chat(token, broadcaster_id="u_pokimane")
        body = client.get("/api/keywords", params={"user_id": "u_viewer1"}).json()
        item = next(item for item in body["items"] if item["keyword_id"] == keyword_id)
        assert item["total_matches"] == item["today_matches"] == 1
        assert item["latest_matches"][0]["event_id"] == matching["event_id"]
        assert body["summary"]["total_matches"] == sum(item["total_matches"] for item in body["items"])
        assert body["summary"]["matches_today"] == sum(item["today_matches"] for item in body["items"])
        assert body["summary"]["tracked_keywords"] == len(body["items"])
    finally:
        client.delete(f"/api/keywords/{keyword_id}", params={"user_id": "u_viewer1"})


def test_keyword_duplicate_casefold_and_scope(client, login_as, token):
    payload = {"user_id": "u_viewer1", "keyword": f"Case{token}", "broadcaster_id": "u_shroud"}
    created = []
    try:
        login_as("u_viewer1")
        first = client.post("/api/keywords", json=payload)
        assert first.status_code == 201
        created.append(("u_viewer1", first.json()["keyword_id"]))
        duplicate = client.post("/api/keywords", json={**payload, "keyword": f' {payload["keyword"].upper()} '})
        assert duplicate.status_code == 409
        for extra in [{"broadcaster_id": None}, {"broadcaster_id": "u_pokimane"}, {"user_id": "u_chatfan"}]:
            merged = {**payload, **extra}
            login_as(merged["user_id"])
            response = client.post("/api/keywords", json=merged)
            assert response.status_code == 201
            created.append((response.json()["user_id"], response.json()["keyword_id"]))
    finally:
        for user_id, keyword_id in created:
            login_as(user_id)
            client.delete(f"/api/keywords/{keyword_id}", params={"user_id": user_id})


def test_keyword_lifecycle_and_owner_guard(client, login_as, token):
    login_as("u_viewer1")
    payload = {"user_id": "u_viewer1", "keyword": token, "broadcaster_id": None}
    created = client.post("/api/keywords", json=payload).json()
    path = f'/api/keywords/{created["keyword_id"]}'
    login_as("u_chatfan")
    assert client.patch(path, json={"user_id": "u_chatfan", "status": "paused"}).status_code == 404
    assert client.delete(path, params={"user_id": "u_chatfan"}).status_code == 404
    login_as("u_viewer1")
    assert client.patch(path, json={"user_id": "u_viewer1", "status": "paused"}).json()["status"] == "paused"
    assert client.patch(path, json={"user_id": "u_viewer1", "status": "active"}).json()["status"] == "active"
    assert client.delete(path, params={"user_id": "u_viewer1"}).status_code == 200
    assert created["keyword_id"] not in {item["keyword_id"] for item in client.get("/api/keywords", params={"user_id": "u_viewer1"}).json()["items"]}
    assert client.patch(path, json={"user_id": "u_viewer1", "status": "active"}).status_code == 404
    restored = client.post("/api/keywords", json=payload)
    assert restored.status_code == 201
    client.delete(f'/api/keywords/{restored.json()["keyword_id"]}', params={"user_id": "u_viewer1"}).raise_for_status()


def test_keyword_validation_and_unknown_entities(client, login_as):
    login_as("u_viewer1")
    assert client.post("/api/keywords", json={"user_id": "u_viewer1", "keyword": " "}).status_code == 422
    assert client.post("/api/keywords", json={"user_id": "missing", "keyword": "GG"}).status_code == 403
    assert client.post("/api/keywords", json={"user_id": "u_viewer1", "keyword": "GG", "broadcaster_id": "missing"}).status_code == 404
    assert client.patch("/api/keywords/missing", json={"user_id": "u_viewer1", "status": "active"}).status_code == 404
    assert client.delete("/api/keywords/missing", params={"user_id": "u_viewer1"}).status_code == 404


def test_streams_and_tag_filter(client, login_as):
    login_as("u_shroud")
    response = client.get("/api/streams", params={"broadcaster_id": "u_shroud"})
    assert response.status_code == 200
    streams = response.json()["items"]
    assert {"st_101", "st_102"} <= {stream["stream_id"] for stream in streams}
    assert all(stream["broadcaster_id"] == "u_shroud" for stream in streams)
    assert all({"title", "stream_category", "started_at", "ended_at", "vod_status", "tags",
                "message_count", "cheer_bits", "new_follows", "new_subs"} <= stream.keys() for stream in streams)
    filtered = client.get("/api/streams", params={"broadcaster_id": "u_shroud", "tag_id": "tag_1"}).json()
    assert filtered["total"] > 0
    assert all("tag_1" in {tag["tag_id"] for tag in stream["tags"]} for stream in filtered["items"])
    login_as("u_pokimane")
    assert client.get("/api/tags", params={"broadcaster_id": "u_pokimane"}).json()["items"]


def test_tag_duplicate_per_channel(client, login_as, token):
    payload = {"broadcaster_id": "u_shroud", "tag_name": token, "description": "Functional tag"}
    login_as("u_shroud")
    assert client.post("/api/tags", json=payload).status_code == 201
    assert client.post("/api/tags", json=payload).status_code == 409
    login_as("u_pokimane")
    assert client.post("/api/tags", json={**payload, "broadcaster_id": "u_pokimane"}).status_code == 201


def test_tag_optimistic_lock_conflict_and_duplicate_rename(client, login_as, token):
    login_as("u_shroud")
    first = client.post("/api/tags", json={"broadcaster_id": "u_shroud", "tag_name": token}).json()
    other = client.post("/api/tags", json={"broadcaster_id": "u_shroud", "tag_name": f"other-{token}"}).json()
    path = f'/api/tags/{first["tag_id"]}'
    payload = {"broadcaster_id": "u_shroud", "tag_name": f"renamed-{token}", "description": "updated",
               "expected_updated_at": first["updated_at"]}
    updated = client.put(path, json=payload)
    assert updated.status_code == 200
    assert updated.json()["tag_name"] == payload["tag_name"]
    assert updated.json()["updated_at"] != first["updated_at"]
    assert client.put(path, json={**payload, "description": "stale write"}).status_code == 409
    assert client.put(path, json={**payload, "tag_name": other["tag_name"],
                                 "expected_updated_at": updated.json()["updated_at"]}).status_code == 409
    login_as("u_pokimane")
    assert client.put(path, json={**payload, "broadcaster_id": "u_pokimane"}).status_code == 404


def test_tag_assignment_idempotency_and_removal(client, login_as, token):
    login_as("u_shroud")
    tag = client.post("/api/tags", json={"broadcaster_id": "u_shroud", "tag_name": token}).json()
    payload = {"broadcaster_id": "u_shroud", "tag_id": tag["tag_id"]}
    for _ in range(2):
        response = client.post("/api/streams/st_101/tags", json=payload)
        assert response.status_code == 200
        assert sum(item["tag_id"] == tag["tag_id"] for item in response.json()["tags"]) == 1
    for _ in range(2):
        response = client.delete(f'/api/streams/st_101/tags/{tag["tag_id"]}', params={"broadcaster_id": "u_shroud"})
        assert response.status_code == 200
        assert tag["tag_id"] not in {item["tag_id"] for item in response.json()["tags"]}


@pytest.mark.parametrize("stream,broadcaster,tag", [
    ("st_101", "u_shroud", "tag_3"),
    ("st_103", "u_shroud", "tag_1"),
    ("st_101", "u_pokimane", "tag_3"),
])
def test_cross_channel_stream_tag_assignment_rejected(client, login_as, stream, broadcaster, tag):
    login_as(broadcaster)
    assert client.post(f"/api/streams/{stream}/tags", json={"broadcaster_id": broadcaster, "tag_id": tag}).status_code == 400
    assert client.delete(f"/api/streams/{stream}/tags/{tag}", params={"broadcaster_id": broadcaster}).status_code == 400


def test_stream_tag_missing_entities(client, login_as):
    login_as("u_pokimane")
    assert client.get("/api/streams", params={"broadcaster_id": "missing"}).status_code == 403
    assert client.get("/api/tags", params={"broadcaster_id": "missing"}).status_code == 403
    login_as("u_shroud")
    assert client.post("/api/streams/missing/tags", json={"broadcaster_id": "u_shroud", "tag_id": "tag_1"}).status_code == 404
    assert client.post("/api/streams/st_101/tags", json={"broadcaster_id": "u_shroud", "tag_id": "missing"}).status_code == 404
    assert client.put("/api/tags/missing", json={"broadcaster_id": "u_shroud", "tag_name": "test",
                                               "expected_updated_at": "2026-01-01T00:00:00Z"}).status_code == 404


def test_concurrent_tag_edits_only_one_wins(client, login_as, token):
    login_as("u_shroud")
    tag = client.post("/api/tags", json={"broadcaster_id": "u_shroud", "tag_name": token}).json()
    def update(number):
        return client.put(f'/api/tags/{tag["tag_id"]}', json={
            "broadcaster_id": "u_shroud", "tag_name": f"{token}-{number}",
            "description": str(number), "expected_updated_at": tag["updated_at"],
        }).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, range(2))) == [200, 409]


def test_concurrent_keyword_creates_only_one_wins(client, login_as, token):
    login_as("u_viewer1")
    def create(_):
        return client.post("/api/keywords", json={"user_id": "u_viewer1", "keyword": token})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, range(2)))
    assert sorted(result.status_code for result in results) == [201, 409]
    keyword_id = next(result.json()["keyword_id"] for result in results if result.status_code == 201)
    client.delete(f"/api/keywords/{keyword_id}", params={"user_id": "u_viewer1"}).raise_for_status()
