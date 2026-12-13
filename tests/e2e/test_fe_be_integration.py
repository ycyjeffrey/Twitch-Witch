"""Phase 4 Frontend <-> Backend contract & CORS integration tests."""

import configparser
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.deps import SESSION_COOKIE, get_repo, sign_token
from app.main import app


def _post_signed_eventsub(
    client: TestClient,
    payload: dict,
    *,
    message_id: str | None = None,
    message_type: str | None = "notification",
    subscription_type: str | None = None,
    timestamp: str = "2026-11-30T12:00:00Z",
):
    msg_id = message_id or uuid4().hex
    raw_body = json.dumps(payload).encode("utf-8")
    signature = "sha256=" + hmac.new(
        get_settings().effective_webhook_secret.encode("utf-8"),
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
    return client.post("/api/webhooks/eventsub", content=raw_body, headers=headers)


_SEEDED_BROADCASTERS = ("u_shroud", "u_pokimane", "u_xqc")
_SEEDED_VIEWERS = ("u_viewer1", "u_gamer99", "u_chatfan", "u_nightowl", "u_subking")


def _pick_broadcasters(users: list[dict]) -> list[str]:
    broadcasters = [u["user_id"] for u in users if u["is_broadcaster"]]
    seeded = [uid for uid in _SEEDED_BROADCASTERS if uid in broadcasters]
    rest = [uid for uid in broadcasters if uid not in seeded]
    return seeded + rest


def _pick_broadcaster(users: list[dict]) -> str:
    return _pick_broadcasters(users)[0]


def _pick_viewer(users: list[dict]) -> str:
    viewers = [u["user_id"] for u in users if not u["is_broadcaster"]]
    for uid in _SEEDED_VIEWERS:
        if uid in viewers:
            return uid
    return viewers[0]


def _cleanup_e2e_pg_rows(
    *,
    stream_id: str | None = None,
    tag_id: str | None = None,
    webhook_message_ids: list[str] | None = None,
) -> None:
    if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock":
        return
    from app.db import get_pg_pool

    with get_pg_pool().connection() as conn:
        if tag_id:
            conn.execute("DELETE FROM tag WHERE tag_id = %s", (tag_id,))
        if stream_id:
            conn.execute("DELETE FROM stream WHERE stream_id = %s", (stream_id,))
        for msg_id in webhook_message_ids or ():
            conn.execute(
                "DELETE FROM webhook_message WHERE twitch_message_id = %s",
                (msg_id,),
            )
        conn.commit()


def _set_session_cookie(client: TestClient, user_id: str | None) -> None:
    if user_id is None:
        client.cookies.delete(SESSION_COOKIE)
        return
    token = sign_token(
        {"user_id": user_id, "exp": int(time.time()) + 3600},
        get_settings().auth_secret,
    )
    client.cookies.set(SESSION_COOKIE, token)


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

    # Verify dark color-scheme, global interactive cursors, and Safari/WebKit Tailwind v4 datetime-edit revert fix
    assert "color-scheme: dark;" in style_css
    assert "button:not(:disabled)" in style_css and "cursor: pointer;" in style_css
    assert "button:disabled" in style_css and "cursor: not-allowed;" in style_css
    assert "::-webkit-datetime-edit" in style_css and "display: revert;" in style_css
    assert 'v-model="model"' in date_input_vue and 'type="date"' in date_input_vue
    assert "showPicker" in date_input_vue
    assert 'v-model="filters.start_date"' in event_view_vue
    assert 'v-model="filters.end_date"' in event_view_vue
    assert 'v-model="filters.start_date"' in msg_view_vue
    assert 'v-model="filters.end_date"' in msg_view_vue

    # Verify both broadcaster and viewer date range filtering work end-to-end
    users = client.get("/api/users").json()["users"]
    broadcaster_id = _pick_broadcaster(users)
    viewer_id = _pick_viewer(users)

    for role, actor_id, scope_params in (
        ("broadcaster", broadcaster_id, {"broadcaster_id": broadcaster_id}),
        ("viewer", viewer_id, {"broadcaster_id": broadcaster_id, "viewer_user_id": viewer_id}),
    ):
        _set_session_cookie(client, actor_id)
        res = client.get(
            "/api/events",
            params={
                "role": role,
                **scope_params,
                "start_date": "2020-01-01",
                "end_date": "2030-12-31",
            },
        )
        assert res.status_code == 200
        bad = client.get(
            "/api/events",
            params={
                "role": role,
                **scope_params,
                "start_date": "2026-11-10",
                "end_date": "2026-11-01",
            },
        )
        assert bad.status_code == 422


def test_b10_broadcaster_event_search_uses_initiator_selector(client):
    fe_src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    event_view_vue = (fe_src / "views" / "EventSearchView.vue").read_text(encoding="utf-8")
    msg_view_vue = (fe_src / "views" / "MessageSearchView.vue").read_text(encoding="utf-8")
    kw_view_vue = (fe_src / "views" / "KeywordTrackingView.vue").read_text(encoding="utf-8")
    lookup_vue = (fe_src / "components" / "UserLookupInput.vue").read_text(encoding="utf-8")
    en_i18n = (fe_src / "i18n" / "en.js").read_text(encoding="utf-8")

    # Verify user-exposing <select> dropdowns are replaced by UserLookupInput
    assert "t('events.initiatorLabel')" in event_view_vue
    assert "initiatorLabel: 'Event Initiator'" in en_i18n
    assert 'v-model="filters.user_id"' in event_view_vue
    assert "<UserLookupInput" in event_view_vue
    assert "<UserLookupInput" in msg_view_vue
    assert "<UserLookupInput" in kw_view_vue
    assert "<select" not in msg_view_vue
    assert "<select" not in kw_view_vue
    assert "api.searchUsers" in lookup_vue
    assert "rounded-full" in lookup_vue

    # Verify both MessageSearchView and EventSearchView render top + bottom pagination
    assert msg_view_vue.count("<SearchPagination") == 2
    assert 'position="bottom"' in msg_view_vue
    assert event_view_vue.count("<SearchPagination") == 2
    assert 'position="bottom"' in event_view_vue

    assert "user_id: isBroadcaster ? (filters.value.user_id || undefined) : undefined" in event_view_vue
    assert "broadcaster_id: isBroadcaster ? (state.broadcasterId || undefined) : (filters.value.broadcaster_id || undefined)" in event_view_vue

    users = client.get("/api/users").json()["users"]
    broadcaster_id = _pick_broadcaster(users)
    viewer_id = _pick_viewer(users)
    _set_session_cookie(client, broadcaster_id)
    res = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": broadcaster_id, "user_id": viewer_id},
    )
    assert res.status_code == 200
    assert all(item["user_id"] == viewer_id and item["broadcaster_id"] == broadcaster_id for item in res.json()["items"])


def test_b11_stream_management_tag_filter_and_mock_parity(client):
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
        encoding="utf-8",
        check=False,
    )
    assert node_check.returncode == 0, node_check.stderr

    # Verify backend rejects cross-broadcaster tag_id and filters channel streams accurately
    users = client.get("/api/users").json()["users"]
    broadcasters = _pick_broadcasters(users)
    bc_a = broadcasters[0]
    _set_session_cookie(client, bc_a)
    tags_a = client.get("/api/tags", params={"broadcaster_id": bc_a}).json()["items"]
    if tags_a and len(broadcasters) > 1:
        _set_session_cookie(client, broadcasters[1])
        cross = client.get("/api/streams", params={"broadcaster_id": broadcasters[1], "tag_id": tags_a[0]["tag_id"]})
        assert cross.status_code == 400


def test_b12_role_based_navigation_and_broadcaster_message_search(client):
    repo_root = Path(__file__).resolve().parents[2]
    fe_src = repo_root / "frontend" / "src"

    # Execute useSession.js directly in Node (using frontend/node_modules/vue) to verify 3-tier gating & redirects
    node_script = """
    import {
      GUEST_PAGES,
      ROLE_PAGES,
      DEFAULT_ROLE_PAGE,
      isPageAllowed,
      isRoleAllowed,
      useSession,
    } from './src/composables/useSession.js';

    const guestExpected = ['messages'];
    const bcExpected = ['dashboard', 'messages', 'events', 'analytics', 'streams'];
    const vwExpected = ['messages', 'events', 'collections', 'keywords'];
    if (JSON.stringify(GUEST_PAGES) !== JSON.stringify(guestExpected)) {
      throw new Error('Unexpected guest pages: ' + JSON.stringify(GUEST_PAGES));
    }
    if (JSON.stringify(ROLE_PAGES.guest) !== JSON.stringify(guestExpected)) {
      throw new Error('Unexpected ROLE_PAGES.guest: ' + JSON.stringify(ROLE_PAGES.guest));
    }
    if (JSON.stringify(ROLE_PAGES.broadcaster) !== JSON.stringify(bcExpected)) {
      throw new Error('Unexpected broadcaster pages: ' + JSON.stringify(ROLE_PAGES.broadcaster));
    }
    if (JSON.stringify(ROLE_PAGES.viewer) !== JSON.stringify(vwExpected)) {
      throw new Error('Unexpected viewer pages: ' + JSON.stringify(ROLE_PAGES.viewer));
    }
    if (
      DEFAULT_ROLE_PAGE.guest !== 'messages'
      || DEFAULT_ROLE_PAGE.broadcaster !== 'dashboard'
      || DEFAULT_ROLE_PAGE.viewer !== 'messages'
    ) {
      throw new Error('Unexpected default role pages');
    }

    const { state, isBroadcasterAuthorized, setUsers, setAuth, setRole, navigate } = useSession();
    setUsers([
      { user_id: 'u_bc_1', user_login: 'bc1', user_name: 'BC1', is_broadcaster: true },
      { user_id: 'u_vw_1', user_login: 'vw1', user_name: 'VW1', is_broadcaster: false },
    ]);
    if (state.broadcasterId !== '' || state.viewerUserId !== '') {
      throw new Error('Guest session should not pre-select any user or broadcaster identity');
    }

    // Tier 1 (Guest, authenticated=false): ONLY ['messages'] allowed
    if (state.authenticated || state.role !== 'viewer' || state.currentPage !== 'messages') {
      throw new Error('Guest session should default to viewer/messages');
    }
    if (!isPageAllowed('viewer', 'messages', false, false)) {
      throw new Error('Guest should be allowed on messages');
    }
    navigate('messages');
    if (state.currentPage !== 'messages') throw new Error('Guest navigation failed for messages');
    for (const p of ['events', 'collections', 'keywords', 'dashboard', 'analytics', 'streams']) {
      if (isPageAllowed('viewer', p, false, false) || isPageAllowed('broadcaster', p, false, false)) {
        throw new Error('Guest should NOT be allowed on ' + p);
      }
      navigate(p);
      if (state.currentPage !== 'messages') throw new Error('Guest should be blocked from ' + p);
    }
    if (isRoleAllowed('broadcaster', false, false)) {
      throw new Error('Guest should not be allowed broadcaster role');
    }
    setRole('broadcaster');
    if (state.role !== 'viewer') throw new Error('Guest should not switch to broadcaster');

    // Tier 2 (Logged-in User, authenticated=true, isBroadcaster=false)
    setAuth({
      authenticated: true,
      user: { user_id: 'u_vw_1', user_login: 'vw1', user_name: 'VW1', is_broadcaster: false },
      twitch_configured: true,
    });
    if (!state.authenticated || isBroadcasterAuthorized.value || state.role !== 'viewer') {
      throw new Error('Tier 2 user should be authenticated viewer without broadcaster access');
    }
    if (state.viewerUserId !== 'u_vw_1' || state.broadcasterId !== '') {
      throw new Error('Tier 2 user must bind viewerUserId strictly to self and keep broadcasterId empty');
    }
    for (const p of ['messages', 'events', 'collections', 'keywords']) {
      if (!isPageAllowed('viewer', p, true, false)) {
        throw new Error('Tier 2 user should be allowed on ' + p);
      }
      navigate(p);
      if (state.currentPage !== p) throw new Error('Tier 2 navigation failed for ' + p);
    }
    if (isRoleAllowed('broadcaster', true, false)) {
      throw new Error('Tier 2 user should not be allowed broadcaster role');
    }
    setRole('broadcaster');
    if (state.role !== 'viewer') throw new Error('Tier 2 user should not switch to broadcaster');
    for (const p of ['dashboard', 'analytics', 'streams']) {
      if (isPageAllowed('viewer', p, true, false) || isPageAllowed('broadcaster', p, true, false)) {
        throw new Error('Tier 2 user should NOT be allowed on ' + p);
      }
      navigate(p);
      if (state.currentPage !== 'messages') throw new Error('Tier 2 user should be blocked from ' + p);
    }

    // Tier 3 (Authorized Broadcaster, authenticated=true, isBroadcaster=true)
    setAuth(
      {
        authenticated: true,
        user: { user_id: 'u_vw_1', user_login: 'vw1', user_name: 'VW1', is_broadcaster: true },
        twitch_configured: true,
      },
      { switchToBroadcaster: true },
    );
    if (!state.authenticated || !isBroadcasterAuthorized.value || state.role !== 'broadcaster' || state.currentPage !== 'dashboard') {
      throw new Error('Tier 3 broadcaster should unlock broadcaster dashboard');
    }
    if (state.broadcasterId !== 'u_vw_1' || state.viewerUserId !== 'u_vw_1') {
      throw new Error('Tier 3 broadcaster must bind broadcasterId and viewerUserId strictly to self');
    }
    for (const p of ['dashboard', 'messages', 'events', 'analytics', 'streams']) {
      if (!isPageAllowed('broadcaster', p, true, true)) {
        throw new Error('Tier 3 broadcaster should be allowed on ' + p);
      }
    }

    // Disallowed navigation in broadcaster mode redirects to dashboard
    navigate('collections');
    if (state.currentPage !== 'dashboard') throw new Error('Broadcaster should not enter collections');

    // Switching broadcaster -> viewer while on broadcaster-only page ('streams') redirects to 'messages'
    navigate('streams');
    setRole('viewer');
    if (state.currentPage !== 'messages') throw new Error('Viewer should redirect from streams to messages');

    // Disallowed navigation in viewer mode redirects to messages
    navigate('analytics');
    if (state.currentPage !== 'messages') throw new Error('Viewer should not enter analytics');

    // Shared page ('events' or 'messages') stays in place across role switches
    navigate('events');
    setRole('broadcaster');
    if (state.currentPage !== 'events') throw new Error('Shared events page should stay active');
    navigate('messages');
    setRole('viewer');
    if (state.currentPage !== 'messages') throw new Error('Shared messages page should stay active');

    // Switching viewer -> broadcaster while on viewer-only page ('keywords') redirects to 'dashboard'
    navigate('keywords');
    setRole('broadcaster');
    if (state.currentPage !== 'dashboard') throw new Error('Broadcaster should redirect from keywords to dashboard');

    // Revoke broadcaster -> locks back to Tier 2 (viewer pages allowed, broadcaster blocked)
    setAuth({
      authenticated: true,
      user: { user_id: 'u_vw_1', user_login: 'vw1', user_name: 'VW1', is_broadcaster: false },
      twitch_configured: true,
    });
    if (!state.authenticated || isBroadcasterAuthorized.value || state.role !== 'viewer' || state.currentPage !== 'messages') {
      throw new Error('Revoking broadcaster should lock back to Tier 2 viewer/messages');
    }
    if (state.broadcasterId !== '' || state.viewerUserId !== 'u_vw_1') {
      throw new Error('Revoking broadcaster should clear broadcasterId while preserving self viewerUserId');
    }
    navigate('collections');
    if (state.currentPage !== 'collections') throw new Error('Tier 2 after revoke should allow collections');
    setRole('broadcaster');
    if (state.role !== 'viewer') throw new Error('Tier 2 after revoke should block broadcaster role');

    // Revoke All / Logout -> locks back to Tier 1 (['messages'] only)
    setAuth({ authenticated: false, user: null, twitch_configured: true });
    if (state.authenticated || state.role !== 'viewer' || state.currentPage !== 'messages') {
      throw new Error('Logout should revert to Tier 1 guest viewer/messages');
    }
    if (state.broadcasterId !== '' || state.viewerUserId !== '') {
      throw new Error('Logout should clear both broadcasterId and viewerUserId');
    }
    navigate('events');
    if (state.currentPage !== 'messages') throw new Error('Guest after logout should block events');
    navigate('collections');
    if (state.currentPage !== 'messages') throw new Error('Guest after logout should block collections');
    """
    node_res = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=repo_root / "frontend",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert node_res.returncode == 0, node_res.stderr

    # Verify component templates enforce 3-tier visibility, no identity switchers, revoke controls, and broadcaster-scoped Message Search
    sidebar_vue = (fe_src / "components" / "SidebarNav.vue").read_text(encoding="utf-8")
    en_i18n = (fe_src / "i18n" / "en.js").read_text(encoding="utf-8")
    app_vue = (fe_src / "App.vue").read_text(encoding="utf-8")
    msg_vue = (fe_src / "views" / "MessageSearchView.vue").read_text(encoding="utf-8")
    event_vue = (fe_src / "views" / "EventSearchView.vue").read_text(encoding="utf-8")
    thread_vue = (fe_src / "components" / "ThreadModal.vue").read_text(encoding="utf-8")

    assert 'v-for="item in visibleNavItems"' in sidebar_vue
    assert 'v-model="state.broadcasterId"' not in sidebar_vue
    assert 'v-model="state.viewerUserId"' not in sidebar_vue
    assert "EventSub Simulator" not in sidebar_vue
    assert "t('sidebar.loginWithTwitch')" in sidebar_vue
    assert "t('sidebar.authorizeBroadcaster')" in sidebar_vue
    assert "t('sidebar.revokeBroadcaster')" in sidebar_vue
    assert "t('sidebar.revokeAll')" in sidebar_vue
    assert "https://www.twitch.tv/settings/connections" in sidebar_vue
    assert "t('sidebar.syncEventSub')" in sidebar_vue
    assert "loginWithTwitch: 'Login with Twitch'" in en_i18n
    assert "authorizeBroadcaster: 'Authorize Broadcaster'" in en_i18n
    assert "revokeBroadcaster: 'Revoke Broadcaster'" in en_i18n
    assert "revokeAll: 'Revoke All & Disconnect'" in en_i18n
    assert "syncEventSub: 'Sync EventSub'" in en_i18n
    assert 'v-if="isBroadcasterAuthorized"' in sidebar_vue
    assert "resolveRoleForAuth(state.role, state.authenticated, isBc, isAdm)" in app_vue
    assert "resolvePageForRole(effectiveRole, state.currentPage, state.authenticated, isBc, isAdm)" in app_vue
    assert "broadcaster_id: isBroadcaster ? state.broadcasterId : filters.value.broadcaster_id" in msg_vue
    assert 'v-if="state.authenticated && state.role === \'viewer\'"' in msg_vue
    assert ':show-bookmark="state.authenticated && state.role === \'viewer\'"' in msg_vue
    assert 'v-if="state.authenticated && state.role === \'viewer\'"' in event_vue
    assert 'v-if="showBookmark"' in thread_vue

    # Verify broadcaster-scoped message search returns only that broadcaster's messages
    users = client.get("/api/users").json()["users"]
    broadcaster_id = _pick_broadcaster(users)
    _set_session_cookie(client, broadcaster_id)
    res = client.get(
        "/api/messages",
        params={"broadcaster_id": broadcaster_id, "viewer_user_id": broadcaster_id},
    )
    assert res.status_code == 200
    assert all(m["broadcaster_id"] == broadcaster_id for m in res.json()["items"])


def test_full_frontend_seven_views_workflow_against_backend(client):
    # 0. App.vue initial user bootstrap
    users_res = client.get("/api/users")
    assert users_res.status_code == 200
    users = users_res.json()["users"]
    broadcaster_id = _pick_broadcaster(users)
    viewer_id = _pick_viewer(users)

    # 1. DashboardView
    _set_session_cookie(client, broadcaster_id)
    dash = client.get("/api/dashboard", params={"broadcaster_id": broadcaster_id, "period": "7d"})
    assert dash.status_code == 200
    assert "metrics" in dash.json() and "event_activity" in dash.json()

    # 2. MessageSearchView + ThreadModal
    _set_session_cookie(client, viewer_id)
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
    _set_session_cookie(client, broadcaster_id)
    evs = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": broadcaster_id},
    )
    assert evs.status_code == 200
    assert "statistics" in evs.json()
    ev_id = evs.json()["items"][0]["event_id"]

    _set_session_cookie(client, viewer_id)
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

    # 5. StreamManagementView (EventSub stream.online + create tag + attach + detach + stream.offline + delete tag)
    _set_session_cookie(client, broadcaster_id)
    e2e_token = uuid4().hex
    online_msg_id = f"e2e_online_{e2e_token}"
    offline_msg_id = f"e2e_offline_{e2e_token}"
    expected_stream_id = f"st_e2e_{e2e_token}"
    created_tag_id: str | None = None
    created_webhook_ids: list[str] = []
    try:
        created_webhook_ids.append(online_msg_id)
        st_online = _post_signed_eventsub(
            client,
            {
                "event": {
                    "id": expected_stream_id,
                    "broadcaster_user_id": broadcaster_id,
                    "title": "E2E Scrim Session",
                    "game_name": "Valorant",
                },
            },
            message_id=online_msg_id,
            subscription_type="stream.online",
        )
        assert st_online.status_code == 200
        assert st_online.json()["status"] == "accepted"
        assert st_online.json()["duplicate"] is False
        stream_id = st_online.json()["stream_id"]
        assert stream_id == expected_stream_id

        tag_create = client.post(
            "/api/tags",
            json={"broadcaster_id": broadcaster_id, "tag_name": "E2E_Tag", "description": "Integration check"},
        )
        assert tag_create.status_code == 201
        tag_id = tag_create.json()["tag_id"]
        created_tag_id = tag_id

        attach = client.post(
            f"/api/streams/{stream_id}/tags",
            json={"broadcaster_id": broadcaster_id, "tag_id": tag_id},
        )
        assert attach.status_code == 200
        assert any(str(t["tag_id"]) == str(tag_id) for t in attach.json()["tags"])

        # B11: Verify StreamManagementView wires tag_id filter and removes manual stream CRUD controls
        stream_view_vue = (
            Path(__file__).resolve().parents[2] / "frontend" / "src" / "views" / "StreamManagementView.vue"
        ).read_text(encoding="utf-8")
        assert 'id="stream-filter-tag"' in stream_view_vue
        assert 'v-model="filterTagId"' in stream_view_vue
        assert "tag_id: filterTagId.value || undefined" in stream_view_vue
        for forbidden in ("Start Stream Session", "createStream", "updateStream", "End Stream"):
            assert forbidden not in stream_view_vue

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

        created_webhook_ids.append(offline_msg_id)
        st_offline = _post_signed_eventsub(
            client,
            {
                "event": {
                    "broadcaster_user_id": broadcaster_id,
                    "ended_at": datetime.now(timezone.utc).isoformat(),
                },
            },
            message_id=offline_msg_id,
            subscription_type="stream.offline",
        )
        assert st_offline.status_code == 200
        assert st_offline.json()["stream_id"] == stream_id
        ended_stream = next(
            s for s in client.get("/api/streams", params={"broadcaster_id": broadcaster_id}).json()["items"]
            if s["stream_id"] == stream_id
        )
        assert ended_stream["ended_at"] is not None

        del_tag = client.delete(f"/api/tags/{tag_id}", params={"broadcaster_id": broadcaster_id})
        assert del_tag.status_code == 200
        created_tag_id = None

        # 6. AnalyticsView (Overview + Follower Drawer + Interaction Lab)
        assert client.get("/api/analytics/overview", params={"broadcaster_id": broadcaster_id, "period": "7d"}).status_code == 200
        assert client.get("/api/analytics/followers/changes", params={"broadcaster_id": broadcaster_id, "period": "7d"}).status_code == 200
        assert client.get("/api/analytics/tag-performance", params={"broadcaster_id": broadcaster_id}).status_code == 200
        assert client.get("/api/analytics/top-interactors", params={"broadcaster_id": broadcaster_id}).status_code == 200
        assert client.get("/api/analytics/behavior-insights", params={"broadcaster_id": broadcaster_id}).status_code == 200
        assert client.get(f"/api/analytics/stream-timeline/{stream_id}").status_code == 200

        # 7. Simulator endpoint: enabled in mock backend for TA testing, disabled (404) in database backend
        sim = client.post("/api/simulator/emit", json={"broadcaster_id": broadcaster_id, "event_type": "cheer"})
        if get_settings().data_backend == "mock":
            assert sim.status_code == 422
        else:
            assert sim.status_code in (404, 405)
    finally:
        _cleanup_e2e_pg_rows(
            stream_id=expected_stream_id,
            tag_id=created_tag_id,
            webhook_message_ids=created_webhook_ids,
        )


def test_cross_platform_windows_and_unix_support(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]

    # 1. pytest.ini exists at repo root and configures pythonpath containing backend
    pytest_ini = repo_root / "pytest.ini"
    assert pytest_ini.is_file()
    cfg = configparser.ConfigParser()
    cfg.read(pytest_ini, encoding="utf-8")
    assert "pytest" in cfg
    assert "backend" in cfg["pytest"].get("pythonpath", "").split()

    # 2. .gitattributes exists at repo root and enforces eol=lf
    gitattributes = repo_root / ".gitattributes"
    assert gitattributes.is_file()
    gitattributes_text = gitattributes.read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in gitattributes_text
    assert "eol=lf" in gitattributes_text

    # 3. scripts/backup_db.py --help succeeds with exit code 0
    backup_script = repo_root / "scripts" / "backup_db.py"
    assert backup_script.is_file()
    help_res = subprocess.run(
        [sys.executable, str(backup_script), "--help"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert help_res.returncode == 0, help_res.stderr
    assert "export" in help_res.stdout and "restore" in help_res.stdout

    # 4. scripts/backup_db.py restore fails cleanly when backup files are absent or corrupt,
    #    even on Traditional Chinese Windows (PYTHONIOENCODING=cp950) with non-ASCII paths.
    cp950_env = {**os.environ, "PYTHONIOENCODING": "cp950"}
    missing_dir = tmp_path / "備份測試_missing"
    missing_res = subprocess.run(
        [
            sys.executable,
            str(backup_script),
            "restore",
            "--backup-dir",
            str(missing_dir),
        ],
        cwd=repo_root,
        env=cp950_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert missing_res.returncode != 0
    assert "備份測試_missing" in missing_res.stderr

    corrupt_dir = tmp_path / "corrupt_utf16"
    corrupt_dir.mkdir(parents=True, exist_ok=True)
    (corrupt_dir / "postgres_backup.sql").write_bytes(b"-- valid non-empty sql\n")
    (corrupt_dir / "mongo_backup.archive.gz").write_bytes(b"\xff\xfenot-a-gzip-stream")
    corrupt_res = subprocess.run(
        [
            sys.executable,
            str(backup_script),
            "restore",
            "--backup-dir",
            str(corrupt_dir),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert corrupt_res.returncode != 0
    assert "gzip" in corrupt_res.stderr.lower()

    # 5. In DB mode (not mock), export produces valid UTF-8 SQL and gzip MongoDB archive
    if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
        bk_dir = tmp_path / "bk"
        export_res = subprocess.run(
            [
                sys.executable,
                str(backup_script),
                "export",
                "--backup-dir",
                str(bk_dir),
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert export_res.returncode == 0, export_res.stderr
        pg_sql = bk_dir / "postgres_backup.sql"
        mongo_gz = bk_dir / "mongo_backup.archive.gz"
        assert pg_sql.is_file() and pg_sql.stat().st_size > 0
        sql_text = pg_sql.read_text(encoding="utf-8")
        assert "PostgreSQL" in sql_text or "SET " in sql_text
        assert mongo_gz.is_file() and mongo_gz.stat().st_size > 2
        assert mongo_gz.read_bytes()[:2] == b"\x1f\x8b"

