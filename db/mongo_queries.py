"""Q10 & follower sync: reusable MongoDB 7 aggregation pipelines, initialization, and versioned snapshot buckets."""

from datetime import datetime

from pymongo.database import Database
from pymongo.errors import CollectionInvalid


FOLLOWER_BUCKET_SIZE = 5000

INDEXES = {
    "search_logs": [
        ("idx_search_broadcaster_time", [("broadcaster_id", 1), ("searched_at", -1)]),
        ("idx_search_time_keyword", [("searched_at", -1), ("keyword", 1)]),
    ],
    "thread_view_logs": [
        ("idx_thread_broadcaster_time", [("broadcaster_id", 1), ("viewed_at", -1)]),
        ("idx_thread_root_time", [("root_event_id", 1), ("viewed_at", -1)]),
        ("idx_thread_time", [("viewed_at", -1)]),
    ],
    "follower_snapshot_meta": [
        ("idx_follower_meta_sync_date", [("last_sync_date", -1)]),
    ],
    "follower_snapshot_buckets": [
        (
            "uq_follower_bucket_broadcaster_gen_idx",
            [("broadcaster_id", 1), ("gen", 1), ("bucket", 1)],
            {"unique": True},
        ),
    ],
}


def init_mongo(database: Database) -> None:
    """Same idempotent collection/index setup as mongo_init.js."""
    for collection, indexes in INDEXES.items():
        try:
            database.create_collection(collection)
        except CollectionInvalid:
            pass
        for spec in indexes:
            if len(spec) == 2:
                name, keys = spec
                options = {}
            elif len(spec) == 3:
                name, keys, raw_options = spec
                options = (
                    {"unique": raw_options}
                    if isinstance(raw_options, bool)
                    else dict(raw_options)
                )
            else:
                raise ValueError(f"Invalid index specification for {collection}: {spec!r}")
            database[collection].create_index(keys, name=name, **options)


def _match(
    time_field: str, start_date: datetime, end_date: datetime,
    broadcaster_id: str | None, limit: int,
) -> dict:
    if start_date.utcoffset() is None or end_date.utcoffset() is None:
        raise ValueError("Use timezone-aware datetimes")
    if start_date >= end_date:
        raise ValueError("end_date must be later than start_date")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer in 1..100")
    criteria = {time_field: {"$gte": start_date, "$lt": end_date}}
    if broadcaster_id is not None:
        criteria["broadcaster_id"] = broadcaster_id
    return criteria


def trending_searches_pipeline(
    start_date: datetime, end_date: datetime,
    broadcaster_id: str | None = None, limit: int = 10,
) -> list[dict]:
    """Count searches by trimmed, lowercase keyword; omit blank/invalid input."""
    return [
        {"$match": _match("searched_at", start_date, end_date, broadcaster_id, limit)},
        {"$match": {"$expr": {"$eq": [{"$type": "$keyword"}, "string"]}}},
        {"$set": {"normalized_keyword": {"$toLower": {"$trim": {"input": "$keyword"}}}}},
        {"$match": {"normalized_keyword": {"$ne": ""}}},
        {"$group": {
            "_id": "$normalized_keyword",
            "search_count": {"$sum": 1},
            "users": {"$addToSet": {"$ifNull": ["$user_id", None]}},
            "last_searched_at": {"$max": "$searched_at"},
        }},
        {"$project": {
            "_id": 0, "keyword": "$_id", "search_count": 1, "last_searched_at": 1,
            "unique_users": {"$size": {"$setDifference": ["$users", [None]]}},
        }},
        {"$sort": {"search_count": -1, "keyword": 1}},
        {"$limit": limit},
    ]


def hot_threads_pipeline(
    start_date: datetime, end_date: datetime,
    broadcaster_id: str | None = None, limit: int = 10,
) -> list[dict]:
    """Group all focal-node views by channel and canonical conversation root."""
    return [
        {"$match": _match("viewed_at", start_date, end_date, broadcaster_id, limit)},
        {"$match": {
            "$expr": {"$eq": [{"$type": "$root_event_id"}, "string"]},
            "root_event_id": {"$ne": ""},
        }},
        {"$group": {
            "_id": {"root_event_id": "$root_event_id", "broadcaster_id": "$broadcaster_id"},
            "view_count": {"$sum": 1},
            "users": {"$addToSet": {"$ifNull": ["$user_id", None]}},
            "last_viewed_at": {"$max": "$viewed_at"},
        }},
        {"$project": {
            "_id": 0, "root_event_id": "$_id.root_event_id",
            "broadcaster_id": "$_id.broadcaster_id", "view_count": 1, "last_viewed_at": 1,
            "unique_viewers": {"$size": {"$setDifference": ["$users", [None]]}},
        }},
        {"$sort": {"view_count": -1, "broadcaster_id": 1, "root_event_id": 1}},
        {"$limit": limit},
    ]


def trending_searches(
    database: Database, start_date: datetime, end_date: datetime,
    broadcaster_id: str | None = None, limit: int = 10,
) -> list[dict]:
    return list(database.search_logs.aggregate(
        trending_searches_pipeline(start_date, end_date, broadcaster_id, limit)
    ))


def hot_threads(
    database: Database, start_date: datetime, end_date: datetime,
    broadcaster_id: str | None = None, limit: int = 10,
) -> list[dict]:
    return list(database.thread_view_logs.aggregate(
        hot_threads_pipeline(start_date, end_date, broadcaster_id, limit)
    ))


def get_follower_snapshot_meta(database: Database, broadcaster_id: str) -> dict | None:
    """Return follower_snapshot_meta document for broadcaster_id, or None if never synced."""
    return database.follower_snapshot_meta.find_one({"_id": broadcaster_id})


def load_active_follower_snapshot(
    database: Database, broadcaster_id: str,
) -> tuple[dict | None, dict[str, dict]]:
    """Load active generation metadata and merged follower map for broadcaster_id."""
    meta = get_follower_snapshot_meta(database, broadcaster_id)
    if meta is None:
        return None, {}
    followers_map: dict[str, dict] = {}
    cursor = database.follower_snapshot_buckets.find(
        {"broadcaster_id": broadcaster_id, "gen": meta["active_gen"]},
        {"_id": 0, "followers": 1},
    ).sort("bucket", 1)
    for bucket_doc in cursor:
        bucket_followers = bucket_doc.get("followers")
        if isinstance(bucket_followers, dict):
            followers_map.update(bucket_followers)
    return meta, followers_map


def stage_follower_snapshot(
    database: Database,
    broadcaster_id: str,
    next_gen: int,
    followers: dict[str, dict],
    bucket_size: int = FOLLOWER_BUCKET_SIZE,
) -> int:
    """Clean stale buckets >= next_gen and write chunked follower buckets for next_gen."""
    if isinstance(next_gen, bool) or not isinstance(next_gen, int) or next_gen < 1:
        raise ValueError("next_gen must be a positive integer")
    if isinstance(bucket_size, bool) or not isinstance(bucket_size, int) or bucket_size < 1:
        raise ValueError("bucket_size must be a positive integer")
    database.follower_snapshot_buckets.delete_many(
        {"broadcaster_id": broadcaster_id, "gen": {"$gte": next_gen}}
    )
    if not followers:
        return 0
    items = list(followers.items())
    docs = [
        {
            "broadcaster_id": broadcaster_id,
            "gen": next_gen,
            "bucket": idx,
            "followers": dict(items[offset : offset + bucket_size]),
        }
        for idx, offset in enumerate(range(0, len(items), bucket_size))
    ]
    database.follower_snapshot_buckets.insert_many(docs, ordered=True)
    return len(docs)


def commit_follower_snapshot_meta(
    database: Database,
    broadcaster_id: str,
    new_gen: int,
    sync_date: str,
    total_followers: int,
    synced_at: datetime,
) -> None:
    """Atomically swap active_gen in follower_snapshot_meta, then delete older buckets."""
    if isinstance(new_gen, bool) or not isinstance(new_gen, int) or new_gen < 1:
        raise ValueError("new_gen must be a positive integer")
    if isinstance(total_followers, bool) or not isinstance(total_followers, int) or total_followers < 0:
        raise ValueError("total_followers must be a non-negative integer")
    database.follower_snapshot_meta.update_one(
        {"_id": broadcaster_id},
        {
            "$set": {
                "active_gen": new_gen,
                "last_sync_date": sync_date,
                "total_followers": total_followers,
                "updated_at": synced_at,
            }
        },
        upsert=True,
    )
    database.follower_snapshot_buckets.delete_many(
        {"broadcaster_id": broadcaster_id, "gen": {"$ne": new_gen}}
    )

