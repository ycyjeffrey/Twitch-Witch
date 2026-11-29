"""Phase 4 Frontend <-> Backend contract & CORS integration tests."""

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.deps import get_repo
from app.main import app


@pytest.fixture
def client():
    if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock":
        get_repo().reset()
    with TestClient(app) as c:
        yield c


def test_cors_preflight_allows_vite_frontend_origin(client):
    res = client.options(
        "/api/messages",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") in ("*", "http://localhost:5173")


def test_frontend_api_client_defaults_to_http_mode():
    api_js = (
        Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "index.js"
    ).read_text(encoding="utf-8")
    assert "import.meta.env.VITE_API_MODE || 'http'" in api_js


def test_b09_dark_date_inputs_and_event_date_range_filtering(client):
    root = Path(__file__).resolve().parents[2] / "frontend" / "src"
    style_css = (root / "style.css").read_text(encoding="utf-8")
    date_input_vue = (root / "components" / "DateFilterInput.vue").read_text(encoding="utf-8")
    event_view_vue = (root / "views" / "EventSearchView.vue").read_text(encoding="utf-8")
    msg_view_vue = (root / "views" / "MessageSearchView.vue").read_text(encoding="utf-8")

    # Verify dark color-scheme and Safari/WebKit Tailwind v4 datetime-edit revert fix
    assert "color-scheme: dark;" in style_css
    assert "::-webkit-datetime-edit" in style_css and "display: revert;" in style_css
    assert 'v-model="model"' in date_input_vue and 'type="date"' in date_input_vue
    assert "showPicker" in date_input_vue
    assert 'v-model="filters.start_date"' in event_view_vue
    assert 'v-model="filters.end_date"' in event_view_vue
    assert 'v-model="filters.start_date"' in msg_view_vue
    assert 'v-model="filters.end_date"' in msg_view_vue

    # Verify both broadcaster and viewer date range filtering work end-to-end
    users = client.get("/api/users").json()["users"]
    broadcaster_id = next(u["user_id"] for u in users if u["is_broadcaster"])
    viewer_id = next(u["user_id"] for u in users if not u["is_broadcaster"])

    for role in ("broadcaster", "viewer"):
        res = client.get(
            "/api/events",
            params={
                "role": role,
                "broadcaster_id": broadcaster_id,
                "viewer_user_id": viewer_id,
                "start_date": "2020-01-01",
                "end_date": "2030-12-31",
            },
        )
        assert res.status_code == 200
        bad = client.get(
            "/api/events",
            params={
                "role": role,
                "broadcaster_id": broadcaster_id,
                "viewer_user_id": viewer_id,
                "start_date": "2026-11-10",
                "end_date": "2026-11-01",
            },
        )
        assert bad.status_code == 422


def test_b10_broadcaster_event_search_uses_initiator_selector(client):
    event_view_vue = (
        Path(__file__).resolve().parents[2] / "frontend" / "src" / "views" / "EventSearchView.vue"
    ).read_text(encoding="utf-8")
    assert "Event Initiator" in event_view_vue
    assert 'v-model="filters.user_id"' in event_view_vue
    assert "user_id: isBroadcaster ? (filters.value.user_id || undefined) : undefined" in event_view_vue
    assert "broadcaster_id: isBroadcaster ? state.broadcasterId : (filters.value.broadcaster_id || undefined)" in event_view_vue

    users = client.get("/api/users").json()["users"]
    broadcaster_id = next(u["user_id"] for u in users if u["is_broadcaster"])
    viewer_id = next(u["user_id"] for u in users if not u["is_broadcaster"])
    res = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": broadcaster_id, "user_id": viewer_id},
    )
    assert res.status_code == 200
    assert all(item["user_id"] == viewer_id and item["broadcaster_id"] == broadcaster_id for item in res.json()["items"])


def test_b11_stream_management_tag_filter_and_mock_parity(client):
    import subprocess

    repo_root = Path(__file__).resolve().parents[2]
    stream_view_vue = (repo_root / "frontend" / "src" / "views" / "StreamManagementView.vue").read_text(encoding="utf-8")
    assert 'id="stream-filter-tag"' in stream_view_vue
    assert "toggleTagFilter" in stream_view_vue
    assert "st.stream_category" in stream_view_vue
    assert "tag_id: filterTagId.value || undefined" in stream_view_vue

    # Verify frontend mockData.js getStreams handles both numeric and string tag_id plus stream_category/total
    node_check = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            (
                "import { mockApi } from './frontend/src/api/mockData.js';"
                "const all = await mockApi.getStreams({ broadcaster_id: 'u_streamer_abc' });"
                "const byStr = await mockApi.getStreams({ broadcaster_id: 'u_streamer_abc', tag_id: '1' });"
                "const byNum = await mockApi.getStreams({ broadcaster_id: 'u_streamer_abc', tag_id: 1 });"
                "if (!all.total || !byStr.items.length || byStr.total !== byNum.total) process.exit(1);"
                "if (!byStr.items.every(s => s.stream_category && s.tags.some(t => String(t.tag_id) === '1'))) process.exit(1);"
            ),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert node_check.returncode == 0, node_check.stderr

    # Verify backend rejects cross-broadcaster tag_id and filters channel streams accurately
    users = client.get("/api/users").json()["users"]
    broadcasters = [u["user_id"] for u in users if u["is_broadcaster"]]
    bc_a = broadcasters[0]
    tags_a = client.get("/api/tags", params={"broadcaster_id": bc_a}).json()["items"]
    if tags_a and len(broadcasters) > 1:
        cross = client.get("/api/streams", params={"broadcaster_id": broadcasters[1], "tag_id": tags_a[0]["tag_id"]})
        assert cross.status_code == 400


def test_full_frontend_seven_views_workflow_against_backend(client):
    # 0. App.vue initial user bootstrap
    users_res = client.get("/api/users")
    assert users_res.status_code == 200
    users = users_res.json()["users"]
    broadcaster_id = next(u["user_id"] for u in users if u["is_broadcaster"])
    viewer_id = next(u["user_id"] for u in users if not u["is_broadcaster"])

    # 1. DashboardView
    dash = client.get("/api/dashboard", params={"broadcaster_id": broadcaster_id, "period": "7d"})
    assert dash.status_code == 200
    assert "metrics" in dash.json() and "event_activity" in dash.json()

    # 2. MessageSearchView + ThreadModal
    msgs = client.get(
        "/api/messages",
        params={"keyword": "play", "broadcaster_id": broadcaster_id, "viewer_user_id": viewer_id},
    )
    assert msgs.status_code == 200
    msg_items = msgs.json()["items"]
    if msg_items:
        target_msg_id = msg_items[0]["event_id"]
        thread = client.get(f"/api/messages/{target_msg_id}/thread", params={"viewer_user_id": viewer_id})
        assert thread.status_code == 200
        assert len(thread.json()["nodes"]) >= 1

    # 3. EventSearchView + CollectionsView
    evs = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": broadcaster_id, "viewer_user_id": viewer_id},
    )
    assert evs.status_code == 200
    assert "statistics" in evs.json()
    ev_id = evs.json()["items"][0]["event_id"]

    assert client.post("/api/collections", json={"user_id": viewer_id, "event_id": ev_id}).status_code in (200, 201)
    cols = client.get("/api/collections", params={"user_id": viewer_id, "event_type": "all", "sort": "collected_at"})
    assert cols.status_code == 200
    assert any(str(i["event_id"]) == str(ev_id) for i in cols.json()["items"])
    assert client.delete(f"/api/collections/{ev_id}", params={"user_id": viewer_id}).status_code == 200

    # 4. KeywordTrackingView (create -> pause -> delete)
    kw_create = client.post(
        "/api/keywords",
        json={"user_id": viewer_id, "broadcaster_id": broadcaster_id, "keyword": "pog_e2e_test"},
    )
    assert kw_create.status_code == 201
    kw_id = kw_create.json()["keyword_id"]

    kw_patch = client.patch(f"/api/keywords/{kw_id}", json={"user_id": viewer_id, "status": "paused"})
    assert kw_patch.status_code == 200
    assert kw_patch.json()["status"] == "paused"

    kw_del = client.delete(f"/api/keywords/{kw_id}", params={"user_id": viewer_id})
    assert kw_del.status_code == 200

    # 5. StreamManagementView (create stream + create tag + attach + detach + end stream + delete tag)
    st_create = client.post(
        "/api/streams",
        json={"broadcaster_id": broadcaster_id, "title": "E2E Scrim Session", "game_name": "Valorant"},
    )
    assert st_create.status_code == 201
    stream_id = st_create.json()["stream_id"]

    tag_create = client.post(
        "/api/tags",
        json={"broadcaster_id": broadcaster_id, "tag_name": "E2E_Tag", "description": "Integration check"},
    )
    assert tag_create.status_code == 201
    tag_id = tag_create.json()["tag_id"]

    attach = client.post(
        f"/api/streams/{stream_id}/tags",
        json={"broadcaster_id": broadcaster_id, "tag_id": tag_id},
    )
    assert attach.status_code == 200
    assert any(str(t["tag_id"]) == str(tag_id) for t in attach.json()["tags"])

    # B11: Verify StreamManagementView wires tag_id filter and backend returns matching tagged stream
    stream_view_vue = (
        Path(__file__).resolve().parents[2] / "frontend" / "src" / "views" / "StreamManagementView.vue"
    ).read_text(encoding="utf-8")
    assert 'id="stream-filter-tag"' in stream_view_vue
    assert 'v-model="filterTagId"' in stream_view_vue
    assert "tag_id: filterTagId.value || undefined" in stream_view_vue

    tagged_streams = client.get(
        "/api/streams",
        params={"broadcaster_id": broadcaster_id, "tag_id": tag_id},
    )
    assert tagged_streams.status_code == 200
    assert any(s["stream_id"] == stream_id for s in tagged_streams.json()["items"])
    assert all(
        any(str(t["tag_id"]) == str(tag_id) for t in s["tags"])
        for s in tagged_streams.json()["items"]
    )

    detach = client.delete(
        f"/api/streams/{stream_id}/tags/{tag_id}",
        params={"broadcaster_id": broadcaster_id},
    )
    assert detach.status_code == 200

    # After detaching, filtering by tag_id no longer returns that stream
    after_detach = client.get(
        "/api/streams",
        params={"broadcaster_id": broadcaster_id, "tag_id": tag_id},
    )
    assert after_detach.status_code == 200
    assert all(s["stream_id"] != stream_id for s in after_detach.json()["items"])

    end_res = client.patch(f"/api/streams/{stream_id}", json={"ended_at": datetime.now(timezone.utc).isoformat()})
    assert end_res.status_code == 200
    assert end_res.json()["ended_at"] is not None

    del_tag = client.delete(f"/api/tags/{tag_id}", params={"broadcaster_id": broadcaster_id})
    assert del_tag.status_code == 200

    # 6. AnalyticsView (Overview + Follower Drawer + Interaction Lab)
    assert client.get("/api/analytics/overview", params={"broadcaster_id": broadcaster_id, "period": "7d"}).status_code == 200
    assert client.get("/api/analytics/followers/changes", params={"broadcaster_id": broadcaster_id, "period": "7d"}).status_code == 200
    assert client.get("/api/analytics/tag-performance", params={"broadcaster_id": broadcaster_id}).status_code == 200
    assert client.get("/api/analytics/top-interactors", params={"broadcaster_id": broadcaster_id}).status_code == 200
    assert client.get("/api/analytics/behavior-insights", params={"broadcaster_id": broadcaster_id}).status_code == 200
    assert client.get(f"/api/analytics/stream-timeline/{stream_id}").status_code == 200

    # 7. Sidebar EventSub Simulator
    sim = client.post("/api/simulator/emit", json={"broadcaster_id": broadcaster_id, "event_type": "cheer"})
    assert sim.status_code == 200
    assert sim.json()["status"] == "emitted"
