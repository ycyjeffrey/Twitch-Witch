from datetime import timedelta

import pytest

from conftest import BASE
from db.mongo_queries import (
    INDEXES, hot_threads, hot_threads_pipeline, init_mongo,
    trending_searches, trending_searches_pipeline,
)


def test_mongo_init_is_idempotent_and_matches_seeded_indexes(mongo, seeded_mongo):
    init_mongo(mongo)
    assert set(mongo.list_collection_names()) == {
        "search_logs",
        "thread_view_logs",
        "follower_snapshot_meta",
        "follower_snapshot_buckets",
    }
    for name, indexes in INDEXES.items():
        for spec in indexes:
            index_name, keys = spec[0], spec[1]
            assert mongo[name].index_information()[index_name]["key"] == keys
            assert seeded_mongo[name].index_information()[index_name]["key"] == keys


def test_q10_trending_searches_normalizes_counts_scope_and_boundaries(mongo):
    records = [
        (" GG ", "alice", "channel", BASE),
        ("gg", "alice", "channel", BASE + timedelta(minutes=1)),
        ("Gg", "bob", "channel", BASE + timedelta(minutes=2)),
        ("gg", None, "channel", BASE + timedelta(minutes=3)),
        ("PogChamp", "bob", "channel", BASE),
        ("gg", "other", "other_channel", BASE),
        ("GG", "late", "channel", BASE + timedelta(hours=1)),
        ("GG", "early", "channel", BASE - timedelta(seconds=1)),
        (" ", "alice", "channel", BASE),
        (None, "alice", "channel", BASE),
        (["GG"], "alice", "channel", BASE),
    ]
    mongo.search_logs.insert_many([
        {"keyword": word, "user_id": user, "broadcaster_id": channel, "searched_at": when}
        for word, user, channel, when in records
    ])
    results = trending_searches(mongo, BASE, BASE + timedelta(hours=1), "channel")
    assert [(r["keyword"], r["search_count"], r["unique_users"]) for r in results] == [
        ("gg", 4, 2), ("pogchamp", 1, 1),
    ]
    assert trending_searches(mongo, BASE, BASE + timedelta(hours=1))[0]["search_count"] == 5
    assert len(trending_searches(mongo, BASE, BASE + timedelta(hours=1), limit=1)) == 1


def test_q10_hot_threads_groups_focal_nodes_and_ignores_unknown_users(mongo):
    records = [
        ("root", "leaf", "alice", "channel", BASE),
        ("root", "root", "alice", "channel", BASE),
        ("root", "branch", "bob", "channel", BASE),
        ("root", "leaf", None, "channel", BASE),
        ("other_root", "other_root", "bob", "channel", BASE),
        ("root", "root", "alice", "other_channel", BASE),
        ("root", "root", "late", "channel", BASE + timedelta(hours=1)),
        (["root"], "root", "alice", "channel", BASE),
    ]
    mongo.thread_view_logs.insert_many([
        {"root_event_id": root, "focal_event_id": focal, "user_id": user,
         "broadcaster_id": channel, "viewed_at": when}
        for root, focal, user, channel, when in records
    ])
    results = hot_threads(mongo, BASE, BASE + timedelta(hours=1), "channel")
    assert [(r["root_event_id"], r["view_count"], r["unique_viewers"]) for r in results] == [
        ("root", 4, 2), ("other_root", 1, 1),
    ]
    assert len(hot_threads(mongo, BASE, BASE + timedelta(hours=1))) == 3
    assert hot_threads(mongo, BASE + timedelta(days=2), BASE + timedelta(days=3)) == []


@pytest.mark.parametrize("pipeline", [trending_searches_pipeline, hot_threads_pipeline])
@pytest.mark.parametrize("override", [
    {"start_date": BASE.replace(tzinfo=None)}, {"end_date": BASE},
    {"limit": 0}, {"limit": 101}, {"limit": True},
])
def test_q10_invalid_inputs_fail_early(pipeline, override):
    with pytest.raises(ValueError):
        pipeline(**{"start_date": BASE, "end_date": BASE + timedelta(hours=1), **override})
