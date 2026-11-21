from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import psycopg

from conftest import BASE


def search_params(**overrides):
    return {
        "keyword": None, "broadcaster_id": "t_channel", "chatter_id": None,
        "start_date": BASE, "end_date": BASE + timedelta(hours=1),
        "viewer_user_id": "t_alice", "limit": 100, "offset": 0, **overrides,
    }


def test_q1_literal_search_pagination_and_collection(sample, queries):
    rows = sample.execute(queries["Q1"], search_params(keyword="gg", limit=2)).fetchall()
    assert [r["event_id"] for r in rows] == ["t_leaf", "t_branch"]
    assert all(r["total"] == 4 for r in rows)
    assert rows[0]["is_collected"] is False
    rows = sample.execute(queries["Q1"], search_params(keyword="gg", offset=2)).fetchall()
    assert [r["event_id"] for r in rows] == ["t_reply", "t_root"]
    assert rows[-1]["is_collected"] is True
    literal = sample.execute(queries["Q1"], search_params(keyword="100%_ready\\done")).fetchall()
    assert [r["event_id"] for r in literal] == ["t_literal"]
    assert literal[0]["has_thread"] is False
    assert sample.execute(queries["Q1"], search_params(keyword="' OR 1=1 --")).fetchall() == []
    assert len(sample.execute(queries["Q1"], search_params(chatter_id="t_alice")).fetchall()) == 3


def test_q2_focal_leaf_finds_root_and_sibling_branch(sample, queries):
    rows = sample.execute(queries["Q2"], {"event_id": "t_leaf", "viewer_user_id": "t_alice"}).fetchall()
    assert {r["event_id"] for r in rows} == {"t_root", "t_reply", "t_branch", "t_leaf"}
    assert {r["root_event_id"] for r in rows} == {"t_root"}
    assert {r["event_id"]: r["depth"] for r in rows} == {
        "t_root": 0, "t_reply": 1, "t_branch": 1, "t_leaf": 2,
    }
    assert rows[0]["is_collected"] is True
    assert sample.execute(queries["Q2"], {"event_id": "missing", "viewer_user_id": None}).fetchall() == []


def test_q3_role_scope_anonymous_and_aggregate_totals(sample, queries):
    params = {**search_params(), "role": "viewer", "event_type": None, "query": None}
    rows = sample.execute(queries["Q3"], params).fetchall()
    assert {r["event_id"] for r in rows} == {"t_cheer", "t_gift", "t_unfollow"}
    assert rows[0]["total_bits"] == 200 and rows[0]["total_gifted_subs"] == 4
    rows = sample.execute(queries["Q3"], {**params, "role": "broadcaster"}).fetchall()
    assert len(rows) == 7
    assert rows[0]["total_bits"] == 700
    assert rows[0]["total_subscriptions"] == 1
    assert next(r for r in rows if r["event_id"] == "t_anon")["is_anonymous"] is True
    assert sample.execute(queries["Q3"], {**params, "role": "invalid"}).fetchall() == []
    assert sample.execute(queries["Q3"], {**params, "viewer_user_id": None}).fetchall() == []
    filtered = sample.execute(queries["Q3"], {**params, "event_type": "cheer", "query": "alice"}).fetchall()
    assert [r["event_id"] for r in filtered] == ["t_cheer"]


def test_q4_collections_restore_remove_and_sort(sample, queries):
    params = {"user_id": "t_alice", "event_type": "all", "sort": "occurred_at", "limit": 10, "offset": 0}
    rows = sample.execute(queries["Q4"], params).fetchall()
    assert [r["event_id"] for r in rows] == ["t_cheer", "t_root"]
    assert rows[0]["total"] == 2
    key = {"user_id": "t_alice", "event_id": "t_leaf"}
    restored = sample.execute(queries["collect_add"], key).fetchone()
    assert restored["status"] == "in_collection"
    sample.execute(queries["collect_add"], key)
    assert len(sample.execute(queries["Q4"], params).fetchall()) == 3
    sample.execute(queries["collect_remove"], key)
    assert len(sample.execute(queries["Q4"], params).fetchall()) == 2
    assert len(sample.execute(queries["Q4"], {**params, "event_type": "message"}).fetchall()) == 1


def test_q5_keyword_scope_literal_matching_and_zero_matches(sample, queries):
    rows = sample.execute(queries["Q5"], {
        "user_id": "t_alice", "today_start": BASE.replace(hour=0),
        "today_end": BASE.replace(hour=0) + timedelta(days=1),
    }).fetchall()
    by_id = {r["keyword_id"]: r for r in rows}
    assert by_id["t_kw1"]["total_matches"] == by_id["t_kw1"]["today_matches"] == 4
    assert len(by_id["t_kw1"]["latest_matches"]) == 4
    assert by_id["t_kw2"]["total_matches"] == 0
    assert by_id["t_kw2"]["latest_matches"] == []
    assert by_id["t_kw3"]["total_matches"] == 1


def test_q6_daily_dashboard_zero_fill_and_no_double_counting(sample, queries):
    row = sample.execute(queries["Q6"], {
        "broadcaster_id": "t_channel", "start_date": BASE.replace(hour=0),
        "end_date": BASE.replace(hour=0) + timedelta(days=2),
    }).fetchone()
    assert row["total_events"] == 13
    assert row["messages"] == 5 and row["total_subscriptions"] == 1
    assert row["new_follows"] == row["unfollows"] == 1 and row["net_follows"] == 0
    assert row["total_bits"] == 1700
    assert [d["count"] for d in row["event_activity"]] == [13, 0]
    assert row["change_pct"] is None
    assert len(row["follower_changes"]) == 2


def test_q7_timeline_bucket_boundaries_and_empty_buckets(sample, queries):
    rows = sample.execute(queries["Q7"], {
        "stream_id": "t_stream", "bucket_minutes": 5, "as_of": BASE + timedelta(days=2),
    }).fetchall()
    assert len(rows) == 12
    assert [r["message_count"] for r in rows] == [1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
    assert sum(r["reply_count"] for r in rows) == 3
    assert rows[2]["cheer_bits"] == 700 and rows[2]["new_subs"] == 1
    assert rows[2]["is_highlight"] is True
    assert sum(r["cheer_bits"] for r in rows) == 700


def test_q8_tag_aggregation_prevents_event_join_fanout(sample, queries):
    rows = sample.execute(queries["Q8"], {
        "broadcaster_id": "t_channel", "as_of": BASE + timedelta(days=2),
    }).fetchall()
    assert len(rows) == 3
    for row in rows[:2]:
        assert row["stream_count"] == 1 and row["message_count"] == 5
        assert row["total_bits"] == 700 and row["avg_bits"] == 700
        assert row["messages_per_hour"] == 5 and row["reply_rate"] == Decimal("0.6")
        assert row["avg_new_subs"] == 1
    assert rows[-1]["tag_id"] is None and rows[-1]["message_count"] == 0
    assert rows[-1]["reply_rate"] is None


def test_q9_interactor_scoring_excludes_anonymous_and_avoids_fanout(sample, queries):
    rows = sample.execute(queries["Q9"], search_params()).fetchall()
    assert [r["user_id"] for r in rows] == ["t_alice", "t_bob"]
    assert rows[0]["message_count"] == 3 and rows[0]["received_replies"] == 2
    assert rows[0]["total_bits"] == 200 and rows[0]["gifted_subs"] == 4
    assert rows[0]["score"] == 29 and rows[1]["score"] == 4


def test_tag_optimistic_lock_rejects_stale_version(sample, queries):
    old = sample.execute("SELECT updated_at FROM tag WHERE tag_id = 't_tag_a'").fetchone()["updated_at"]
    params = {"tag_id": "t_tag_a", "broadcaster_id": "t_channel", "tag_name": "Renamed",
              "description": "Updated", "expected_updated_at": old}
    changed = sample.execute(queries["tag_update"], params).fetchone()
    assert changed["tag_name"] == "Renamed" and changed["updated_at"] > old
    assert sample.execute(queries["tag_update"], params).fetchone() is None


def test_collection_concurrent_first_insert_is_safe(pg_url, queries):
    user_id = "test_concurrent_collector"
    with psycopg.connect(pg_url, autocommit=True) as setup:
        setup.execute("INSERT INTO users (user_id, login, display_name) VALUES (%s, %s, 'Concurrent')",
                      (user_id, user_id))
        try:
            def collect(_):
                with psycopg.connect(pg_url) as conn:
                    conn.execute(queries["collect_add"], {"user_id": user_id, "event_id": "ev_msg_1"})

            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(collect, range(8)))
            assert setup.execute("SELECT COUNT(*) FROM collects WHERE user_id = %s", (user_id,)).fetchone()[0] == 1
        finally:
            setup.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
