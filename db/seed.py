"""Repeatable demo data; never truncate or overwrite non-seed records."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import time

import psycopg
from psycopg import sql
from psycopg.rows import tuple_row
from pymongo import MongoClient, ReplaceOne

try:
    from .mongo_queries import init_mongo
except ImportError:
    from mongo_queries import init_mongo


BASE = datetime(2026, 11, 5, 6, tzinfo=timezone.utc)
MAX_POSITIVE_OFFSET = timedelta(days=3, hours=4)
SCALES = {"small": 1_500, "medium": 25_000, "large": 120_000}
BROADCASTERS = ("u_shroud", "u_pokimane", "u_xqc")
VIEWERS = ("u_viewer1", "u_gamer99", "u_chatfan", "u_nightowl", "u_subking")
COLUMNS = {
    "users": ("user_id", "login", "display_name", "broadcaster_type", "is_broadcaster", "created_at", "updated_at"),
    "webhook_message": ("twitch_message_id", "message_type", "subscription_type", "received_at", "payload_hash"),
    "stream": ("stream_id", "broadcaster_id", "title", "game_name", "started_at", "ended_at"),
    "tag": ("tag_id", "broadcaster_id", "tag_name", "description", "created_at", "updated_at"),
    "stream_tag": ("stream_id", "tag_id", "broadcaster_id", "created_at"),
    "event": ("event_id", "broadcaster_id", "user_id", "stream_id", "event_type", "occurred_at", "twitch_message_id"),
    "message_event": ("event_id", "message", "color", "reply_to_event_id", "twitch_chat_message_id"),
    "follow_event": ("event_id", "followed_at"),
    "sub_event": ("event_id", "tier", "is_gift", "cumulative_months", "streak_months", "duration_months"),
    "sub_end_event": ("event_id", "tier", "ended_at"),
    "gifting_sub_event": ("event_id", "tier", "total", "cumulative_total", "is_anonymous"),
    "cheer_event": ("event_id", "bits", "message", "is_anonymous"),
    "collects": ("user_id", "event_id", "collected_at", "updated_at", "status"),
    "tracked_keyword": ("keyword_id", "user_id", "broadcaster_id", "keyword", "status", "created_at"),
    "follower_sync_run": (
        "run_id", "broadcaster_id", "sync_date", "is_baseline", "status",
        "follower_count", "gained_count", "lost_count", "started_at", "completed_at", "error_message",
    ),
    "follower_daily_change": (
        "broadcaster_id", "sync_date", "follower_user_id", "change_type", "followed_at", "detected_at",
    ),
}
SUBSCRIPTIONS = {
    "message": "channel.chat.message", "follow": "channel.follow", "sub": "channel.subscribe",
    "sub_end": "channel.subscription.end", "gifting_sub": "channel.subscription.gift",
    "cheer": "channel.cheer",
}


def insert_rows(conn, table, rows):
    if not rows:
        return
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, COLUMNS[table])),
        sql.SQL(", ").join(sql.Placeholder() for _ in COLUMNS[table]),
    )
    with conn.cursor() as cur:
        cur.executemany(statement, rows)


def copy_rows(conn, table, rows):
    if not rows:
        return
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, COLUMNS[table])),
    )
    with conn.cursor().copy(statement) as writer:
        for row in rows:
            writer.write_row(row)


def append_event(data, event_id, broadcaster, actor, stream_id, kind, occurred_at, detail):
    notification = f"wh_{event_id}"
    data["webhook_message"].append(
        (notification, "notification", SUBSCRIPTIONS[kind], occurred_at, None)
    )
    data["event"].append((event_id, broadcaster, actor, stream_id, kind, occurred_at, notification))
    data[f"{kind}_event"].append(
        (event_id, *detail, f"chat_{event_id}") if kind == "message" else (event_id, *detail)
    )


def parse_base_date(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid --base-date {value!r}; expected YYYY-MM-DD"
        ) from exc
    return parsed.replace(hour=6, tzinfo=timezone.utc)


def anchor_data(base_time=BASE):
    data = defaultdict(list)
    for user_id in (*BROADCASTERS, *VIEWERS):
        login = user_id.removeprefix("u_")
        broadcaster = user_id in BROADCASTERS
        data["users"].append((user_id, login, login.capitalize(), "partner" if broadcaster else "",
                              broadcaster, base_time, base_time))
    for i, broadcaster in enumerate(("u_shroud", "u_shroud", "u_pokimane", "u_xqc")):
        start = base_time + timedelta(days=i)
        data["stream"].append((f"st_{101 + i}", broadcaster,
                               ("Ranked clutch night", "Community games", "Cozy community chat", "Variety marathon")[i],
                               ("VALORANT", "Counter-Strike 2", "Just Chatting", "Minecraft")[i],
                               start, start + timedelta(hours=4)))
    for i, (broadcaster, name) in enumerate((
        ("u_shroud", "Ranked"), ("u_shroud", "Collab"),
        ("u_pokimane", "Community"), ("u_xqc", "Variety"),
    ), 1):
        data["tag"].append((f"tag_{i}", broadcaster, name, f"Demo {name}", base_time, base_time))
        data["stream_tag"].append(({"u_shroud": "st_101", "u_pokimane": "st_103", "u_xqc": "st_104"}[broadcaster],
                                   f"tag_{i}", broadcaster, base_time))
    messages = (
        ("u_viewer1", "GG! Did you see that clutch?"),
        ("u_gamer99", "PogChamp, that clutch was amazing!"),
        ("u_chatfan", "GG everyone! The replay is incredible."),
        ("u_nightowl", "What a play! Let's watch it again."),
    )
    for i, (actor, message) in enumerate(messages, 1):
        append_event(data, f"ev_msg_{i}", "u_shroud", actor, "st_101", "message",
                     base_time + timedelta(minutes=30 + i),
                     (message, "#A970FF", f"ev_msg_{i-1}" if i > 1 else None))
    append_event(data, "ev_msg_5", "u_shroud", "u_nightowl", "st_101", "message",
                 base_time + timedelta(minutes=35), ("Can we watch that replay?", "#00FF7F", "ev_msg_1"))
    append_event(data, "ev_msg_poki", "u_pokimane", "u_chatfan", "st_103", "message",
                 base_time + timedelta(days=2, minutes=30), ("PogChamp community hype!", "#00FF7F", None))
    examples = [
        ("ev_follow_1", "follow", "u_viewer1", (base_time + timedelta(minutes=10),)),
        ("ev_sub_1", "sub", "u_subking", ("1000", False, 6, 3, 1)),
        ("ev_sub_end_1", "sub_end", "u_nightowl", ("1000", base_time + timedelta(minutes=50))),
        ("ev_gift_1", "gifting_sub", "u_subking", ("1000", 5, 50, False)),
        ("ev_gift_anon", "gifting_sub", None, ("2000", 3, None, True)),
        ("ev_cheer_1", "cheer", "u_gamer99", (100, "PogChamp clutch!", False)),
        ("ev_cheer_anon", "cheer", None, (500, "Anonymous hype!", True)),
    ]
    for i, (event_id, kind, actor, detail) in enumerate(examples):
        occurred_at = detail[-1] if kind in ("follow", "sub_end") else base_time + timedelta(minutes=40 + i)
        append_event(data, event_id, "u_shroud", actor, "st_101", kind, occurred_at, detail)
    for event_id, status in (
        ("ev_msg_1", "in_collection"), ("ev_msg_3", "in_collection"),
        ("ev_cheer_1", "in_collection"), ("ev_msg_2", "removed"),
    ):
        data["collects"].append(("u_viewer1", event_id, base_time + timedelta(hours=5), base_time + timedelta(hours=5), status))
    data["collects"].append(("u_gamer99", "ev_msg_4", base_time, base_time, "in_collection"))
    for i, (keyword, broadcaster, status) in enumerate((
        ("GG", None, "active"), ("clutch", "u_shroud", "active"),
        ("PogChamp", "u_pokimane", "active"), ("hype", None, "paused"),
    ), 1):
        data["tracked_keyword"].append((f"kw_{i}", "u_viewer1", broadcaster, keyword, status, base_time))
    day_minus_2 = (base_time - timedelta(days=2)).date()
    day_minus_1 = (base_time - timedelta(days=1)).date()
    day_0 = base_time.date()
    sync_runs = (
        ("fsr_shroud_0", "u_shroud", day_minus_2, True, "completed", 4, 0, 0,
         base_time - timedelta(days=2), base_time - timedelta(days=2) + timedelta(seconds=12), None),
        ("fsr_shroud_1", "u_shroud", day_minus_1, False, "completed", 5, 2, 1,
         base_time - timedelta(days=1), base_time - timedelta(days=1) + timedelta(seconds=15), None),
        ("fsr_shroud_2", "u_shroud", day_0, False, "completed", 5, 1, 1,
         base_time, base_time + timedelta(seconds=14), None),
        ("fsr_poki_0", "u_pokimane", day_minus_1, True, "completed", 3, 0, 0,
         base_time - timedelta(days=1, minutes=5), base_time - timedelta(days=1, minutes=4), None),
        ("fsr_poki_1", "u_pokimane", day_0, False, "completed", 3, 1, 1,
         base_time + timedelta(minutes=5), base_time + timedelta(minutes=5, seconds=10), None),
        ("fsr_xqc_0", "u_xqc", day_minus_1, True, "completed", 3, 0, 0,
         base_time - timedelta(days=1, minutes=10), base_time - timedelta(days=1, minutes=9), None),
        ("fsr_xqc_1", "u_xqc", day_0, False, "completed", 4, 2, 1,
         base_time + timedelta(minutes=10), base_time + timedelta(minutes=10, seconds=11), None),
    )
    data["follower_sync_run"].extend(sync_runs)
    daily_changes = (
        ("u_shroud", day_minus_1, "u_viewer1", "followed", base_time - timedelta(days=1, hours=2), base_time - timedelta(days=1)),
        ("u_shroud", day_minus_1, "u_gamer99", "followed", base_time - timedelta(days=1, hours=1), base_time - timedelta(days=1)),
        ("u_shroud", day_minus_1, "u_nightowl", "unfollowed", base_time - timedelta(days=10), base_time - timedelta(days=1)),
        ("u_shroud", day_0, "u_subking", "followed", base_time - timedelta(hours=3), base_time),
        ("u_shroud", day_0, "u_chatfan", "unfollowed", base_time - timedelta(days=5), base_time),
        ("u_pokimane", day_0, "u_viewer1", "followed", base_time - timedelta(hours=4), base_time + timedelta(minutes=5)),
        ("u_pokimane", day_0, "u_gamer99", "unfollowed", base_time - timedelta(days=8), base_time + timedelta(minutes=5)),
        ("u_xqc", day_0, "u_chatfan", "followed", base_time - timedelta(hours=2), base_time + timedelta(minutes=10)),
        ("u_xqc", day_0, "u_nightowl", "followed", base_time - timedelta(hours=1), base_time + timedelta(minutes=10)),
        ("u_xqc", day_0, "u_subking", "unfollowed", base_time - timedelta(days=12), base_time + timedelta(minutes=10)),
    )
    data["follower_daily_change"].extend(daily_changes)
    return data


def synthetic_dimensions(base_time=BASE):
    data = defaultdict(list)
    for i in range(120):
        data["users"].append((f"u_synth_{i:03d}", f"synthetic_{i:03d}", f"Viewer {i:03d}",
                              "", False, base_time, base_time))
    for channel, broadcaster in enumerate(BROADCASTERS):
        for day in range(30):
            start = base_time - timedelta(days=day + 1)
            stream_id = f"syn_st_{channel}_{day:02d}"
            data["stream"].append((stream_id, broadcaster, f"Synthetic session {day + 1}",
                                   ("VALORANT", "Just Chatting", "Minecraft")[channel],
                                   start, start + timedelta(hours=4)))
            tag_id = ("tag_1", "tag_3", "tag_4")[channel]
            data["stream_tag"].append((stream_id, tag_id, broadcaster, base_time))
    return data


def synthetic_events(count, base_time=BASE):
    rng = random.Random(20261105)
    parents = {}
    kinds = ["message"] * 14 + ["follow", "sub", "sub_end", "gifting_sub", "cheer"]
    for i in range(count):
        data = defaultdict(list)
        channel = rng.randrange(3)
        broadcaster = BROADCASTERS[channel]
        day = rng.randrange(30)
        kind = rng.choice(kinds)
        occurred_at = base_time - timedelta(days=day + 1) + timedelta(seconds=rng.randrange(14_400))
        event_id = f"syn_ev_{i:06d}"
        anonymous = kind in ("cheer", "gifting_sub") and i % 7 == 0
        actor = None if anonymous else f"u_synth_{rng.randrange(120):03d}"
        if kind == "message":
            word = rng.choice(("GG", "PogChamp", "clutch", "hype", "amazing", "hello", "replay"))
            detail = (f"{word}! Synthetic chat message {i}", "#9146FF",
                      parents.get(channel) if i % 5 == 0 else None)
            parents[channel] = event_id
        elif kind == "follow":
            detail = (occurred_at,)
        elif kind == "sub":
            detail = (rng.choice(("1000", "2000", "3000")), i % 4 == 0, 1 + i % 24, i % 12, 1)
        elif kind == "sub_end":
            detail = ("1000", occurred_at)
        elif kind == "gifting_sub":
            total = 1 + i % 10
            detail = ("1000", total, None if anonymous else total + i % 100, anonymous)
        else:
            detail = (100 * (1 + i % 10), f"GG cheer {i}", anonymous)
        append_event(data, event_id, broadcaster, actor, f"syn_st_{channel}_{day:02d}",
                     kind, occurred_at, detail)
        yield data


def seed_postgres(conn, scale, base_time=BASE):
    anchors = anchor_data(base_time)
    with conn.transaction():
        for table in COLUMNS:
            insert_rows(conn, table, anchors[table])
        dimensions = synthetic_dimensions(base_time)
        for table in ("users", "stream", "stream_tag"):
            insert_rows(conn, table, dimensions[table])
    batch = defaultdict(list)
    for data in synthetic_events(SCALES[scale] - len(anchors["event"]), base_time):
        for table, rows in data.items():
            batch[table].extend(rows)
        if len(batch["event"]) >= 5_000:
            insert_batch(conn, batch)
            batch = defaultdict(list)
    if batch:
        insert_batch(conn, batch)


def insert_batch(conn, batch):
    with conn.transaction():
        event_ids = [row[0] for row in batch["event"]]
        with conn.cursor(row_factory=tuple_row) as cur:
            existing = {row[0] for row in cur.execute(
                "SELECT event_id FROM event WHERE event_id = ANY(%s)", (event_ids,)
            )}
        existing_notifications = {f"wh_{event_id}" for event_id in existing}
        for table in COLUMNS:
            rows = batch.get(table, ())
            skip = existing_notifications if table == "webhook_message" else existing
            copy_rows(conn, table, [row for row in rows if row[0] not in skip])


def seed_mongo(database, scale, base_time=BASE):
    init_mongo(database)
    searches, views = [], []
    for i in range(SCALES[scale] // 10):
        channel = i % 3
        searches.append(ReplaceOne({"_id": f"seed_search_{i:06d}"}, {
            "_id": f"seed_search_{i:06d}", "user_id": VIEWERS[i % len(VIEWERS)],
            "viewer_user_id": VIEWERS[i % len(VIEWERS)],
            "broadcaster_id": BROADCASTERS[channel] if i % 5 else None,
            "keyword": ("GG", " gg ", "PogChamp", "clutch", "hype")[i % 5],
            "keyword_norm": ("GG", " gg ", "PogChamp", "clutch", "hype")[i % 5].strip().casefold(),
            "result_broadcaster_ids": [BROADCASTERS[channel]],
            "searched_at": base_time + timedelta(days=channel, minutes=i % 240),
            "result_count": 1 + i % 40,
        }, upsert=True))
    for i in range(SCALES[scale] // 20):
        poki = i % 4 == 0
        views.append(ReplaceOne({"_id": f"seed_thread_{i:06d}"}, {
            "_id": f"seed_thread_{i:06d}", "user_id": VIEWERS[i % len(VIEWERS)],
            "viewer_user_id": VIEWERS[i % len(VIEWERS)],
            "broadcaster_id": "u_pokimane" if poki else "u_shroud",
            "root_event_id": "ev_msg_poki" if poki else "ev_msg_1",
            "focal_event_id": "ev_msg_poki" if poki else f"ev_msg_{1 + i % 4}",
            "viewed_at": base_time + timedelta(days=int(poki), minutes=i % 240),
        }, upsert=True))
    for collection, operations in (("search_logs", searches), ("thread_view_logs", views)):
        for offset in range(0, len(operations), 5_000):
            database[collection].bulk_write(operations[offset:offset + 5_000], ordered=False)


def main(argv=None):
    import os
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-url",
        default=os.getenv("DATABASE_URL", "postgresql://twitch:twitch_pw@localhost:5433/twitch_witch"),
        help="PostgreSQL connection URI",
    )
    parser.add_argument(
        "--mongo-url",
        default=os.getenv("MONGO_URL", "mongodb://localhost:27017"),
        help="MongoDB connection URI",
    )
    parser.add_argument("--mongo-db", default=os.getenv("MONGO_DB", "twitch_witch"))
    parser.add_argument("--scale", choices=SCALES, default="small")
    parser.add_argument("--init-schema", action="store_true", help="Apply schema.sql to an EMPTY database")
    parser.add_argument("--apply-indexes", action="store_true")
    base_group = parser.add_mutually_exclusive_group()
    base_group.add_argument(
        "--base-now",
        action="store_true",
        help="Anchor timestamps to current UTC time minus 3d4h so all seeded records fall <= now()",
    )
    base_group.add_argument(
        "--base-date",
        type=parse_base_date,
        metavar="YYYY-MM-DD",
        help="Anchor base_time to a specific UTC date at 06:00:00Z",
    )
    args = parser.parse_args(argv)
    if args.base_now:
        base_time = (
            datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            - MAX_POSITIVE_OFFSET
        )
    elif args.base_date is not None:
        base_time = args.base_date
    else:
        base_time = BASE
    started = time.monotonic()
    directory = Path(__file__).resolve().parent
    with MongoClient(args.mongo_url, serverSelectionTimeoutMS=10_000) as client:
        client.admin.command("ping")
        with psycopg.connect(args.pg_url, autocommit=True) as conn:
            if args.init_schema:
                with conn.transaction():
                    conn.execute((directory / "schema.sql").read_text(encoding="utf-8"))
            seed_postgres(conn, args.scale, base_time=base_time)
            if args.apply_indexes:
                with conn.transaction():
                    conn.execute((directory / "indexes.sql").read_text(encoding="utf-8"))
            conn.execute("ANALYZE")
            total = conn.execute("SELECT COUNT(*) FROM event").fetchone()[0]
        seed_mongo(client[args.mongo_db], args.scale, base_time=base_time)
    print(f"Seeded {args.scale} (base={base_time.isoformat()}): {total:,} PostgreSQL events; MongoDB logs ready "
          f"({time.monotonic() - started:.1f}s).")


if __name__ == "__main__":
    main()
