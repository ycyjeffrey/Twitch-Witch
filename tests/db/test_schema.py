import psycopg
import pytest

from conftest import BASE, add_event


SEEDED_TABLES = {
    "users", "webhook_message", "stream", "tag", "stream_tag", "event",
    "message_event", "follow_event", "unfollow_event", "sub_event", "sub_end_event",
    "gifting_sub_event", "cheer_event", "collects", "tracked_keyword",
}
TABLES = SEEDED_TABLES | {"broadcaster_oauth_token"}
KINDS = {
    "message": {"message": "Test message"},
    "follow": {"followed_at": BASE},
    "unfollow": {"unfollowed_at": BASE},
    "sub": {"tier": "1000"},
    "sub_end": {"tier": "1000", "ended_at": BASE},
    "gifting_sub": {"tier": "1000", "total": 1},
    "cheer": {"bits": 1},
}


def test_sixteen_tables_and_seed_anchors(pg, seeded_mongo):
    actual = pg.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ).fetchall()
    assert {row["tablename"] for row in actual} == TABLES
    for table in sorted(SEEDED_TABLES):
        assert pg.execute(psycopg.sql.SQL("SELECT COUNT(*) AS n FROM {}").format(
            psycopg.sql.Identifier(table)
        )).fetchone()["n"] > 0
    assert pg.execute("SELECT COUNT(*) AS n FROM event").fetchone()["n"] >= 1500
    users = pg.execute("SELECT user_id FROM users WHERE user_id = ANY(%s)", (
        ["u_shroud", "u_pokimane", "u_xqc", "u_viewer1", "u_gamer99", "u_chatfan", "u_nightowl", "u_subking"],
    )).fetchall()
    assert len(users) == 8
    messages = pg.execute(
        "SELECT event_id, reply_to_event_id FROM message_event WHERE event_id LIKE 'ev_msg_%%' ORDER BY event_id"
    ).fetchall()
    assert messages[:4] == [
        {"event_id": f"ev_msg_{i}", "reply_to_event_id": f"ev_msg_{i-1}" if i > 1 else None}
        for i in range(1, 5)
    ]
    assert seeded_mongo.search_logs.count_documents({}) >= 150
    assert seeded_mongo.thread_view_logs.count_documents({}) >= 75


@pytest.mark.parametrize("kind", KINDS)
def test_subtype_mismatch_on_insert(sample, kind):
    sample.execute(
        """INSERT INTO event (event_id, broadcaster_id, user_id, event_type, occurred_at)
           VALUES ('bad_type', 't_channel', 't_alice', %s, %s)""",
        ("cheer" if kind != "cheer" else "message", BASE),
    )
    fields = {"event_id": "bad_type", **KINDS[kind]}
    with pytest.raises(psycopg.errors.CheckViolation, match="does not match"):
        sample.execute(psycopg.sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            psycopg.sql.Identifier(f"{kind}_event"),
            psycopg.sql.SQL(",").join(map(psycopg.sql.Identifier, fields)),
            psycopg.sql.SQL(",").join(psycopg.sql.Placeholder() for _ in fields),
        ), tuple(fields.values()))


@pytest.mark.parametrize("kind", ["message", "follow", "unfollow", "sub", "sub_end"])
def test_nonanonymous_subtypes_require_actor(sample, kind):
    with pytest.raises(psycopg.errors.CheckViolation, match="requires event.user_id"):
        add_event(sample, "missing_actor", kind, actor=None, **KINDS[kind])


@pytest.mark.parametrize("kind", ["cheer", "gifting_sub"])
@pytest.mark.parametrize("actor,anonymous", [("t_alice", True), (None, False)])
def test_anonymous_flags_require_matching_actor(sample, kind, actor, anonymous):
    with pytest.raises(psycopg.errors.CheckViolation, match="Anonymous flag"):
        add_event(sample, "bad_anon", kind, actor=actor, is_anonymous=anonymous, **KINDS[kind])


@pytest.mark.parametrize("kind", ["cheer", "gifting_sub"])
def test_anonymous_flag_cannot_be_changed_in_place(sample, kind):
    event_id = "t_cheer" if kind == "cheer" else "t_gift"
    with pytest.raises(psycopg.errors.CheckViolation, match="Anonymous flag"):
        sample.execute(psycopg.sql.SQL("UPDATE {} SET is_anonymous = TRUE WHERE event_id = %s").format(
            psycopg.sql.Identifier(f"{kind}_event")
        ), (event_id,))


@pytest.mark.parametrize("statement", [
    "UPDATE event SET event_type = 'cheer' WHERE event_id = 't_root'",
    "UPDATE event SET broadcaster_id = 't_other' WHERE event_id = 't_root'",
    "UPDATE event SET user_id = NULL WHERE event_id = 't_root'",
    "UPDATE event SET user_id = 't_bob' WHERE event_id = 't_root'",
    "UPDATE event SET user_id = 't_bob' WHERE event_id = 't_anon'",
    "UPDATE message_event SET event_id = 't_literal' WHERE event_id = 't_root'",
])
def test_parent_and_subtype_identity_are_protected(sample, statement):
    with pytest.raises(psycopg.errors.CheckViolation):
        sample.execute(statement)


@pytest.mark.parametrize("statement,error", [
    ("UPDATE stream SET ended_at = started_at - INTERVAL '1 second' WHERE stream_id = 't_stream'", psycopg.errors.CheckViolation),
    ("INSERT INTO tag (tag_id, broadcaster_id, tag_name) VALUES ('bad', 't_channel', '   ')", psycopg.errors.CheckViolation),
    ("INSERT INTO tag (tag_id, broadcaster_id, tag_name) VALUES ('bad', 't_channel', 'T_TAG_A')", psycopg.errors.UniqueViolation),
    ("UPDATE message_event SET message = '  ' WHERE event_id = 't_root'", psycopg.errors.CheckViolation),
    ("UPDATE sub_event SET tier = '4000' WHERE event_id = 't_sub'", psycopg.errors.CheckViolation),
    ("UPDATE sub_event SET cumulative_months = 0 WHERE event_id = 't_sub'", psycopg.errors.CheckViolation),
    ("UPDATE sub_event SET streak_months = -1 WHERE event_id = 't_sub'", psycopg.errors.CheckViolation),
    ("UPDATE sub_event SET duration_months = 0 WHERE event_id = 't_sub'", psycopg.errors.CheckViolation),
    ("UPDATE sub_end_event SET tier = 'Prime' WHERE event_id = 't_sub_end'", psycopg.errors.CheckViolation),
    ("UPDATE gifting_sub_event SET total = 0 WHERE event_id = 't_gift'", psycopg.errors.CheckViolation),
    ("UPDATE gifting_sub_event SET cumulative_total = 3 WHERE event_id = 't_gift'", psycopg.errors.CheckViolation),
    ("UPDATE cheer_event SET bits = 0 WHERE event_id = 't_cheer'", psycopg.errors.CheckViolation),
    ("UPDATE collects SET status = 'deleted' WHERE event_id = 't_root'", psycopg.errors.CheckViolation),
    ("UPDATE tracked_keyword SET status = 'deleted' WHERE keyword_id = 't_kw1'", psycopg.errors.CheckViolation),
    ("UPDATE tracked_keyword SET keyword = ' ' WHERE keyword_id = 't_kw1'", psycopg.errors.CheckViolation),
    ("INSERT INTO users (user_id, login, display_name) VALUES ('bad', 't_alice', 'Duplicate')", psycopg.errors.UniqueViolation),
    ("INSERT INTO collects (user_id, event_id) VALUES ('t_alice', 't_root')", psycopg.errors.UniqueViolation),
    ("INSERT INTO event (event_id, broadcaster_id, event_type, occurred_at) VALUES ('bad', 't_channel', 'raid', NOW())", psycopg.errors.CheckViolation),
])
def test_domains_and_uniqueness(sample, statement, error):
    with pytest.raises(error):
        sample.execute(statement)


@pytest.mark.parametrize("channel,keyword", [("t_channel", "gg"), (None, "100%_READY\\DONE")])
def test_keyword_uniqueness_includes_null_scope(sample, channel, keyword):
    with pytest.raises(psycopg.errors.UniqueViolation):
        sample.execute(
            """INSERT INTO tracked_keyword (keyword_id, user_id, broadcaster_id, keyword)
               VALUES ('bad_keyword', 't_alice', %s, %s)""", (channel, keyword),
        )


@pytest.mark.parametrize("channel", ["t_channel", "t_other"])
def test_stream_tags_cannot_cross_channels(sample, channel):
    sample.execute("INSERT INTO tag (tag_id, broadcaster_id, tag_name) VALUES ('other_tag', 't_other', 'Other')")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        sample.execute("INSERT INTO stream_tag (stream_id, tag_id, broadcaster_id) VALUES ('t_stream', 'other_tag', %s)",
                       (channel,))


@pytest.mark.parametrize("target,error", [
    ("t_other_msg", psycopg.errors.CheckViolation),
    ("t_root", psycopg.errors.CheckViolation),
    ("t_cheer", psycopg.errors.ForeignKeyViolation),
    ("absent_message", psycopg.errors.ForeignKeyViolation),
    ("t_leaf", psycopg.errors.CheckViolation),
])
def test_reply_target_restrictions(sample, target, error):
    with pytest.raises(error):
        sample.execute("UPDATE message_event SET reply_to_event_id = %s WHERE event_id = 't_root'", (target,))


def test_reply_cross_channel_insert_is_rejected(sample):
    with pytest.raises(psycopg.errors.CheckViolation, match="same broadcaster"):
        add_event(sample, "bad_reply", "message", message="reply", reply_to_event_id="t_other_msg")


def test_orphan_supertype_is_rejected_at_transaction_boundary(sample):
    sample.execute(
        """INSERT INTO event (event_id, broadcaster_id, user_id, event_type, occurred_at)
           VALUES ('orphan', 't_channel', 't_alice', 'follow', NOW())"""
    )
    with pytest.raises(psycopg.errors.CheckViolation, match="requires a follow subtype"):
        sample.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_deleting_only_subtype_is_rejected(sample):
    sample.execute("DELETE FROM cheer_event WHERE event_id = 't_cheer'")
    with pytest.raises(psycopg.errors.CheckViolation):
        sample.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_event_delete_cascades_and_clears_reply(sample):
    sample.execute("DELETE FROM event WHERE event_id = 't_root'")
    sample.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert sample.execute("SELECT event_id FROM message_event WHERE event_id = 't_root'").fetchone() is None
    assert sample.execute("SELECT event_id FROM collects WHERE event_id = 't_root'").fetchone() is None
    assert sample.execute("SELECT reply_to_event_id FROM message_event WHERE event_id = 't_reply'").fetchone()["reply_to_event_id"] is None


def test_stream_delete_preserves_events_and_tags(sample):
    sample.execute("DELETE FROM stream WHERE stream_id = 't_stream'")
    assert sample.execute("SELECT stream_id FROM event WHERE event_id = 't_root'").fetchone()["stream_id"] is None
    assert sample.execute("SELECT COUNT(*) AS n FROM stream_tag WHERE tag_id = 't_tag_a'").fetchone()["n"] == 0
    assert sample.execute("SELECT tag_id FROM tag WHERE tag_id = 't_tag_a'").fetchone() is not None


def test_user_delete_preserves_events_but_removes_personal_data(sample):
    sample.execute("DELETE FROM users WHERE user_id = 't_alice'")
    sample.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert sample.execute("SELECT user_id FROM event WHERE event_id = 't_root'").fetchone()["user_id"] is None
    assert sample.execute("SELECT COUNT(*) AS n FROM collects WHERE user_id = 't_alice'").fetchone()["n"] == 0
    assert sample.execute("SELECT COUNT(*) AS n FROM tracked_keyword WHERE user_id = 't_alice'").fetchone()["n"] == 0


def test_parent_delete_can_detach_reply_after_reply_author_was_deleted(sample):
    sample.execute("DELETE FROM users WHERE user_id = 't_bob'")
    sample.execute("DELETE FROM event WHERE event_id = 't_root'")
    sample.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert sample.execute("SELECT reply_to_event_id FROM message_event WHERE event_id = 't_reply'").fetchone()["reply_to_event_id"] is None


def test_broadcaster_delete_cascades(sample):
    sample.execute("DELETE FROM users WHERE user_id = 't_channel'")
    sample.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for table in ("event", "stream", "tag", "stream_tag", "tracked_keyword"):
        assert sample.execute(psycopg.sql.SQL("SELECT COUNT(*) AS n FROM {} WHERE broadcaster_id = 't_channel'").format(
            psycopg.sql.Identifier(table)
        )).fetchone()["n"] == 0
    assert sample.execute("SELECT event_id FROM event WHERE event_id = 't_other_msg'").fetchone() is not None


def test_webhook_deduplication_and_set_null(sample):
    sample.execute("INSERT INTO webhook_message VALUES ('test_wh', 'notification', 'channel.cheer', DEFAULT, NULL)")
    sample.execute("UPDATE event SET twitch_message_id = 'test_wh' WHERE event_id = 't_cheer'")
    with pytest.raises(psycopg.errors.UniqueViolation), sample.transaction():
        sample.execute("UPDATE event SET twitch_message_id = 'test_wh' WHERE event_id = 't_anon'")
    sample.execute("DELETE FROM webhook_message WHERE twitch_message_id = 'test_wh'")
    assert sample.execute("SELECT twitch_message_id FROM event WHERE event_id = 't_cheer'").fetchone()["twitch_message_id"] is None


def test_broadcaster_oauth_token_constraints_and_cascade(sample):
    sample.execute(
        """INSERT INTO broadcaster_oauth_token
           (broadcaster_id, access_token_enc, refresh_token_enc, granted_scopes, expires_at, status)
           VALUES ('t_channel', 'enc_a', 'enc_r', ARRAY['moderator:read:followers'], %s, 'active')""",
        (BASE,),
    )
    with pytest.raises(psycopg.errors.CheckViolation), sample.transaction():
        sample.execute(
            "UPDATE broadcaster_oauth_token SET status = 'invalid_state' WHERE broadcaster_id = 't_channel'"
        )
    sample.execute("DELETE FROM users WHERE user_id = 't_channel'")
    assert sample.execute(
        "SELECT COUNT(*) AS n FROM broadcaster_oauth_token WHERE broadcaster_id = 't_channel'"
    ).fetchone()["n"] == 0

