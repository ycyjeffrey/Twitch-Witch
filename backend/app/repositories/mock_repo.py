"""Thread-safe in-memory adapter with realistic, resettable demonstration data."""

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from functools import wraps
from threading import RLock
from typing import Any
from uuid import uuid4

from .base import RepositoryError
from .follow_duration import follow_days

UTC = timezone.utc


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def instant(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


TIER_LABELS = {"1000": "Tier 1", "2000": "Tier 2", "3000": "Tier 3"}


def tier_label(code: str | None) -> str | None:
    return TIER_LABELS.get(code) if code is not None else None


def format_sub_summary(tier: str | None) -> str:
    label = tier_label(tier)
    return f"Subscribed at {label}" if label else (f"Subscribed at Tier {tier}" if tier else "Subscribed at Unknown tier")


def format_sub_end_summary(tier: str | None) -> str:
    label = tier_label(tier)
    return f"Subscription ended ({label})" if label else "Subscription ended"


def format_gift_summary(total: int | None, tier: str | None) -> str:
    label = tier_label(tier)
    noun = "subscription" if total == 1 else "subscriptions"
    return f"Gifted {total} {label} {noun}" if label else f"Gifted {total} {noun}"


def locked(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return deepcopy(method(self, *args, **kwargs))
    return wrapped


class MockRepository:
    def __init__(self) -> None:
        self._lock = RLock()
        self.reset()

    @locked
    def reset(self) -> None:
        now = utcnow().replace(microsecond=0)
        self._users = {}
        for user_id, login, name, broadcaster in [
            ("u_shroud", "shroud", "Shroud", True),
            ("u_pokimane", "pokimane", "Pokimane", True),
            ("u_xqc", "xqc", "xQc", True),
            ("u_viewer1", "viewer1", "ViewerOne", False),
            ("u_gamer99", "gamer99", "Gamer99", False),
            ("u_chatfan", "chatfan", "ChatFan", False),
            ("u_nightowl", "nightowl", "NightOwl", False),
            ("u_subking", "subking", "SubKing", False),
        ]:
            self._users[user_id] = {
                "user_id": user_id, "user_login": login, "user_name": name,
                "profile_image_url": None,
                "is_broadcaster": broadcaster, "collection_status": "active",
            }
        self._streams = {}
        for stream_id, broadcaster, title, category, start, end in [
            ("st_101", "u_shroud", "Ranked grind — road to Radiant", "VALORANT", now - timedelta(hours=3), None),
            ("st_102", "u_shroud", "Community Counter-Strike night", "Counter-Strike 2", now - timedelta(days=1, hours=4), now - timedelta(days=1)),
            ("st_103", "u_pokimane", "Cozy games and catching up", "Just Chatting", now - timedelta(hours=2), None),
        ]:
            self._streams[stream_id] = {
                "stream_id": stream_id, "broadcaster_id": broadcaster,
                "broadcaster_name": self._users[broadcaster]["user_name"],
                "title": title, "stream_category": category,
                "started_at": iso(start), "ended_at": iso(end) if end else None,
                "vod_status": "available" if end else "live",
            }
        self._tags = {}
        for tag_id, broadcaster, name, description in [
            ("tag_1", "u_shroud", "競技", "高強度積分對戰"),
            ("tag_2", "u_shroud", "社群", "與觀眾一起玩"),
            ("tag_3", "u_pokimane", "聊天", "輕鬆聊天與互動"),
            ("tag_4", "u_xqc", "綜藝", "遊戲與綜藝精華"),
        ]:
            self._tags[tag_id] = {
                "tag_id": tag_id, "broadcaster_id": broadcaster,
                "tag_name": name, "description": description, "updated_at": iso(now - timedelta(days=2)),
            }
        self._stream_tags = {"st_101": {"tag_1"}, "st_102": {"tag_1", "tag_2"}, "st_103": {"tag_3"}}
        self._events: dict[str, dict[str, Any]] = {}
        for number, user, broadcaster, text, parent, stream in [
            (1, "u_shroud", "u_shroud", "GG! Did you see that clutch play?", None, "st_101"),
            (2, "u_viewer1", "u_shroud", "That aim was unreal, GG!", "ev_msg_1", "st_101"),
            (3, "u_gamer99", "u_shroud", "The crosshair placement made that clutch possible", "ev_msg_2", "st_101"),
            (4, "u_chatfan", "u_shroud", "GG squad, clipping this for later!", "ev_msg_3", "st_101"),
            (5, "u_nightowl", "u_shroud", "Can we watch that replay?", "ev_msg_1", "st_101"),
            (6, "u_subking", "u_shroud", "Good morning everyone!", None, "st_101"),
            (7, "u_viewer1", "u_pokimane", "GG Poki, cozy stream as always", None, "st_103"),
            (8, "u_gamer99", "u_xqc", "PogChamp, what a speedrun!", None, None),
            (9, "u_viewer1", "u_shroud", "GG, thanks for the community games", None, "st_102"),
        ]:
            occurred = now - timedelta(minutes=45 - number)
            if stream == "st_102":
                occurred = now - timedelta(days=1, hours=1)
            event = self._new_event(f"ev_msg_{number}", "message", user, broadcaster, text, occurred, stream)
            event.update(
                message_id=f"msg_{number}", message=text, reply_to_event_id=parent,
                color="#A970FF" if number % 2 else "#00B5AD",
            )
        for event_id, kind, user, broadcaster, age, details in [
            ("ev_follow_1", "follow", "u_viewer1", "u_shroud", timedelta(days=6), {}),
            ("ev_follow_2", "follow", "u_gamer99", "u_shroud", timedelta(minutes=30), {}),
            ("ev_follow_3", "follow", "u_chatfan", "u_pokimane", timedelta(minutes=25), {}),
            ("ev_sub_1", "sub", "u_viewer1", "u_shroud", timedelta(days=2), {"tier": "1000"}),
            ("ev_sub_2", "sub", "u_subking", "u_shroud", timedelta(minutes=20), {"tier": "3000"}),
            ("ev_sub_end_1", "sub_end", "u_nightowl", "u_shroud", timedelta(days=1), {"tier": "1000"}),
            ("ev_gift_1", "gifting_sub", "u_subking", "u_shroud", timedelta(minutes=15), {"tier": "1000", "gift_total": 5}),
            ("ev_gift_2", "gifting_sub", None, "u_pokimane", timedelta(minutes=12), {"tier": "1000", "gift_total": 3}),
            ("ev_cheer_1", "cheer", "u_viewer1", "u_shroud", timedelta(minutes=10), {"bits": 500}),
            ("ev_cheer_2", "cheer", None, "u_shroud", timedelta(minutes=8), {"bits": 100}),
            ("ev_cheer_3", "cheer", "u_gamer99", "u_xqc", timedelta(minutes=5), {"bits": 250}),
            ("ev_follow_old", "follow", "u_subking", "u_shroud", timedelta(days=10), {}),
        ]:
            occurred = now - age
            stream = self._stream_at(broadcaster, occurred)
            summary = {
                "follow": "Started following the channel",
                "sub": format_sub_summary(details.get("tier")),
                "sub_end": format_sub_end_summary(details.get("tier")),
                "gifting_sub": format_gift_summary(details.get("gift_total"), details.get("tier")),
                "cheer": f"Cheered {details.get('bits')} Bits: Amazing play!",
            }[kind]
            event = self._new_event(event_id, kind, user, broadcaster, summary, occurred, stream)
            event.update(details)
        self.follower_daily_changes: list[dict[str, Any]] = [
            {
                "broadcaster_id": "u_shroud",
                "sync_date": (now - timedelta(days=6)).date().isoformat(),
                "follower_user_id": "u_viewer1",
                "change_type": "followed",
                "followed_at": iso(now - timedelta(days=6)),
                "detected_at": iso(now - timedelta(days=6)),
            },
            {
                "broadcaster_id": "u_shroud",
                "sync_date": now.date().isoformat(),
                "follower_user_id": "u_gamer99",
                "change_type": "followed",
                "followed_at": iso(now - timedelta(minutes=30)),
                "detected_at": iso(now - timedelta(minutes=30)),
            },
            {
                "broadcaster_id": "u_shroud",
                "sync_date": (now - timedelta(days=1)).date().isoformat(),
                "follower_user_id": "u_nightowl",
                "change_type": "unfollowed",
                "followed_at": None,
                "detected_at": iso(now - timedelta(days=1)),
            },
            {
                "broadcaster_id": "u_pokimane",
                "sync_date": now.date().isoformat(),
                "follower_user_id": "u_chatfan",
                "change_type": "followed",
                "followed_at": iso(now - timedelta(minutes=25)),
                "detected_at": iso(now - timedelta(minutes=25)),
            },
            {
                "broadcaster_id": "u_shroud",
                "sync_date": (now - timedelta(days=10)).date().isoformat(),
                "follower_user_id": "u_subking",
                "change_type": "followed",
                "followed_at": iso(now - timedelta(days=10)),
                "detected_at": iso(now - timedelta(days=10)),
            },
        ]
        self._collections = {
            ("u_viewer1", "ev_msg_1"): {"user_id": "u_viewer1", "event_id": "ev_msg_1", "status": "in_collection", "collected_at": iso(now - timedelta(minutes=7))},
            ("u_viewer1", "ev_cheer_1"): {"user_id": "u_viewer1", "event_id": "ev_cheer_1", "status": "in_collection", "collected_at": iso(now - timedelta(minutes=6))},
            ("u_viewer1", "ev_msg_7"): {"user_id": "u_viewer1", "event_id": "ev_msg_7", "status": "removed", "collected_at": iso(now - timedelta(minutes=5))},
        }
        self._keywords = {
            "kw_1": {"keyword_id": "kw_1", "user_id": "u_viewer1", "keyword": "GG", "broadcaster_id": "u_shroud", "status": "active", "created_at": iso(now)},
            "kw_2": {"keyword_id": "kw_2", "user_id": "u_viewer1", "keyword": "clutch", "broadcaster_id": None, "status": "active", "created_at": iso(now)},
            "kw_3": {"keyword_id": "kw_3", "user_id": "u_gamer99", "keyword": "PogChamp", "broadcaster_id": "u_xqc", "status": "paused", "created_at": iso(now)},
        }
        self._search_logs: list[dict[str, Any]] = []
        self._thread_view_logs: list[dict[str, Any]] = []
        self._broadcaster_tokens: dict[str, dict[str, Any]] = {}
        self._notifications: dict[str, dict[str, str | None]] = {}

    def _require_user(self, user_id: str, broadcaster: bool = False) -> dict[str, Any]:
        user = self._users.get(user_id) if isinstance(user_id, str) else None
        if not user or (broadcaster and not user["is_broadcaster"]):
            raise RepositoryError(404, "Broadcaster not found" if broadcaster else "User not found")
        return user

    def _require_event(self, event_id: str, message: bool = False) -> dict[str, Any]:
        event = self._events.get(str(event_id))
        if not event or (message and event["event_type"] != "message"):
            raise RepositoryError(404, "Message not found" if message else "Event not found")
        return event

    def _require_stream(self, stream_id: str) -> dict[str, Any]:
        stream = self._streams.get(str(stream_id))
        if not stream:
            raise RepositoryError(404, "Stream not found")
        return stream

    def _require_tag(self, tag_id: str) -> dict[str, Any]:
        tag = self._tags.get(str(tag_id))
        if not tag:
            raise RepositoryError(404, "Tag not found")
        return tag

    def _new_event(self, event_id, kind, user_id, broadcaster_id, summary, occurred, stream_id=None):
        event = {
            "event_id": event_id, "event_type": kind, "user_id": user_id,
            "user_name": self._users[user_id]["user_name"] if user_id else "Anonymous",
            "broadcaster_id": broadcaster_id, "broadcaster_name": self._users[broadcaster_id]["user_name"],
            "summary": summary, "occurred_at": iso(occurred), "is_anonymous": user_id is None,
            "bits": None, "tier": None, "gift_total": None, "stream_id": stream_id,
            "event_source": "eventsub",
        }
        self._events[event_id] = event
        return event

    def _stream_at(self, broadcaster_id: str, occurred: datetime) -> str | None:
        for stream in self._streams.values():
            if stream["broadcaster_id"] == broadcaster_id and instant(stream["started_at"]) <= occurred:
                if stream["ended_at"] is None or occurred <= instant(stream["ended_at"]):
                    return stream["stream_id"]
        return None

    def _is_collected(self, user_id: str | None, event_id: str) -> bool:
        return self._collections.get((user_id, event_id), {}).get("status") == "in_collection"

    def _has_thread(self, event: dict) -> bool:
        return event["event_type"] == "message" and (
            event.get("reply_to_event_id") is not None
            or any(other.get("reply_to_event_id") == event["event_id"] for other in self._events.values())
        )

    def _present(self, event: dict, viewer: str | None = None) -> dict:
        return {**event, "has_thread": self._has_thread(event), "is_collected": self._is_collected(viewer, event["event_id"])}

    def _validate_scope(self, broadcaster_id=None, viewer_user_id=None, chatter_id=None):
        if broadcaster_id:
            self._require_user(broadcaster_id, broadcaster=True)
        for user_id in (viewer_user_id, chatter_id):
            if user_id:
                self._require_user(user_id)

    @staticmethod
    def _bounds(start_date=None, end_date=None):
        def boundary(value, end=False):
            if value is None:
                return None
            if isinstance(value, datetime):
                return instant(value)
            return datetime.combine(value, time.max if end else time.min, tzinfo=UTC)
        start, end = boundary(start_date), boundary(end_date, True)
        if start and end and start > end:
            raise RepositoryError(422, "start_date must not be after end_date")
        return start, end

    def _filtered(self, broadcaster_id=None, start_date=None, end_date=None):
        start, end = self._bounds(start_date, end_date)
        return [
            event for event in self._events.values()
            if (not broadcaster_id or event["broadcaster_id"] == broadcaster_id)
            and (not start or instant(event["occurred_at"]) >= start)
            and (not end or instant(event["occurred_at"]) <= end)
        ]

    @staticmethod
    def _newest(items):
        return sorted(items, key=lambda event: (instant(event["occurred_at"]), event["event_id"]), reverse=True)

    @locked
    def users(self):
        return {"users": [{"profile_image_url": None, **user} for user in self._users.values()]}

    @locked
    def search_users(self, query: str, scope: str = "broadcaster", broadcaster_id: str | None = None, limit: int = 8):
        term = query.strip().lower()
        if not term:
            return {"users": []}

        if scope == "broadcaster":
            candidates = [u for u in self._users.values() if u["is_broadcaster"]]
        elif scope == "chatter":
            actor_ids = {
                event["user_id"] for event in self._events.values()
                if event["event_type"] == "message"
                and event["user_id"] is not None
                and (not broadcaster_id or event["broadcaster_id"] == broadcaster_id)
            }
            candidates = [self._users[uid] for uid in actor_ids if uid in self._users]
        elif scope == "initiator":
            self._require_user(broadcaster_id, broadcaster=True)
            actor_ids = {
                event["user_id"] for event in self._events.values()
                if event["broadcaster_id"] == broadcaster_id
                and event["event_type"] != "message"
                and event["user_id"] is not None
            }
            candidates = [self._users[uid] for uid in actor_ids if uid in self._users]
        else:
            candidates = []

        matched = [
            {"profile_image_url": None, **u}
            for u in candidates
            if term in u["user_login"].lower() or term in u["user_name"].lower()
        ]
        matched.sort(
            key=lambda u: (
                0 if u["user_login"].lower() == term or u["user_name"].lower() == term else 1,
                0 if u["user_login"].lower().startswith(term) or u["user_name"].lower().startswith(term) else 1,
                u["user_name"].lower(),
                u["user_id"],
            )
        )
        return {"users": matched[:limit]}

    @locked
    def event_initiators(self, broadcaster_id: str):
        self._require_user(broadcaster_id, broadcaster=True)
        actor_ids = {
            event["user_id"] for event in self._events.values()
            if event["broadcaster_id"] == broadcaster_id
            and event["event_type"] != "message"
            and event["user_id"] is not None
        }
        return {
            "users": [
                {"profile_image_url": None, **self._users[user_id]}
                for user_id in sorted(actor_ids)
            ]
        }

    @locked
    def get_user(self, user_id: str):
        user = self._users.get(user_id)
        return {"profile_image_url": None, **user} if user else None

    @locked
    def upsert_twitch_user(
        self,
        user_id: str,
        login: str,
        display_name: str,
        profile_image_url: str | None = None,
        broadcaster_type: str = "",
        is_broadcaster: bool | None = None,
    ):
        existing = self._users.get(user_id)
        if is_broadcaster is None:
            resolved_broadcaster = bool(existing["is_broadcaster"]) if existing else False
        else:
            resolved_broadcaster = bool(is_broadcaster)
        user = {
            "user_id": user_id,
            "user_login": login,
            "user_name": display_name,
            "profile_image_url": profile_image_url,
            "is_broadcaster": resolved_broadcaster,
            "collection_status": "active",
        }
        self._users[user_id] = user
        return dict(user)

    @locked
    def set_broadcaster_status(self, user_id: str, is_broadcaster: bool):
        existing = self._users.get(user_id)
        if not existing:
            raise RepositoryError(404, "User not found")
        existing["is_broadcaster"] = bool(is_broadcaster)
        return {"profile_image_url": None, **existing}

    @locked
    def upsert_broadcaster_token(
        self,
        broadcaster_id: str,
        access_token_enc: str,
        refresh_token_enc: str,
        granted_scopes: list[str],
        expires_at,
        status: str = "active",
    ):
        self._require_user(broadcaster_id)
        now = utcnow()
        existing = self._broadcaster_tokens.get(broadcaster_id)
        record = {
            "broadcaster_id": broadcaster_id,
            "access_token_enc": access_token_enc,
            "refresh_token_enc": refresh_token_enc,
            "granted_scopes": list(granted_scopes),
            "expires_at": expires_at,
            "status": status,
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        self._broadcaster_tokens[broadcaster_id] = record
        return dict(record)

    @locked
    def get_broadcaster_token(self, broadcaster_id: str):
        record = self._broadcaster_tokens.get(broadcaster_id)
        return dict(record) if record else None

    @locked
    def delete_broadcaster_token(self, broadcaster_id: str) -> bool:
        return self._broadcaster_tokens.pop(broadcaster_id, None) is not None

    @locked
    def mark_broadcaster_token_status(
        self, broadcaster_id: str, status: str, expected_refresh_token_enc: str | None = None
    ):
        record = self._broadcaster_tokens.get(broadcaster_id)
        if not record:
            return None
        if expected_refresh_token_enc is not None and record["refresh_token_enc"] != expected_refresh_token_enc:
            return None
        record["status"] = status
        record["updated_at"] = utcnow()
        return dict(record)

    @locked
    def admin_broadcasters(self):
        event_counts = Counter()
        message_counts = Counter()
        last_event: dict[str, datetime] = {}
        for event in self._events.values():
            bc = event["broadcaster_id"]
            if event["event_type"] == "message":
                message_counts[bc] += 1
            else:
                event_counts[bc] += 1
            ts = instant(event["occurred_at"])
            if bc not in last_event or ts > last_event[bc]:
                last_event[bc] = ts

        stream_counts = Counter(stream["broadcaster_id"] for stream in self._streams.values())
        rows = []
        for user in self._users.values():
            if not user.get("is_broadcaster"):
                continue
            uid = user["user_id"]
            tok = self._broadcaster_tokens.get(uid)
            rows.append({
                "user_id": uid,
                "user_login": user["user_login"],
                "user_name": user["user_name"],
                "profile_image_url": user.get("profile_image_url"),
                "token_status": tok["status"] if tok else "missing",
                "token_expires_at": tok["expires_at"] if tok else None,
                "granted_scopes": list(tok["granted_scopes"]) if tok else [],
                "total_events": event_counts[uid],
                "total_messages": message_counts[uid],
                "total_streams": stream_counts[uid],
                "last_event_at": last_event.get(uid),
            })
        rows.sort(
            key=lambda r: (
                0 if r["last_event_at"] is not None else 1,
                -(r["last_event_at"].timestamp()) if r["last_event_at"] is not None else 0.0,
                r["user_name"].lower(),
                r["user_id"],
            )
        )
        return rows

    @locked
    def messages(self, keyword=None, broadcaster_id=None, chatter_id=None, start_date=None,
                 end_date=None, viewer_user_id=None, limit=30, offset=0):
        self._validate_scope(broadcaster_id, viewer_user_id, chatter_id)
        keyword = (keyword or "").strip()
        items = [
            event for event in self._filtered(broadcaster_id, start_date, end_date)
            if event["event_type"] == "message"
            and (not chatter_id or event["user_id"] == chatter_id)
            and (not keyword or keyword.casefold() in event["message"].casefold())
        ]
        if keyword:
            self._search_logs.append({
                "keyword": keyword.casefold(), "broadcaster_id": broadcaster_id,
                "viewer_user_id": viewer_user_id, "searched_at": iso(utcnow()),
                "result_broadcaster_ids": sorted({item["broadcaster_id"] for item in items}),
            })
        return {"total": len(items), "items": [
            self._present(item, viewer_user_id) for item in self._newest(items)[offset:offset + limit]
        ]}

    @locked
    def thread(self, event_id, viewer_user_id=None):
        self._validate_scope(viewer_user_id=viewer_user_id)
        focal = self._require_event(event_id, message=True)
        root = focal
        while root.get("reply_to_event_id"):
            root = self._require_event(root["reply_to_event_id"], message=True)
        children = defaultdict(list)
        for event in self._events.values():
            if event["event_type"] == "message":
                children[event.get("reply_to_event_id")].append(event)
        nodes = []
        stack = [(root, 0)]
        while stack:
            event, depth = stack.pop()
            nodes.append({**self._present(event, viewer_user_id), "depth": depth})
            replies = self._newest(children[event["event_id"]])
            stack.extend((reply, depth + 1) for reply in replies)
        self._thread_view_logs.append({
            "root_event_id": root["event_id"], "focal_event_id": focal["event_id"],
            "broadcaster_id": root["broadcaster_id"], "viewer_user_id": viewer_user_id,
            "viewed_at": iso(utcnow()),
        })
        return {"root_event_id": root["event_id"], "focal_event_id": focal["event_id"], "nodes": nodes}

    @locked
    def channel_events(self, role="viewer", viewer_user_id=None, broadcaster_id=None,
                       user_id=None, event_type=None, query=None, start_date=None, end_date=None, limit=30, offset=0):
        broadcaster_id = broadcaster_id or None
        viewer_user_id = viewer_user_id or None
        user_id = user_id or None
        self._validate_scope(broadcaster_id, viewer_user_id, user_id)
        if role == "viewer" and not viewer_user_id:
            raise RepositoryError(422, "viewer_user_id is required for the viewer role")
        if role == "broadcaster" and not broadcaster_id:
            raise RepositoryError(422, "broadcaster_id is required for the broadcaster role")
        actor_filter = viewer_user_id if role == "viewer" else user_id
        query = (query or "").strip().casefold()
        items = [
            event for event in self._filtered(broadcaster_id, start_date, end_date)
            if event["event_type"] != "message"
            and (not actor_filter or event["user_id"] == actor_filter)
            and (not event_type or event["event_type"] == event_type)
            and (not query or query in f'{event["user_name"]} {event["summary"]}'.casefold())
        ]
        start, end = self._bounds(start_date, end_date)
        relations = {(item["user_id"], item["broadcaster_id"]) for item in items if item["user_id"] is not None}
        history = [
            event for event in self._events.values()
            if (event["user_id"], event["broadcaster_id"]) in relations
            and event["event_type"] == "follow"
        ]
        for row in self.follower_daily_changes:
            if (
                (row["follower_user_id"], row["broadcaster_id"]) in relations
                and row["change_type"] in ("followed", "unfollowed")
            ):
                history.append({
                    "event_id": f"fchg:{row['sync_date']}:{row['follower_user_id']}:{row['change_type']}",
                    "user_id": row["follower_user_id"],
                    "broadcaster_id": row["broadcaster_id"],
                    "event_type": "follow" if row["change_type"] == "followed" else "unfollow",
                    "occurred_at": (row["followed_at"] or row["detected_at"])
                    if row["change_type"] == "followed"
                    else row["detected_at"],
                })
        subs = sum(item["event_type"] == "sub" for item in items)
        statistics = {
            "follow_days": follow_days(history, utcnow(), start, end),
            "sub_months_est": subs, "total_subscriptions": subs,
            "total_bits": sum(item["bits"] or 0 for item in items),
            "total_gifted_subs": sum(item["gift_total"] or 0 for item in items),
        }
        return {"total": len(items), "items": [
            self._present(item, viewer_user_id) for item in self._newest(items)[offset:offset + limit]
        ], "statistics": statistics}

    @locked
    def collections(self, user_id, event_type="all", sort="collected_at"):
        self._require_user(user_id)
        items = []
        for (owner, event_id), collection in self._collections.items():
            if owner == user_id and collection["status"] == "in_collection":
                event = self._events[event_id]
                if event_type == "all" or event["event_type"] == event_type:
                    items.append({**self._present(event, user_id), "collected_at": collection["collected_at"]})
        if sort == "broadcaster":
            items.sort(key=lambda item: (item["broadcaster_name"].casefold(), item["event_id"]))
        else:
            items.sort(key=lambda item: (instant(item[sort]), item["event_id"]), reverse=True)
        return {"total": len(items), "items": items}

    @locked
    def collect(self, user_id, event_id, remove=False):
        self._require_user(user_id)
        event_id = str(event_id)
        self._require_event(event_id)
        key = (user_id, event_id)
        previous = self._collections.get(key)
        record = {
            "user_id": user_id, "event_id": event_id,
            "status": "removed" if remove else "in_collection",
            "collected_at": previous["collected_at"] if remove and previous else (None if remove else iso(utcnow())),
        }
        self._collections[key] = record
        return record

    def _keyword_item(self, keyword):
        matches = self._newest([
            event for event in self._events.values()
            if event["event_type"] == "message"
            and (not keyword["broadcaster_id"] or event["broadcaster_id"] == keyword["broadcaster_id"])
            and keyword["keyword"].casefold() in event["message"].casefold()
        ])
        broadcaster = self._users.get(keyword["broadcaster_id"])
        return {
            **keyword, "broadcaster_name": broadcaster["user_name"] if broadcaster else None,
            "total_matches": len(matches),
            "today_matches": sum(instant(item["occurred_at"]).date() == utcnow().date() for item in matches),
            "latest_matches": matches[:5],
        }

    @locked
    def keywords(self, user_id):
        self._require_user(user_id)
        items = [
            self._keyword_item(keyword) for keyword in self._keywords.values()
            if keyword["user_id"] == user_id and keyword["status"] != "deleted"
        ]
        return {"summary": {
            "tracked_keywords": len(items),
            "total_matches": sum(item["total_matches"] for item in items),
            "matches_today": sum(item["today_matches"] for item in items),
        }, "items": items}

    @locked
    def create_keyword(self, user_id, keyword, broadcaster_id=None):
        self._require_user(user_id)
        self._validate_scope(broadcaster_id)
        for item in self._keywords.values():
            if item["user_id"] == user_id and item["broadcaster_id"] == broadcaster_id and item["keyword"].casefold() == keyword.casefold():
                if item["status"] != "deleted":
                    raise RepositoryError(409, "Keyword already tracked in this scope")
                item["status"] = "active"
                item["keyword"] = keyword
                item["created_at"] = iso(utcnow())
                return self._keyword_item(item)
        keyword_id = f"kw_{uuid4().hex}"
        item = {"keyword_id": keyword_id, "user_id": user_id, "keyword": keyword, "broadcaster_id": broadcaster_id, "status": "active", "created_at": iso(utcnow())}
        self._keywords[keyword_id] = item
        return self._keyword_item(item)

    @locked
    def update_keyword(self, keyword_id, user_id, status):
        self._require_user(user_id)
        item = self._keywords.get(str(keyword_id))
        if not item or item["user_id"] != user_id or item["status"] == "deleted":
            raise RepositoryError(404, "Keyword not found")
        item["status"] = status
        return self._keyword_item(item)

    def _stream_item(self, stream):
        events = [event for event in self._events.values() if event["stream_id"] == stream["stream_id"]]
        return {
            **stream, "tags": [self._tags[tag_id] for tag_id in sorted(self._stream_tags[stream["stream_id"]])],
            "message_count": sum(event["event_type"] == "message" for event in events),
            "cheer_bits": sum(event["bits"] or 0 for event in events),
            "new_follows": sum(event["event_type"] == "follow" for event in events),
            "new_subs": sum(event["event_type"] == "sub" for event in events),
        }

    @locked
    def streams(self, broadcaster_id, tag_id=None):
        self._require_user(broadcaster_id, broadcaster=True)
        if tag_id:
            tag = self._require_tag(tag_id)
            if tag["broadcaster_id"] != broadcaster_id:
                raise RepositoryError(400, "Tag belongs to a different broadcaster")
        items = [
            self._stream_item(stream) for stream in self._streams.values()
            if stream["broadcaster_id"] == broadcaster_id
            and (not tag_id or tag_id in self._stream_tags[stream["stream_id"]])
        ]
        items.sort(key=lambda item: item["started_at"], reverse=True)
        return {"total": len(items), "items": items}

    @locked
    def get_stream_broadcaster_id(self, stream_id: str) -> str | None:
        stream = self._streams.get(str(stream_id))
        return str(stream["broadcaster_id"]) if stream else None

    @locked
    def tags(self, broadcaster_id):
        self._require_user(broadcaster_id, broadcaster=True)
        items = [tag for tag in self._tags.values() if tag["broadcaster_id"] == broadcaster_id]
        return {"total": len(items), "items": items}

    def _check_tag_name(self, broadcaster_id, tag_name, exclude=None):
        if any(
            tag["broadcaster_id"] == broadcaster_id and tag["tag_name"].casefold() == tag_name.casefold()
            and tag["tag_id"] != exclude for tag in self._tags.values()
        ):
            raise RepositoryError(409, "Tag name already exists for this broadcaster")

    @locked
    def create_tag(self, broadcaster_id, tag_name, description=""):
        self._require_user(broadcaster_id, broadcaster=True)
        self._check_tag_name(broadcaster_id, tag_name)
        tag_id = f"tag_{uuid4().hex}"
        tag = {"tag_id": tag_id, "broadcaster_id": broadcaster_id, "tag_name": tag_name, "description": description, "updated_at": iso(utcnow())}
        self._tags[tag_id] = tag
        return tag

    @locked
    def update_tag(self, tag_id, broadcaster_id, tag_name, description, expected_updated_at):
        self._require_user(broadcaster_id, broadcaster=True)
        tag = self._require_tag(tag_id)
        if tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(404, "Tag not found for this broadcaster")
        if instant(tag["updated_at"]) != instant(expected_updated_at):
            raise RepositoryError(409, "Tag has been modified; reload before updating")
        self._check_tag_name(broadcaster_id, tag_name, exclude=tag_id)
        updated_at = max(utcnow(), instant(tag["updated_at"]) + timedelta(microseconds=1))
        tag.update(tag_name=tag_name, description=description, updated_at=iso(updated_at))
        return tag

    @locked
    def delete_tag(self, tag_id, broadcaster_id=None):
        tag = self._require_tag(tag_id)
        if broadcaster_id and tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(404, "Tag not found for this broadcaster")
        del self._tags[str(tag_id)]
        for tag_set in self._stream_tags.values():
            tag_set.discard(str(tag_id))
        return {"ok": True, "tag_id": tag_id}

    @locked
    def assign_tag(self, stream_id, broadcaster_id, tag_id, remove=False):
        self._require_user(broadcaster_id, broadcaster=True)
        stream, tag = self._require_stream(stream_id), self._require_tag(tag_id)
        if stream["broadcaster_id"] != broadcaster_id or tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(400, "Stream and tag must belong to the same broadcaster")
        if remove:
            self._stream_tags[stream_id].discard(str(tag_id))
        else:
            self._stream_tags[stream_id].add(str(tag_id))
        return self._stream_item(stream)

    def _period_events(self, broadcaster_id, period):
        self._require_user(broadcaster_id, broadcaster=True)
        days = int(period[:-1])
        today = utcnow().date()
        start = datetime.combine(today - timedelta(days=days - 1), time.min, UTC)
        previous_start = start - timedelta(days=days)
        events = self._filtered(broadcaster_id)
        current = [event for event in events if start <= instant(event["occurred_at"]) <= utcnow()]
        previous = [event for event in events if previous_start <= instant(event["occurred_at"]) < start]
        return current, previous, start, days

    @staticmethod
    def _metrics(events, previous):
        def counts(items):
            return {
                "total_events": sum(item["event_type"] != "message" for item in items),
                "messages": sum(item["event_type"] == "message" for item in items),
                "followers": sum(item["event_type"] == "follow" for item in items),
                "total_subscriptions": sum(item["event_type"] == "sub" for item in items),
            }
        current_counts, old_counts = counts(events), counts(previous)
        return {
            name: {"value": value, "change_pct": round(
                (value - old_counts[name]) * 100 / old_counts[name], 2
            ) if old_counts[name] else (100.0 if value else 0.0)}
            for name, value in current_counts.items()
        }

    @staticmethod
    def _activity(events, start, days):
        counts = Counter(instant(event["occurred_at"]).date() for event in events)
        return [
            {"date": (start + timedelta(days=index)).date().isoformat(),
             "label": (start + timedelta(days=index)).strftime("%a"),
             "count": counts[(start + timedelta(days=index)).date()]}
            for index in range(days)
        ]

    @locked
    def dashboard(self, broadcaster_id, period="7d"):
        events, previous, start, days = self._period_events(broadcaster_id, period)
        non_message_events = [event for event in events if event["event_type"] != "message"]
        by_type = {
            kind: self._activity([event for event in events if event["event_type"] == kind], start, days)
            for kind in ("message", "follow", "sub", "sub_end", "gifting_sub", "cheer")
        }
        return {
            "broadcaster_id": broadcaster_id, "period": period,
            "metrics": self._metrics(events, previous),
            "event_activity": self._activity(non_message_events, start, days),
            "event_activity_by_type": by_type,
            "recent_events": self._newest(non_message_events)[:10],
        }

    @locked
    def follower_changes(self, broadcaster_id, period="7d"):
        self._require_user(broadcaster_id, broadcaster=True)
        days = int(period[:-1])
        today = utcnow().date()
        start_date = today - timedelta(days=days - 1)
        matching = [
            row for row in self.follower_daily_changes
            if row["broadcaster_id"] == broadcaster_id
            and start_date <= date.fromisoformat(row["sync_date"]) <= today
        ]
        matching.sort(
            key=lambda row: (row["sync_date"], row["detected_at"], row["follower_user_id"]),
            reverse=True,
        )

        def to_entry(row):
            uid = row["follower_user_id"]
            user = self._users.get(uid)
            return {
                "event_id": f"fchg:{row['sync_date']}:{uid}:{row['change_type']}",
                "user_id": uid,
                "user_name": user["user_name"] if user else uid,
                "occurred_at": (row["followed_at"] or row["detected_at"])
                if row["change_type"] == "followed"
                else row["detected_at"],
            }

        new = [to_entry(row) for row in matching if row["change_type"] == "followed"]
        lost = [to_entry(row) for row in matching if row["change_type"] == "unfollowed"]
        return {
            "broadcaster_id": broadcaster_id,
            "period": period,
            "new_followers": new,
            "lost_followers": lost,
            "net_change": len(new) - len(lost),
        }

    @locked
    def sync_followers(self, broadcaster_id: str | None = None):
        today_str = utcnow().date().isoformat()
        if broadcaster_id is not None:
            user = self._users.get(broadcaster_id)
            broadcaster_ids = [broadcaster_id] if (user and user.get("is_broadcaster")) else []
        else:
            broadcaster_ids = sorted(
                uid for uid, user in self._users.items() if user.get("is_broadcaster")
            )

        results = []
        for bid in broadcaster_ids:
            changes = [row for row in self.follower_daily_changes if row["broadcaster_id"] == bid]
            gained_today = sum(
                1 for row in changes
                if row["sync_date"] == today_str and row["change_type"] == "followed"
            )
            lost_today = sum(
                1 for row in changes
                if row["sync_date"] == today_str and row["change_type"] == "unfollowed"
            )
            active_followers = {
                row["follower_user_id"] for row in changes if row["change_type"] == "followed"
            }
            for row in changes:
                if row["change_type"] == "unfollowed":
                    active_followers.discard(row["follower_user_id"])
            results.append({
                "broadcaster_id": bid,
                "status": "completed",
                "is_baseline": False,
                "follower_count": len(active_followers),
                "gained_count": gained_today,
                "lost_count": lost_today,
                "error": None,
            })

        return {
            "sync_date": today_str,
            "total_broadcasters": len(results),
            "succeeded": len(results),
            "failed": 0,
            "results": results,
        }

    @locked
    def overview(self, broadcaster_id, period="7d"):
        events, previous, start, days = self._period_events(broadcaster_id, period)
        metrics = self._metrics(events, previous)
        def bits_total(items):
            cheers = [item for item in items if item["event_type"] == "cheer"]
            return sum(item["bits"] for item in cheers) if all(item["bits"] is not None for item in cheers) else None
        current_bits, previous_bits = bits_total(events), bits_total(previous)
        metrics["total_bits"] = {
            "value": current_bits,
            "change_pct": (
                round((current_bits - previous_bits) * 100 / previous_bits, 2)
                if previous_bits else (100.0 if current_bits else 0.0)
            ) if current_bits is not None and previous_bits is not None else None,
        }
        metrics["avg_messages_per_day"] = {
            "value": round(metrics["messages"]["value"] / days, 2),
            "change_pct": metrics["messages"]["change_pct"],
        }
        daily_follows = self._activity([event for event in events if event["event_type"] == "follow"], start, days)
        daily_bits = [
            {"date": (start + timedelta(days=index)).date().isoformat(),
             "label": (start + timedelta(days=index)).date().isoformat(),
             "bits": bits_total([event for event in events
                                 if instant(event["occurred_at"]).date() == (start + timedelta(days=index)).date()])}
            for index in range(days)
        ]
        for point in daily_follows:
            point["label"] = point["date"]
        tiers = Counter(event["tier"] for event in events if event["event_type"] == "sub")
        subscriptions = [{"tier": f"Tier {index}", "tier_code": code, "count": tiers[code]}
                         for index, code in enumerate(("1000", "2000", "3000"), 1)]
        if None in tiers:
            subscriptions.append({"tier": "Unknown tier", "tier_code": None, "count": tiers[None]})
        gifts = [event for event in events if event["event_type"] == "gifting_sub"]
        quantities_known = all(gift["gift_total"] is not None for gift in gifts)
        total_gifted = sum(gift["gift_total"] for gift in gifts) if quantities_known else None
        gifters = {}
        for gift in gifts:
            if gift["user_id"] and gift["user_name"] and gift["is_anonymous"] is False and gift["gift_total"] is not None:
                entry = gifters.setdefault(gift["user_id"], {"name": gift["user_name"], "total": 0})
                entry["total"] += gift["gift_total"]
        top = sorted(gifters.items(), key=lambda item: (-item[1]["total"], item[0]))
        top_gifter = top[0][1] if top and quantities_known else None
        def day_summary(day):
            items = [event for event in events if instant(event["occurred_at"]).date() == day]
            return {
                "messages": sum(item["event_type"] == "message" for item in items),
                "events": sum(item["event_type"] != "message" for item in items),
                "bits": sum(item["bits"] or 0 for item in items),
                "subscriptions": sum(item["event_type"] == "sub" for item in items),
                "follows": sum(item["event_type"] == "follow" for item in items),
            }
        return {
            "broadcaster_id": broadcaster_id, "period": period, "metrics": metrics,
            "daily_messages": self._activity([event for event in events if event["event_type"] == "message"], start, days),
            "daily_follows": daily_follows, "daily_bits": daily_bits,
            "subscription_distribution": subscriptions,
            "gift_stats": {
                "total_gifted": total_gifted,
                "top_gifter": top_gifter["name"] if top_gifter else None,
                "top_gifter_count": top_gifter["total"] if top_gifter else None,
                "avg_gift_batch": round(total_gifted / len(gifts), 2) if gifts and quantities_known else None,
            },
            "event_distribution": [
                {"event_type": kind, "count": sum(event["event_type"] == kind for event in events)}
                for kind in ("message", "follow", "sub", "gifting_sub", "cheer")
            ],
            "today": day_summary(utcnow().date()), "yesterday": day_summary(utcnow().date() - timedelta(days=1)),
            "follower_changes": self.follower_changes(broadcaster_id, period),
        }

    @locked
    def interactions(self, broadcaster_id):
        self._require_user(broadcaster_id, broadcaster=True)
        searches = Counter(
            log["keyword"] for log in self._search_logs
            if log["broadcaster_id"] == broadcaster_id
            or (log["broadcaster_id"] is None and broadcaster_id in log["result_broadcaster_ids"])
        )
        threads = Counter(log["root_event_id"] for log in self._thread_view_logs if log["broadcaster_id"] == broadcaster_id)
        return {
            "broadcaster_id": broadcaster_id,
            "trending_searches": [{"keyword": keyword, "count": count} for keyword, count in sorted(searches.items(), key=lambda pair: (-pair[1], pair[0]))[:10]],
            "hot_threads": [{"root_event_id": root, "message": self._events[root]["message"], "view_count": count} for root, count in sorted(threads.items(), key=lambda pair: (-pair[1], pair[0]))[:10]],
        }

    @locked
    def timeline(self, stream_id, bucket_minutes=5):
        stream = self._require_stream(stream_id)
        start = instant(stream["started_at"])
        end = instant(stream["ended_at"]) if stream["ended_at"] else utcnow()
        width = bucket_minutes * 60
        count = max(1, int((end - start).total_seconds() // width) + 1)
        buckets = [
            {"started_at": iso(start + timedelta(seconds=index * width)),
             "message_count": 0, "reply_count": 0, "cheer_bits": 0, "new_subs": 0, "new_follows": 0,
             "is_highlight": False} for index in range(count)
        ]
        for event in self._events.values():
            if event["stream_id"] != stream_id:
                continue
            index = int((instant(event["occurred_at"]) - start).total_seconds() // width)
            if not 0 <= index < count:
                continue
            bucket = buckets[index]
            bucket["message_count"] += event["event_type"] == "message"
            bucket["reply_count"] += event.get("reply_to_event_id") is not None
            bucket["cheer_bits"] += event["bits"] or 0
            bucket["new_subs"] += event["event_type"] == "sub"
            bucket["new_follows"] += event["event_type"] == "follow"
        scores = [item["message_count"] + item["reply_count"] + item["cheer_bits"] / 100 + item["new_subs"] * 3 + item["new_follows"] for item in buckets]
        peak = max(scores, default=0)
        for bucket, score in zip(buckets, scores):
            bucket["is_highlight"] = peak > 0 and score >= peak * 0.8
        return {"stream_id": stream_id, "bucket_minutes": bucket_minutes,
                "buckets": buckets, "highlights": [item for item in buckets if item["is_highlight"]]}

    def _performance(self, streams):
        ids = {stream["stream_id"] for stream in streams}
        events = [event for event in self._events.values() if event["stream_id"] in ids]
        hours = sum(
            ((instant(stream["ended_at"]) if stream["ended_at"] else utcnow()) - instant(stream["started_at"])).total_seconds() / 3600
            for stream in streams
        )
        messages = sum(event["event_type"] == "message" for event in events)
        replies = sum(event.get("reply_to_event_id") is not None for event in events)
        return {
            "stream_count": len(streams), "messages_per_hour": round(messages / hours, 2) if hours else 0,
            "reply_rate": round(replies / messages, 4) if messages else 0,
            "average_bits": round(sum(event["bits"] or 0 for event in events) / len(streams), 2) if streams else 0,
            "average_new_subs": round(sum(event["event_type"] == "sub" for event in events) / len(streams), 2) if streams else 0,
        }

    @locked
    def tag_performance(self, broadcaster_id):
        self._require_user(broadcaster_id, broadcaster=True)
        streams = [stream for stream in self._streams.values() if stream["broadcaster_id"] == broadcaster_id]
        tags = [
            {"tag_id": tag["tag_id"], "tag_name": tag["tag_name"], **self._performance([
                stream for stream in streams if tag["tag_id"] in self._stream_tags[stream["stream_id"]]
            ])} for tag in self._tags.values() if tag["broadcaster_id"] == broadcaster_id
        ]
        categories = [
            {"stream_category": category, **self._performance([stream for stream in streams if stream["stream_category"] == category])}
            for category in sorted({stream["stream_category"] for stream in streams})
        ]
        return {"broadcaster_id": broadcaster_id, "tags": tags, "categories": categories}

    @locked
    def top_interactors(self, broadcaster_id, period="30d"):
        events, _, _, _ = self._period_events(broadcaster_id, period)
        users = {}
        def entry(user_id):
            return users.setdefault(user_id, {
                "user_id": user_id, "user_name": self._users[user_id]["user_name"],
                "message_count": 0, "replies_received": 0, "bits": 0, "gifted_subs": 0, "score": 0,
            })
        for event in events:
            if not event["user_id"]:
                continue
            user = entry(event["user_id"])
            user["message_count"] += event["event_type"] == "message"
            user["bits"] += event["bits"] or 0
            user["gifted_subs"] += event["gift_total"] or 0
            parent_id = event.get("reply_to_event_id")
            if parent_id:
                parent = self._events[parent_id]
                entry(parent["user_id"])["replies_received"] += 1
        for user in users.values():
            user["score"] = user["message_count"] + user["replies_received"] * 2 + user["bits"] // 100 + user["gifted_subs"] * 5
        return {"broadcaster_id": broadcaster_id, "period": period,
                "items": sorted(users.values(), key=lambda item: (-item["score"], item["user_id"]))}

    @locked
    def ingest(self, notification_id, subscription_type, event):
        if notification_id in self._notifications:
            stored_notif = self._notifications[notification_id]
            return {
                "status": "accepted",
                "duplicate": True,
                "event_id": stored_notif.get("event_id"),
                "stream_id": stored_notif.get("stream_id"),
            }
        if subscription_type in ("stream.online", "stream.offline", "channel.update"):
            broadcaster_id = event.get("broadcaster_user_id")
            broadcaster = self._require_user(broadcaster_id, broadcaster=True)
            if subscription_type == "stream.online":
                raw_started = event.get("started_at")
                try:
                    started_at = instant(raw_started) if raw_started else utcnow()
                except (ValueError, TypeError, AttributeError):
                    raise RepositoryError(400, "Invalid event timestamp") from None
                raw_id = event.get("id")
                stream_id = (
                    str(raw_id).strip()
                    if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) and str(raw_id).strip()
                    else f"st_{uuid4().hex}"
                )
                raw_title = event.get("title")
                title = (
                    raw_title.strip()
                    if isinstance(raw_title, str) and raw_title.strip()
                    else f"{broadcaster['user_name']}'s Live Stream"
                )
                raw_game = event.get("game_name") or event.get("category_name")
                game_name = raw_game.strip() if isinstance(raw_game, str) and raw_game.strip() else "Just Chatting"
                if stream_id not in self._streams:
                    self._streams[stream_id] = {
                        "stream_id": stream_id,
                        "broadcaster_id": broadcaster_id,
                        "broadcaster_name": broadcaster["user_name"],
                        "title": title,
                        "stream_category": game_name,
                        "started_at": iso(started_at),
                        "ended_at": None,
                        "vod_status": "live",
                    }
                    self._stream_tags.setdefault(stream_id, set())
                self._notifications[notification_id] = {"event_id": None, "stream_id": stream_id}
                return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": stream_id}
            if subscription_type == "stream.offline":
                raw_ended = event.get("ended_at") or event.get("occurred_at")
                try:
                    ended_at = instant(raw_ended) if raw_ended else utcnow()
                except (ValueError, TypeError, AttributeError):
                    raise RepositoryError(400, "Invalid event timestamp") from None
                open_streams = [
                    stream for stream in self._streams.values()
                    if stream["broadcaster_id"] == broadcaster_id and stream["ended_at"] is None
                ]
                open_streams.sort(key=lambda s: (instant(s["started_at"]), s["stream_id"]), reverse=True)
                if not open_streams:
                    self._notifications[notification_id] = {"event_id": None, "stream_id": None}
                    return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": None}
                open_stream = open_streams[0]
                effective_end = max(instant(open_stream["started_at"]), ended_at)
                open_stream["ended_at"] = iso(effective_end)
                open_stream["vod_status"] = "recorded"
                stream_id = open_stream["stream_id"]
                self._notifications[notification_id] = {"event_id": None, "stream_id": None}
                return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": stream_id}
            raw_title = event.get("title")
            title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else None
            raw_game = event.get("category_name") or event.get("game_name")
            game_name = raw_game.strip() if isinstance(raw_game, str) and raw_game.strip() else None
            open_streams = [
                stream for stream in self._streams.values()
                if stream["broadcaster_id"] == broadcaster_id and stream["ended_at"] is None
            ]
            open_streams.sort(key=lambda s: (instant(s["started_at"]), s["stream_id"]), reverse=True)
            open_stream = open_streams[0] if open_streams else None
            if open_stream is not None:
                if title is not None:
                    open_stream["title"] = title
                if game_name is not None:
                    open_stream["stream_category"] = game_name
            stream_id = open_stream["stream_id"] if open_stream is not None else None
            self._notifications[notification_id] = {"event_id": None, "stream_id": None}
            return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": stream_id}
        mapping = {
            "channel.chat.message": "message", "channel.follow": "follow", "channel.subscribe": "sub",
            "channel.subscription.end": "sub_end", "channel.subscription.gift": "gifting_sub", "channel.cheer": "cheer",
        }
        kind = mapping.get(subscription_type)
        if not kind:
            raise RepositoryError(400, "Unsupported EventSub subscription type")
        broadcaster_id = event.get("broadcaster_user_id")
        self._require_user(broadcaster_id, broadcaster=True)
        anonymous = event.get("is_anonymous", False)
        if not isinstance(anonymous, bool) or (anonymous and kind not in ("cheer", "gifting_sub")):
            raise RepositoryError(400, "Invalid anonymous event")
        user_id = None if anonymous else event.get("chatter_user_id" if kind == "message" else "user_id")
        if not anonymous and (not isinstance(user_id, str) or not user_id.strip()):
            raise RepositoryError(400, "Event requires a user ID")
        name = "Anonymous" if anonymous else event.get("chatter_user_name" if kind == "message" else "user_name", user_id)
        login = event.get("chatter_user_login" if kind == "message" else "user_login", user_id)
        if not anonymous and (not isinstance(name, str) or not isinstance(login, str)):
            raise RepositoryError(400, "Invalid user name or login")
        timestamp = event.get("followed_at") or event.get("message_sent_at") or event.get("occurred_at")
        try:
            occurred = instant(timestamp) if timestamp else utcnow()
        except (ValueError, TypeError, AttributeError):
            raise RepositoryError(400, "Invalid event timestamp") from None
        details = {}
        if kind == "message":
            message = event.get("message")
            text = message.get("text") if isinstance(message, dict) else None
            if not isinstance(text, str) or not text.strip():
                raise RepositoryError(400, "Chat message requires message.text")
            message_id = event.get("message_id")
            if not isinstance(message_id, str) or not message_id:
                raise RepositoryError(400, "Chat message requires message_id")
            parent_id = None
            reply = event.get("reply")
            if reply is not None:
                if not isinstance(reply, dict):
                    raise RepositoryError(400, "Invalid chat reply")
                parent_message = reply.get("parent_message_id")
                if not isinstance(parent_message, str) or not parent_message:
                    raise RepositoryError(400, "Reply requires parent_message_id")
                parent = next((
                    item for item in self._events.values()
                    if item["event_type"] == "message" and item["message_id"] == parent_message
                ), None)
                if not parent:
                    raise RepositoryError(404, "Parent message not found")
                if parent["broadcaster_id"] != broadcaster_id:
                    raise RepositoryError(400, "Reply must belong to the same broadcaster")
                parent_id = parent["event_id"]
            color = event.get("color")
            if color is not None and not isinstance(color, str):
                raise RepositoryError(400, "Invalid chat color")
            details.update(message=text, message_id=message_id, reply_to_event_id=parent_id, color=color)
            summary = text
        elif kind in ("cheer", "gifting_sub"):
            amount = event.get("bits" if kind == "cheer" else "total")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise RepositoryError(400, "Bits or gift total must be a positive integer")
            details["bits" if kind == "cheer" else "gift_total"] = amount
            summary = f"Cheered {amount} Bits" if kind == "cheer" else f"Gifted {amount} subscriptions"
            if kind == "cheer":
                text = event.get("message", "")
                if not isinstance(text, str):
                    raise RepositoryError(400, "Cheer message must be text")
                summary += f": {text}" if text else ""
        else:
            summary = "Started following the channel" if kind == "follow" else "Subscribed to the channel"
        if kind in ("sub", "sub_end", "gifting_sub"):
            tier = event.get("tier", "1000")
            if tier not in ("1000", "2000", "3000"):
                raise RepositoryError(400, "Invalid subscription tier")
            details["tier"] = tier
            if kind == "sub":
                summary = format_sub_summary(tier)
            elif kind == "sub_end":
                summary = format_sub_end_summary(tier)
            else:
                summary = format_gift_summary(details["gift_total"], tier)
        # Validate the entire payload before mutating users, events, or the dedup index.
        if user_id and user_id not in self._users:
            self._users[user_id] = {
                "user_id": user_id, "user_login": login, "user_name": name,
                "is_broadcaster": False, "collection_status": "active",
            }
        event_id = f"ev_{uuid4().hex}"
        stored = self._new_event(event_id, kind, user_id, broadcaster_id, summary, occurred, self._stream_at(broadcaster_id, occurred))
        stored.update(details)
        self._notifications[notification_id] = {"event_id": event_id, "stream_id": None}
        return {"status": "accepted", "duplicate": False, "event_id": event_id, "stream_id": None}
