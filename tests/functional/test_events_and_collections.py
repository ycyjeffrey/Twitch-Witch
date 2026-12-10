from datetime import datetime, timezone

import pytest


def test_viewer_event_scope_and_statistics(client, login_as):
    login_as("u_viewer1")
    response = client.get("/api/events", params={"role": "viewer", "viewer_user_id": "u_viewer1", "limit": 500})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] > 0
    assert all(item["user_id"] == "u_viewer1" and item["event_type"] != "message" for item in data["items"])
    assert data["statistics"]["total_bits"] == sum(item["bits"] or 0 for item in data["items"])
    assert data["statistics"]["total_subscriptions"] == sum(item["event_type"] == "sub" for item in data["items"])


def test_broadcaster_events_include_anonymous_and_all_channel_types(client, login_as):
    login_as("u_shroud")
    data = client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud", "limit": 500}).json()
    assert {"follow", "sub", "sub_end", "cheer", "gifting_sub"} <= {item["event_type"] for item in data["items"]}
    anonymous = [item for item in data["items"] if item["is_anonymous"]]
    assert anonymous
    assert all(item["user_id"] is None and item["user_name"] == "Anonymous" for item in anonymous)
    assert all(item["broadcaster_id"] == "u_shroud" for item in data["items"])


def test_broadcaster_event_search_filters_by_initiator_user_id(client, login_as):
    login_as("u_shroud")
    filtered_res = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": "u_shroud", "user_id": "u_viewer1", "limit": 500},
    )
    assert filtered_res.status_code == 200
    filtered = filtered_res.json()
    assert filtered["total"] > 0
    assert all(
        item["broadcaster_id"] == "u_shroud"
        and item["user_id"] == "u_viewer1"
        and not item["is_anonymous"]
        and item["event_type"] != "message"
        for item in filtered["items"]
    )

    # Symmetry invariant: broadcaster filtering channel X by initiator Y matches viewer Y filtering by channel X
    login_as("u_viewer1")
    viewer_scoped = client.get(
        "/api/events",
        params={"role": "viewer", "viewer_user_id": "u_viewer1", "broadcaster_id": "u_shroud", "limit": 500},
    ).json()
    assert filtered["total"] == viewer_scoped["total"]
    assert [i["event_id"] for i in filtered["items"]] == [i["event_id"] for i in viewer_scoped["items"]]
    assert filtered["statistics"] == viewer_scoped["statistics"]

    # Empty user_id string behaves identically to omitted user_id (retains anonymous events)
    login_as("u_shroud")
    unfiltered = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": "u_shroud", "user_id": "", "limit": 500},
    ).json()
    assert any(item["is_anonymous"] for item in unfiltered["items"])

    # Unknown initiator user_id yields 404
    missing = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": "u_shroud", "user_id": "u_missing_actor"},
    )
    assert missing.status_code == 404


def test_event_initiators_are_scoped_to_authorized_broadcaster(client, login_as):
    # Guest -> 401
    assert client.get("/api/events/initiators").status_code == 401

    login_as("u_shroud")
    response = client.get("/api/events/initiators", params={"broadcaster_id": "u_shroud"})
    assert response.status_code == 200
    initiators = response.json()["users"]
    initiator_ids = {user["user_id"] for user in initiators}
    assert {"u_viewer1", "u_gamer99", "u_nightowl", "u_subking"} <= initiator_ids

    # Every returned initiator must have at least one non-message event on u_shroud
    sample_id = next(iter(initiator_ids))
    ev_resp = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": "u_shroud", "user_id": sample_id, "limit": 1},
    )
    assert ev_resp.status_code == 200
    assert ev_resp.json()["total"] >= 1

    login_as("u_viewer1")
    assert client.get("/api/events/initiators").status_code == 403

    login_as("u_pokimane")
    assert client.get(
        "/api/events/initiators", params={"broadcaster_id": "u_shroud"}
    ).status_code == 403


def test_user_search_scopes_and_permissions(client, login_as):
    # Broadcaster scope is public and matches by login or display name
    bc_res = client.get("/api/users/search", params={"q": "shr", "scope": "broadcaster", "limit": 5})
    assert bc_res.status_code == 200
    bc_users = bc_res.json()["users"]
    assert any(u["user_id"] == "u_shroud" for u in bc_users)
    assert all(u["is_broadcaster"] for u in bc_users)
    assert len(bc_users) <= 5

    # Chatter scope filters users who have sent messages (optionally scoped to a channel)
    ch_res = client.get(
        "/api/users/search",
        params={"q": "viewer1", "scope": "chatter", "broadcaster_id": "u_shroud"},
    )
    assert ch_res.status_code == 200
    assert any(u["user_id"] == "u_viewer1" for u in ch_res.json()["users"])

    # Initiator scope enforces auth + self-broadcaster ownership
    assert client.get("/api/users/search", params={"q": "viewer1", "scope": "initiator"}).status_code == 401

    login_as("u_viewer1")
    assert client.get("/api/users/search", params={"q": "viewer1", "scope": "initiator"}).status_code == 403

    login_as("u_pokimane")
    assert client.get(
        "/api/users/search",
        params={"q": "viewer1", "scope": "initiator", "broadcaster_id": "u_shroud"},
    ).status_code == 403

    login_as("u_shroud")
    init_res = client.get(
        "/api/users/search",
        params={"q": "viewer1", "scope": "initiator", "broadcaster_id": "u_shroud"},
    )
    assert init_res.status_code == 200
    assert any(u["user_id"] == "u_viewer1" for u in init_res.json()["users"])


def test_event_search_filters_date_and_statistics_ignore_pagination(client, login_as, emit):
    login_as("u_shroud")
    event = emit("cheer")
    today = datetime.now(timezone.utc).date().isoformat()
    params = {"role": "broadcaster", "broadcaster_id": "u_shroud", "event_type": "cheer",
              "query": "bits", "start_date": today, "end_date": today, "limit": 500}
    full = client.get("/api/events", params=params).json()
    page = client.get("/api/events", params={**params, "limit": 1}).json()
    assert event["event_id"] in {item["event_id"] for item in full["items"]}
    assert all(item["event_type"] == "cheer" for item in full["items"])
    assert page["total"] == full["total"]
    assert page["statistics"] == full["statistics"]
    assert page["statistics"]["total_bits"] == sum(item["bits"] for item in full["items"])


@pytest.mark.parametrize("params", [
    {"role": "invalid"},
    {"viewer_user_id": "u_viewer1", "event_type": "message"},
])
def test_event_role_and_type_validation(client, login_as, params):
    login_as("u_viewer1")
    assert client.get("/api/events", params=params).status_code == 422


def test_collection_idempotency_soft_remove_and_recollect(client, login_as, emit):
    login_as("u_viewer1")
    event_id = emit()["event_id"]
    payload = {"user_id": "u_viewer1", "event_id": event_id}
    for _ in range(2):
        response = client.post("/api/collections", json=payload)
        assert response.status_code == 200 and response.json()["status"] == "in_collection"
    items = client.get("/api/collections", params={"user_id": "u_viewer1"}).json()["items"]
    assert sum(item["event_id"] == event_id for item in items) == 1
    for _ in range(2):
        removed = client.delete(f"/api/collections/{event_id}", params={"user_id": "u_viewer1"})
        assert removed.status_code == 200 and removed.json()["status"] == "removed"
    assert event_id not in {item["event_id"] for item in client.get("/api/collections", params={"user_id": "u_viewer1"}).json()["items"]}
    assert client.get(f"/api/messages/{event_id}/thread").status_code == 200
    assert client.post("/api/collections", json=payload).json()["status"] == "in_collection"
    client.delete(f"/api/collections/{event_id}", params={"user_id": "u_viewer1"}).raise_for_status()


def test_collection_user_isolation_and_message_flags(client, login_as, chat, token):
    event_id = chat(token)["event_id"]
    login_as("u_viewer1")
    client.post("/api/collections", json={"user_id": "u_viewer1", "event_id": event_id}).raise_for_status()
    try:
        for viewer, expected in [("u_viewer1", True), ("u_gamer99", False)]:
            login_as(viewer)
            item = client.get("/api/messages", params={"keyword": token, "viewer_user_id": viewer}).json()["items"][0]
            assert item["is_collected"] is expected
        login_as("u_gamer99")
        client.delete(f"/api/collections/{event_id}", params={"user_id": "u_gamer99"}).raise_for_status()
        login_as("u_viewer1")
        assert event_id in {item["event_id"] for item in client.get("/api/collections", params={"user_id": "u_viewer1"}).json()["items"]}
    finally:
        login_as("u_viewer1")
        client.delete(f"/api/collections/{event_id}", params={"user_id": "u_viewer1"})


def test_collection_filter_and_sort(client, login_as, emit):
    login_as("u_chatfan")
    events = [emit("message"), emit("cheer"), emit("follow", "u_pokimane")]
    for event in reversed(events):
        client.post("/api/collections", json={"user_id": "u_chatfan", "event_id": event["event_id"]}).raise_for_status()
    try:
        for sort, key in [("collected_at", "collected_at"), ("occurred_at", "occurred_at"), ("broadcaster", "broadcaster_name")]:
            response = client.get("/api/collections", params={"user_id": "u_chatfan", "sort": sort})
            assert response.status_code == 200
            items = response.json()["items"]
            values = [item[key].casefold() for item in items]
            assert values == sorted(values, reverse=sort != "broadcaster")
        filtered = client.get("/api/collections", params={"user_id": "u_chatfan", "event_type": "cheer"}).json()
        assert events[1]["event_id"] in {item["event_id"] for item in filtered["items"]}
        assert all(item["event_type"] == "cheer" for item in filtered["items"])
    finally:
        for event in events:
            client.delete(f'/api/collections/{event["event_id"]}', params={"user_id": "u_chatfan"})


def test_collection_missing_entities_and_invalid_sort(client, login_as):
    login_as("u_viewer1")
    assert client.post("/api/collections", json={"user_id": "u_viewer1", "event_id": "missing"}).status_code == 404
    assert client.delete("/api/collections/missing", params={"user_id": "u_viewer1"}).status_code == 404
    assert client.get("/api/collections", params={"user_id": "missing"}).status_code == 403
    assert client.get("/api/collections", params={"user_id": "u_viewer1", "sort": "invalid"}).status_code == 422


def test_historical_events_cannot_be_hard_deleted(client, login_as, emit):
    login_as("u_shroud")
    event_id = emit("follow")["event_id"]
    assert client.delete(f"/api/events/{event_id}").status_code in (404, 405)
    items = client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud", "limit": 500}).json()["items"]
    assert event_id in {item["event_id"] for item in items}


def test_subscription_and_gift_sub_summaries_display_tier_numbers(client, login_as):
    from conftest import post_signed_eventsub

    login_as("u_shroud")
    expected_summaries = {}
    for tier_code, tier_num in [("1000", "Tier 1"), ("2000", "Tier 2"), ("3000", "Tier 3")]:
        sub_res = post_signed_eventsub(client, {
            "subscription": {"type": "channel.subscribe"},
            "event": {
                "broadcaster_user_id": "u_shroud",
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "tier": tier_code,
                "is_gift": False,
            },
        })
        assert sub_res.status_code == 200
        expected_summaries[sub_res.json()["event_id"]] = f"Subscribed at {tier_num}"

        gift_total = 1 if tier_code == "1000" else 3
        gift_noun = "subscription" if gift_total == 1 else "subscriptions"
        gift_res = post_signed_eventsub(client, {
            "subscription": {"type": "channel.subscription.gift"},
            "event": {
                "broadcaster_user_id": "u_shroud",
                "user_id": "u_viewer1",
                "user_name": "Viewer1",
                "user_login": "viewer1",
                "tier": tier_code,
                "total": gift_total,
            },
        })
        assert gift_res.status_code == 200
        expected_summaries[gift_res.json()["event_id"]] = f"Gifted {gift_total} {tier_num} {gift_noun}"

    items = client.get("/api/events", params={
        "role": "broadcaster",
        "broadcaster_id": "u_shroud",
        "limit": 500,
    }).json()["items"]
    by_id = {item["event_id"]: item for item in items}

    for event_id, expected_summary in expected_summaries.items():
        assert event_id in by_id
        assert by_id[event_id]["summary"] == expected_summary
        assert "1000" not in by_id[event_id]["summary"]
        assert "2000" not in by_id[event_id]["summary"]
        assert "3000" not in by_id[event_id]["summary"]
