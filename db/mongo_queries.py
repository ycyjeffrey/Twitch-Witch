"""Q10: reusable MongoDB 7 aggregation pipelines and initialization."""

from datetime import datetime

from pymongo.database import Database
from pymongo.errors import CollectionInvalid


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
}


def init_mongo(database: Database) -> None:
    """Same idempotent collection/index setup as mongo_init.js."""
    for collection, indexes in INDEXES.items():
        try:
            database.create_collection(collection)
        except CollectionInvalid:
            pass
        for name, keys in indexes:
            database[collection].create_index(keys, name=name)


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
