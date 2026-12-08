"""Native PostgreSQL storage with MongoDB behavior logs (no in-memory state)."""

from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from functools import wraps
from uuid import uuid4

import psycopg
from psycopg_pool import PoolTimeout
from pymongo.errors import PyMongoError

from ..db import ensure_pg_migrations, get_mongo_db, get_pg_pool
from .base import RepositoryError
from .follow_duration import follow_days

UTC = timezone.utc
KINDS = {
    "channel.chat.message": "message", "channel.follow": "follow",
    "channel.subscribe": "sub", "channel.subscription.end": "sub_end",
    "channel.subscription.gift": "gifting_sub", "channel.cheer": "cheer",
}
STREAM_SUBSCRIPTIONS = frozenset({"stream.online", "stream.offline", "channel.update"})

MESSAGE_FIELDS = """
    e.event_id, COALESCE(m.twitch_chat_message_id, e.event_id) AS message_id,
    COALESCE(e.user_id, '') AS user_id, COALESCE(u.display_name, 'Deleted user') AS user_name,
    e.broadcaster_id, b.display_name AS broadcaster_name,
    m.message, m.color, m.reply_to_event_id, e.occurred_at,
    (m.reply_to_event_id IS NOT NULL OR EXISTS (
        SELECT 1 FROM message_event child WHERE child.reply_to_event_id = e.event_id
    )) AS has_thread,
    COALESCE(c.status = 'in_collection', FALSE) AS is_collected
"""
MESSAGE_JOINS = """
    FROM message_event m JOIN event e USING (event_id)
    LEFT JOIN users u ON u.user_id = e.user_id
    JOIN users b ON b.user_id = e.broadcaster_id
    LEFT JOIN collects c ON c.event_id = e.event_id AND c.user_id = %s
"""
EVENT_SELECT = """
    SELECT e.*, COALESCE(u.display_name, 'Anonymous') AS user_name,
           b.display_name AS broadcaster_name, m.message, ch.bits,
           COALESCE(s.tier, se.tier, g.tier) AS tier, g.total AS gift_total,
           COALESCE(ch.is_anonymous, g.is_anonymous, FALSE) AS is_anonymous,
           (m.reply_to_event_id IS NOT NULL OR EXISTS (
               SELECT 1 FROM message_event child WHERE child.reply_to_event_id = e.event_id
           )) AS has_thread,
           COALESCE(c.status = 'in_collection', FALSE) AS is_collected,
           c.collected_at,
           CASE e.event_type
             WHEN 'message' THEN m.message
             WHEN 'follow' THEN 'Started following the channel'
             WHEN 'sub' THEN 'Subscribed at ' || CASE s.tier
               WHEN '1000' THEN 'Tier 1'
               WHEN '2000' THEN 'Tier 2'
               WHEN '3000' THEN 'Tier 3'
               ELSE COALESCE('Tier ' || s.tier, 'Unknown tier')
             END
             WHEN 'sub_end' THEN CASE se.tier
               WHEN '1000' THEN 'Subscription ended (Tier 1)'
               WHEN '2000' THEN 'Subscription ended (Tier 2)'
               WHEN '3000' THEN 'Subscription ended (Tier 3)'
               ELSE 'Subscription ended'
             END
             WHEN 'gifting_sub' THEN 'Gifted ' || g.total ||
               CASE g.tier
                 WHEN '1000' THEN ' Tier 1 '
                 WHEN '2000' THEN ' Tier 2 '
                 WHEN '3000' THEN ' Tier 3 '
                 ELSE ' '
               END ||
               CASE WHEN g.total = 1 THEN 'subscription' ELSE 'subscriptions' END
             WHEN 'cheer' THEN 'Cheered ' || ch.bits || ' Bits' ||
                 CASE WHEN ch.message = '' THEN '' ELSE ': ' || ch.message END
           END AS summary
    FROM event e JOIN users b ON b.user_id = e.broadcaster_id
    LEFT JOIN users u ON u.user_id = e.user_id
    LEFT JOIN message_event m USING (event_id)
    LEFT JOIN cheer_event ch USING (event_id)
    LEFT JOIN sub_event s USING (event_id)
    LEFT JOIN sub_end_event se USING (event_id)
    LEFT JOIN gifting_sub_event g USING (event_id)
    LEFT JOIN collects c ON c.event_id = e.event_id AND c.user_id = %s
"""
THREAD_SQL = """
    WITH RECURSIVE ancestors AS (
        SELECT event_id, reply_to_event_id, ARRAY[event_id]::VARCHAR[] AS path
        FROM message_event WHERE event_id = %s
        UNION ALL
        SELECT p.event_id, p.reply_to_event_id, a.path || p.event_id
        FROM ancestors a JOIN message_event p ON p.event_id = a.reply_to_event_id
        WHERE NOT p.event_id = ANY(a.path)
    ), root AS (
        SELECT event_id FROM ancestors ORDER BY cardinality(path) DESC LIMIT 1
    ), tree AS (
        SELECT m.event_id, 0 AS depth, ARRAY[m.event_id]::VARCHAR[] AS path
        FROM message_event m JOIN root USING (event_id)
        UNION ALL
        SELECT child.event_id, tree.depth + 1, tree.path || child.event_id
        FROM tree JOIN message_event child ON child.reply_to_event_id = tree.event_id
        WHERE NOT child.event_id = ANY(tree.path)
    )
    SELECT """ + MESSAGE_FIELDS + """, tree.depth, root.event_id AS root_event_id
    """ + MESSAGE_JOINS + """
    JOIN tree ON tree.event_id = e.event_id CROSS JOIN root
    ORDER BY tree.depth, e.occurred_at, e.event_id
"""


def now():
    return datetime.now(UTC)


def instant(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def literal_pattern(value):
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def transaction(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        try:
            with get_pg_pool().connection() as conn, conn.transaction():
                return method(self, conn, *args, **kwargs)
        except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout, PyMongoError) as exc:
            raise RepositoryError(503, "Database service unavailable") from exc
        except (psycopg.IntegrityError, psycopg.DataError) as exc:
            raise RepositoryError(400, "Invalid data or conflicting database constraints") from exc
    return wrapped


@contextmanager
def unique_conflict(detail):
    try:
        yield
    except psycopg.errors.UniqueViolation as exc:
        raise RepositoryError(409, detail) from exc


class DatabaseRepository:
    @staticmethod
    def _user(conn, user_id, broadcaster=False):
        row = conn.execute("SELECT * FROM users WHERE user_id = %s", (user_id,)).fetchone()
        if not row or (broadcaster and not row["is_broadcaster"]):
            raise RepositoryError(404, "Broadcaster not found" if broadcaster else "User not found")
        return row

    def _scope(self, conn, broadcaster_id=None, viewer_user_id=None, chatter_id=None):
        if broadcaster_id:
            self._user(conn, broadcaster_id, True)
        for user_id in (viewer_user_id, chatter_id):
            if user_id:
                self._user(conn, user_id)

    @staticmethod
    def _bounds(start_date=None, end_date=None):
        def boundary(value, end=False):
            if value is None:
                return None
            if isinstance(value, datetime):
                return instant(value)
            return datetime.combine(value, time.max if end else time.min, UTC)
        start, end = boundary(start_date), boundary(end_date, True)
        if start and end and start > end:
            raise RepositoryError(422, "start_date must not be after end_date")
        return start, end

    @staticmethod
    def _filters(broadcaster_id=None, chatter_id=None, start=None, end=None):
        clauses, params = [], []
        for column, operator, value in (
            ("e.broadcaster_id", "=", broadcaster_id), ("e.user_id", "=", chatter_id),
            ("e.occurred_at", ">=", start), ("e.occurred_at", "<=", end),
        ):
            if value is not None:
                clauses.append(f"{column} {operator} %s")
                params.append(value)
        return clauses, params

    @transaction
    def users(self, conn):
        rows = conn.execute("""
            SELECT user_id, login AS user_login, display_name AS user_name,
                   profile_image_url, is_broadcaster,
                   'active' AS collection_status
            FROM users ORDER BY is_broadcaster DESC, user_id
        """).fetchall()
        return {"users": rows}

    @transaction
    def search_users(self, conn, query: str, scope: str = "broadcaster", broadcaster_id: str | None = None, limit: int = 8):
        term = query.strip()
        if not term:
            return {"users": []}
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        contains_pattern = f"%{escaped}%"
        prefix_pattern = f"{escaped}%"

        clauses = ["(u.login ILIKE %s ESCAPE '\\' OR u.display_name ILIKE %s ESCAPE '\\')"]
        params: list[Any] = [contains_pattern, contains_pattern]

        if scope == "broadcaster":
            clauses.append("u.is_broadcaster = TRUE")
        elif scope == "chatter":
            if broadcaster_id:
                clauses.append("""
                    EXISTS (
                        SELECT 1 FROM event e
                        WHERE e.user_id = u.user_id
                          AND e.broadcaster_id = %s
                          AND e.event_type = 'message'
                    )
                """)
                params.append(broadcaster_id)
            else:
                clauses.append("""
                    EXISTS (
                        SELECT 1 FROM event e
                        WHERE e.user_id = u.user_id
                          AND e.event_type = 'message'
                    )
                """)
        elif scope == "initiator":
            clauses.append("""
                EXISTS (
                    SELECT 1 FROM event e
                    WHERE e.user_id = u.user_id
                      AND e.broadcaster_id = %s
                      AND e.event_type <> 'message'
                )
            """)
            params.append(broadcaster_id)

        params.extend([term, term, prefix_pattern, prefix_pattern, limit])
        rows = conn.execute(f"""
            SELECT u.user_id, u.login AS user_login, u.display_name AS user_name,
                   u.profile_image_url, u.is_broadcaster,
                   'active' AS collection_status
            FROM users u
            WHERE {' AND '.join(clauses)}
            ORDER BY
                CASE WHEN LOWER(u.login) = LOWER(%s) OR LOWER(u.display_name) = LOWER(%s) THEN 0 ELSE 1 END,
                CASE WHEN u.login ILIKE %s ESCAPE '\\' OR u.display_name ILIKE %s ESCAPE '\\' THEN 0 ELSE 1 END,
                u.display_name ASC,
                u.user_id ASC
            LIMIT %s
        """, tuple(params)).fetchall()
        return {"users": rows}

    @transaction
    def event_initiators(self, conn, broadcaster_id):
        rows = conn.execute("""
            SELECT u.user_id, u.login AS user_login, u.display_name AS user_name,
                   u.profile_image_url, u.is_broadcaster,
                   'active' AS collection_status
            FROM users u
            WHERE EXISTS (
                SELECT 1 FROM event e
                WHERE e.user_id = u.user_id
                  AND e.broadcaster_id = %s
                  AND e.event_type <> 'message'
            )
            ORDER BY u.user_id
        """, (broadcaster_id,)).fetchall()
        return {"users": rows}

    @transaction
    def get_user(self, conn, user_id: str):
        return conn.execute("""
            SELECT user_id, login AS user_login, display_name AS user_name,
                   profile_image_url, is_broadcaster,
                   'active' AS collection_status
            FROM users WHERE user_id = %s
        """, (user_id,)).fetchone()

    @transaction
    def upsert_twitch_user(
        self,
        conn,
        user_id: str,
        login: str,
        display_name: str,
        profile_image_url: str | None = None,
        broadcaster_type: str = "",
        is_broadcaster: bool | None = None,
    ):
        if is_broadcaster is None:
            return conn.execute("""
                INSERT INTO users (user_id, login, display_name, profile_image_url, broadcaster_type, is_broadcaster)
                VALUES (%s, %s, %s, %s, %s, FALSE)
                ON CONFLICT (user_id) DO UPDATE SET
                    login = EXCLUDED.login,
                    display_name = EXCLUDED.display_name,
                    profile_image_url = EXCLUDED.profile_image_url,
                    broadcaster_type = EXCLUDED.broadcaster_type,
                    updated_at = NOW()
                RETURNING user_id, login AS user_login, display_name AS user_name,
                          profile_image_url, is_broadcaster, 'active' AS collection_status
            """, (user_id, login, display_name, profile_image_url, broadcaster_type)).fetchone()
        return conn.execute("""
            INSERT INTO users (user_id, login, display_name, profile_image_url, broadcaster_type, is_broadcaster)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                login = EXCLUDED.login,
                display_name = EXCLUDED.display_name,
                profile_image_url = EXCLUDED.profile_image_url,
                broadcaster_type = EXCLUDED.broadcaster_type,
                is_broadcaster = EXCLUDED.is_broadcaster,
                updated_at = NOW()
            RETURNING user_id, login AS user_login, display_name AS user_name,
                      profile_image_url, is_broadcaster, 'active' AS collection_status
        """, (user_id, login, display_name, profile_image_url, broadcaster_type, bool(is_broadcaster))).fetchone()

    @transaction
    def set_broadcaster_status(self, conn, user_id: str, is_broadcaster: bool):
        row = conn.execute("""
            UPDATE users
            SET is_broadcaster = %s,
                updated_at = NOW()
            WHERE user_id = %s
            RETURNING user_id, login AS user_login, display_name AS user_name,
                      profile_image_url, is_broadcaster, 'active' AS collection_status
        """, (bool(is_broadcaster), user_id)).fetchone()
        if row is None:
            raise RepositoryError(404, "User not found")
        return row

    @transaction
    def upsert_broadcaster_token(
        self,
        conn,
        broadcaster_id: str,
        access_token_enc: str,
        refresh_token_enc: str,
        granted_scopes: list[str],
        expires_at,
        status: str = "active",
    ):
        ensure_pg_migrations()
        row = conn.execute("""
            INSERT INTO broadcaster_oauth_token (
                broadcaster_id, access_token_enc, refresh_token_enc,
                granted_scopes, expires_at, status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (broadcaster_id) DO UPDATE SET
                access_token_enc = EXCLUDED.access_token_enc,
                refresh_token_enc = EXCLUDED.refresh_token_enc,
                granted_scopes = EXCLUDED.granted_scopes,
                expires_at = EXCLUDED.expires_at,
                status = EXCLUDED.status,
                updated_at = NOW()
            RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                      granted_scopes, expires_at, status, created_at, updated_at
        """, (
            broadcaster_id,
            access_token_enc,
            refresh_token_enc,
            list(granted_scopes),
            expires_at,
            status,
        )).fetchone()
        return row

    @transaction
    def get_broadcaster_token(self, conn, broadcaster_id: str):
        ensure_pg_migrations()
        return conn.execute("""
            SELECT broadcaster_id, access_token_enc, refresh_token_enc,
                   granted_scopes, expires_at, status, created_at, updated_at
            FROM broadcaster_oauth_token
            WHERE broadcaster_id = %s
        """, (broadcaster_id,)).fetchone()

    @transaction
    def delete_broadcaster_token(self, conn, broadcaster_id: str) -> bool:
        ensure_pg_migrations()
        cur = conn.execute(
            "DELETE FROM broadcaster_oauth_token WHERE broadcaster_id = %s",
            (broadcaster_id,),
        )
        return cur.rowcount > 0

    @transaction
    def mark_broadcaster_token_status(
        self, conn, broadcaster_id: str, status: str, expected_refresh_token_enc: str | None = None
    ):
        ensure_pg_migrations()
        if expected_refresh_token_enc is not None:
            return conn.execute("""
                UPDATE broadcaster_oauth_token
                SET status = %s,
                    updated_at = NOW()
                WHERE broadcaster_id = %s AND refresh_token_enc = %s
                RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                          granted_scopes, expires_at, status, created_at, updated_at
            """, (status, broadcaster_id, expected_refresh_token_enc)).fetchone()
        return conn.execute("""
            UPDATE broadcaster_oauth_token
            SET status = %s,
                updated_at = NOW()
            WHERE broadcaster_id = %s
            RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                      granted_scopes, expires_at, status, created_at, updated_at
        """, (status, broadcaster_id)).fetchone()

    @transaction
    def admin_broadcasters(self, conn):
        ensure_pg_migrations()
        return conn.execute("""
            WITH event_stats AS (
                SELECT broadcaster_id,
                       COUNT(*) FILTER (WHERE event_type <> 'message') AS total_events,
                       COUNT(*) FILTER (WHERE event_type = 'message') AS total_messages,
                       MAX(occurred_at) AS last_event_at
                FROM event
                GROUP BY broadcaster_id
            ),
            stream_stats AS (
                SELECT broadcaster_id,
                       COUNT(*) AS total_streams
                FROM stream
                GROUP BY broadcaster_id
            )
            SELECT u.user_id,
                   u.login AS user_login,
                   u.display_name AS user_name,
                   u.profile_image_url,
                   COALESCE(t.status, 'missing') AS token_status,
                   t.expires_at AS token_expires_at,
                   COALESCE(t.granted_scopes, ARRAY[]::TEXT[]) AS granted_scopes,
                   COALESCE(es.total_events, 0) AS total_events,
                   COALESCE(es.total_messages, 0) AS total_messages,
                   COALESCE(ss.total_streams, 0) AS total_streams,
                   es.last_event_at
            FROM users u
            LEFT JOIN broadcaster_oauth_token t ON t.broadcaster_id = u.user_id
            LEFT JOIN event_stats es ON es.broadcaster_id = u.user_id
            LEFT JOIN stream_stats ss ON ss.broadcaster_id = u.user_id
            WHERE u.is_broadcaster = TRUE
            ORDER BY es.last_event_at DESC NULLS LAST, LOWER(u.display_name), u.user_id
        """).fetchall()

    @transaction
    def messages(self, conn, keyword=None, broadcaster_id=None, chatter_id=None,
                 start_date=None, end_date=None, viewer_user_id=None, limit=30, offset=0):
        self._scope(conn, broadcaster_id, viewer_user_id, chatter_id)
        start, end = self._bounds(start_date, end_date)
        clauses, params = self._filters(broadcaster_id, chatter_id, start, end)
        keyword = (keyword or "").strip()
        if keyword:
            clauses.append("m.message ILIKE %s")
            params.append(literal_pattern(keyword))
        where = " AND ".join(clauses) or "TRUE"
        # A single statement gives totals, global-search channels and the page one MVCC snapshot.
        result = conn.execute("""
            WITH matched AS MATERIALIZED (
                SELECT """ + MESSAGE_FIELDS + MESSAGE_JOINS + " WHERE " + where + """
            ), page AS (
                SELECT * FROM matched ORDER BY occurred_at DESC, event_id DESC LIMIT %s OFFSET %s
            )
            SELECT COUNT(*) AS total,
                   COALESCE(array_agg(DISTINCT broadcaster_id), ARRAY[]::VARCHAR[]) AS channels,
                   COALESCE((SELECT jsonb_agg(to_jsonb(page) ORDER BY occurred_at DESC, event_id DESC)
                             FROM page), '[]'::jsonb) AS items
            FROM matched
        """, [viewer_user_id, *params, limit, offset]).fetchone()
        if keyword:
            get_mongo_db().search_logs.insert_one({
                "keyword": keyword, "keyword_norm": keyword.casefold(),
                "broadcaster_id": broadcaster_id, "result_broadcaster_ids": result["channels"],
                "viewer_user_id": viewer_user_id, "user_id": viewer_user_id,
                "result_count": result["total"], "searched_at": now(),
            })
        return {"total": result["total"], "items": result["items"]}

    @transaction
    def thread(self, conn, event_id, viewer_user_id=None):
        self._scope(conn, viewer_user_id=viewer_user_id)
        nodes = conn.execute(THREAD_SQL, (str(event_id), viewer_user_id)).fetchall()
        if not nodes:
            raise RepositoryError(404, "Message not found")
        root = nodes[0]["root_event_id"]
        get_mongo_db().thread_view_logs.insert_one({
            "root_event_id": root, "focal_event_id": str(event_id),
            "broadcaster_id": nodes[0]["broadcaster_id"],
            "viewer_user_id": viewer_user_id, "user_id": viewer_user_id, "viewed_at": now(),
        })
        return {"root_event_id": root, "focal_event_id": str(event_id), "nodes": nodes}

    @transaction
    def channel_events(self, conn, role="viewer", viewer_user_id=None, broadcaster_id=None,
                       user_id=None, event_type=None, query=None, start_date=None, end_date=None, limit=30, offset=0):
        broadcaster_id = broadcaster_id or None
        viewer_user_id = viewer_user_id or None
        user_id = user_id or None
        self._scope(conn, broadcaster_id, viewer_user_id, user_id)
        if role == "viewer" and not viewer_user_id:
            raise RepositoryError(422, "viewer_user_id is required for the viewer role")
        if role == "broadcaster" and not broadcaster_id:
            raise RepositoryError(422, "broadcaster_id is required for the broadcaster role")
        start, end = self._bounds(start_date, end_date)
        actor_filter = viewer_user_id if role == "viewer" else user_id
        clauses, params = self._filters(broadcaster_id, actor_filter, start, end)
        clauses.append("e.event_type <> 'message'")
        if event_type:
            clauses.append("e.event_type = %s")
            params.append(event_type)
        query = (query or "").strip()
        result = conn.execute("""
            WITH scoped AS (
        """ + EVENT_SELECT + " WHERE " + " AND ".join(clauses) + """
            ), matched AS MATERIALIZED (
                SELECT * FROM scoped WHERE user_name || ' ' || summary ILIKE %s
            ), page AS (
                SELECT * FROM matched ORDER BY occurred_at DESC, event_id DESC LIMIT %s OFFSET %s
            ), relations AS (
                SELECT DISTINCT user_id, broadcaster_id FROM matched WHERE user_id IS NOT NULL
            ), history AS (
                SELECT h.event_id, h.user_id, h.broadcaster_id, h.event_type, h.occurred_at
                FROM event h JOIN relations r
                  ON h.user_id = r.user_id AND h.broadcaster_id = r.broadcaster_id
                WHERE h.event_type = 'follow'
                UNION ALL
                SELECT
                    'fchg:' || f.sync_date::text || ':' || f.follower_user_id || ':' || f.change_type AS event_id,
                    f.follower_user_id AS user_id,
                    f.broadcaster_id,
                    CASE f.change_type
                        WHEN 'followed' THEN 'follow'
                        ELSE 'unfollow'
                    END AS event_type,
                    CASE f.change_type
                        WHEN 'followed' THEN COALESCE(f.followed_at, f.detected_at)
                        ELSE f.detected_at
                    END AS occurred_at
                FROM follower_daily_change f JOIN relations r
                  ON f.follower_user_id = r.user_id AND f.broadcaster_id = r.broadcaster_id
                WHERE f.change_type IN ('followed', 'unfollowed')
            )
            SELECT COUNT(*) AS total,
                COALESCE((SELECT jsonb_agg(to_jsonb(page) ORDER BY occurred_at DESC, event_id DESC)
                          FROM page), '[]'::jsonb) AS items,
                COALESCE((SELECT jsonb_agg(to_jsonb(history)) FROM history), '[]'::jsonb) AS follow_history,
                COUNT(*) FILTER (WHERE event_type = 'sub') AS total_subscriptions,
                COALESCE(SUM(bits), 0) AS total_bits,
                COALESCE(SUM(gift_total), 0) AS total_gifted_subs
            FROM matched
        """, [viewer_user_id, *params, literal_pattern(query), limit, offset]).fetchone()
        return {"total": result["total"], "items": result["items"], "statistics": {
            "follow_days": follow_days(result["follow_history"], now(), start, end),
            "sub_months_est": result["total_subscriptions"],
            **{key: result[key] for key in ("total_subscriptions", "total_bits", "total_gifted_subs")},
        }}

    @transaction
    def collections(self, conn, user_id, event_type="all", sort="collected_at"):
        self._user(conn, user_id)
        clauses = ["c.status = 'in_collection'"]
        params = [user_id]
        if event_type != "all":
            clauses.append("e.event_type = %s")
            params.append(event_type)
        ordering = {
            "collected_at": "c.collected_at DESC, e.event_id DESC",
            "occurred_at": "e.occurred_at DESC, e.event_id DESC",
            "broadcaster": "lower(b.display_name), e.event_id",
        }[sort]
        rows = conn.execute(EVENT_SELECT + " WHERE " + " AND ".join(clauses) +
                            " ORDER BY " + ordering, params).fetchall()
        return {"total": len(rows), "items": rows}

    @transaction
    def collect(self, conn, user_id, event_id, remove=False):
        self._user(conn, user_id)
        if not conn.execute("SELECT event_id FROM event WHERE event_id = %s FOR SHARE",
                            (str(event_id),)).fetchone():
            raise RepositoryError(404, "Event not found")
        return conn.execute("""
            INSERT INTO collects (user_id, event_id, status)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, event_id) DO UPDATE
            SET status = EXCLUDED.status,
                collected_at = CASE WHEN EXCLUDED.status = 'removed' THEN collects.collected_at
                                    ELSE EXCLUDED.collected_at END,
                updated_at = NOW()
            RETURNING user_id, event_id, status, collected_at
        """, (user_id, str(event_id), "removed" if remove else "in_collection")).fetchone()

    @staticmethod
    def _keyword_item(conn, item):
        start = datetime.combine(now().date(), time.min, UTC)
        result = conn.execute("""
            WITH matches AS MATERIALIZED (
                SELECT e.event_id, COALESCE(u.display_name, 'Deleted user') AS user_name,
                       m.message, e.occurred_at
                FROM message_event m JOIN event e USING (event_id)
                LEFT JOIN users u ON u.user_id = e.user_id
                WHERE (%s::text IS NULL OR e.broadcaster_id = %s) AND m.message ILIKE %s
            ), latest AS (
                SELECT * FROM matches ORDER BY occurred_at DESC, event_id DESC LIMIT 5
            )
            SELECT COUNT(*) AS total_matches,
                   COUNT(*) FILTER (WHERE occurred_at >= %s AND occurred_at < %s) AS today_matches,
                   COALESCE((SELECT jsonb_agg(to_jsonb(latest) ORDER BY occurred_at DESC, event_id DESC)
                             FROM latest), '[]'::jsonb) AS latest_matches,
                   (SELECT display_name FROM users WHERE user_id = %s) AS broadcaster_name
            FROM matches
        """, (item["broadcaster_id"], item["broadcaster_id"], literal_pattern(item["keyword"]),
              start, start + timedelta(days=1), item["broadcaster_id"])).fetchone()
        return {**item, **result}

    @transaction
    def keywords(self, conn, user_id):
        self._user(conn, user_id)
        items = [self._keyword_item(conn, row) for row in conn.execute(
            "SELECT * FROM tracked_keyword WHERE user_id = %s ORDER BY created_at, keyword_id",
            (user_id,),
        ).fetchall()]
        return {"items": items, "summary": {
            "tracked_keywords": len(items), "total_matches": sum(row["total_matches"] for row in items),
            "matches_today": sum(row["today_matches"] for row in items),
        }}

    @transaction
    def create_keyword(self, conn, user_id, keyword, broadcaster_id=None):
        self._scope(conn, broadcaster_id, user_id)
        with unique_conflict("Keyword already tracked in this scope"):
            item = conn.execute("""
                INSERT INTO tracked_keyword (keyword_id, user_id, broadcaster_id, keyword)
                VALUES (%s, %s, %s, %s) RETURNING *
            """, (f"kw_{uuid4().hex}", user_id, broadcaster_id, keyword.strip())).fetchone()
        return self._keyword_item(conn, item)

    @transaction
    def update_keyword(self, conn, keyword_id, user_id, status):
        self._user(conn, user_id)
        if status == "deleted":
            item = conn.execute(
                "DELETE FROM tracked_keyword WHERE keyword_id = %s AND user_id = %s RETURNING *",
                (str(keyword_id), user_id),
            ).fetchone()
        else:
            item = conn.execute("""
                UPDATE tracked_keyword SET status = %s
                WHERE keyword_id = %s AND user_id = %s RETURNING *
            """, (status, str(keyword_id), user_id)).fetchone()
        if not item:
            raise RepositoryError(404, "Keyword not found")
        item["status"] = status
        return self._keyword_item(conn, item)

    @staticmethod
    def _tag(conn, tag_id, lock=False):
        row = conn.execute("SELECT * FROM tag WHERE tag_id = %s" + (" FOR UPDATE" if lock else ""),
                           (str(tag_id),)).fetchone()
        if not row:
            raise RepositoryError(404, "Tag not found")
        return row

    @staticmethod
    def _stream(conn, stream_id):
        row = conn.execute("SELECT * FROM stream WHERE stream_id = %s", (str(stream_id),)).fetchone()
        if not row:
            raise RepositoryError(404, "Stream not found")
        return row

    @staticmethod
    def _stream_items(conn, where, params):
        return conn.execute("""
            SELECT s.stream_id, s.broadcaster_id, b.display_name AS broadcaster_name,
                   s.title, s.game_name AS stream_category, s.started_at, s.ended_at,
                   CASE WHEN s.ended_at IS NULL THEN 'live' ELSE 'recorded' END AS vod_status,
                   COALESCE(tags.items, '[]'::jsonb) AS tags, stats.*
            FROM stream s JOIN users b ON b.user_id = s.broadcaster_id
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(to_jsonb(t) ORDER BY t.tag_id) AS items
                FROM stream_tag st JOIN tag t USING (tag_id) WHERE st.stream_id = s.stream_id
            ) tags ON TRUE
            CROSS JOIN LATERAL (
                SELECT COUNT(*) FILTER (WHERE e.event_type = 'message') AS message_count,
                       COALESCE(SUM(c.bits), 0) AS cheer_bits,
                       COUNT(*) FILTER (WHERE e.event_type = 'follow') AS new_follows,
                       COUNT(*) FILTER (WHERE e.event_type = 'sub') AS new_subs
                FROM event e LEFT JOIN cheer_event c USING (event_id) WHERE e.stream_id = s.stream_id
            ) stats WHERE """ + where + " ORDER BY s.started_at DESC, s.stream_id", params).fetchall()

    @transaction
    def streams(self, conn, broadcaster_id, tag_id=None):
        self._user(conn, broadcaster_id, True)
        clauses, params = ["s.broadcaster_id = %s"], [broadcaster_id]
        if tag_id:
            if self._tag(conn, tag_id)["broadcaster_id"] != broadcaster_id:
                raise RepositoryError(400, "Tag belongs to a different broadcaster")
            clauses.append("EXISTS (SELECT 1 FROM stream_tag st WHERE st.stream_id = s.stream_id AND st.tag_id = %s)")
            params.append(str(tag_id))
        items = self._stream_items(conn, " AND ".join(clauses), params)
        return {"total": len(items), "items": items}

    @transaction
    def get_stream_broadcaster_id(self, conn, stream_id: str) -> str | None:
        row = conn.execute(
            "SELECT broadcaster_id FROM stream WHERE stream_id = %s",
            (str(stream_id),),
        ).fetchone()
        return str(row["broadcaster_id"]) if row else None

    @transaction
    def tags(self, conn, broadcaster_id):
        self._user(conn, broadcaster_id, True)
        items = conn.execute("SELECT * FROM tag WHERE broadcaster_id = %s ORDER BY tag_id",
                             (broadcaster_id,)).fetchall()
        return {"total": len(items), "items": items}

    @transaction
    def create_tag(self, conn, broadcaster_id, tag_name, description=""):
        self._user(conn, broadcaster_id, True)
        with unique_conflict("Tag name already exists for this broadcaster"):
            return conn.execute("""
                INSERT INTO tag (tag_id, broadcaster_id, tag_name, description)
                VALUES (%s, %s, %s, %s) RETURNING *
            """, (f"tag_{uuid4().hex}", broadcaster_id, tag_name, description)).fetchone()

    @transaction
    def update_tag(self, conn, tag_id, broadcaster_id, tag_name, description, expected_updated_at):
        self._user(conn, broadcaster_id, True)
        tag = self._tag(conn, tag_id, lock=True)
        if tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(404, "Tag not found for this broadcaster")
        if tag["updated_at"] != instant(expected_updated_at):
            raise RepositoryError(409, "Tag has been modified; reload before updating")
        with unique_conflict("Tag name already exists for this broadcaster"):
            return conn.execute("""
                UPDATE tag SET tag_name = %s, description = %s WHERE tag_id = %s RETURNING *
            """, (tag_name, description, str(tag_id))).fetchone()

    @transaction
    def delete_tag(self, conn, tag_id, broadcaster_id=None):
        tag = self._tag(conn, tag_id, lock=True)
        if broadcaster_id and tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(404, "Tag not found for this broadcaster")
        conn.execute("DELETE FROM tag WHERE tag_id = %s", (str(tag_id),))
        return {"ok": True, "tag_id": str(tag_id)}

    @transaction
    def assign_tag(self, conn, stream_id, broadcaster_id, tag_id, remove=False):
        self._user(conn, broadcaster_id, True)
        # All assignment paths lock the stream first, then the tag, preventing lock-order cycles.
        stream = conn.execute("SELECT broadcaster_id FROM stream WHERE stream_id = %s FOR UPDATE",
                              (str(stream_id),)).fetchone()
        if not stream:
            raise RepositoryError(404, "Stream not found")
        tag = conn.execute("SELECT broadcaster_id FROM tag WHERE tag_id = %s FOR SHARE",
                           (str(tag_id),)).fetchone()
        if not tag:
            raise RepositoryError(404, "Tag not found")
        if stream["broadcaster_id"] != broadcaster_id or tag["broadcaster_id"] != broadcaster_id:
            raise RepositoryError(400, "Stream and tag must belong to the same broadcaster")
        if remove:
            conn.execute("DELETE FROM stream_tag WHERE stream_id = %s AND tag_id = %s",
                         (str(stream_id), str(tag_id)))
        else:
            conn.execute("""
                INSERT INTO stream_tag (stream_id, tag_id, broadcaster_id) VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (str(stream_id), str(tag_id), broadcaster_id))
        return self._stream_items(conn, "s.stream_id = %s", (str(stream_id),))[0]

    def _period(self, conn, broadcaster_id, period):
        self._user(conn, broadcaster_id, True)
        as_of = now()
        days = int(period[:-1])
        start = datetime.combine(as_of.date() - timedelta(days=days - 1), time.min, UTC)
        return start, as_of, days

    @staticmethod
    def _metrics(conn, broadcaster_id, start, as_of, days):
        rows = conn.execute("""
            SELECT occurred_at >= %s AS current,
                   COUNT(*) FILTER (WHERE event_type <> 'message') AS total_events,
                   COUNT(*) FILTER (WHERE event_type = 'message') AS messages,
                   COUNT(*) FILTER (WHERE event_type = 'follow') AS followers,
                   COUNT(*) FILTER (WHERE event_type = 'sub') AS total_subscriptions
            FROM event WHERE broadcaster_id = %s AND occurred_at >= %s AND occurred_at <= %s
            GROUP BY 1
        """, (start, broadcaster_id, start - timedelta(days=days), as_of)).fetchall()
        counts = {row["current"]: row for row in rows}
        metrics = {}
        for field in ("total_events", "messages", "followers", "total_subscriptions"):
            current, previous = (counts.get(key, {}).get(field, 0) for key in (True, False))
            metrics[field] = {"value": current, "change_pct": round(
                (current - previous) * 100 / previous, 2
            ) if previous else (100.0 if current else 0.0)}
        return metrics

    @staticmethod
    def _activity(conn, broadcaster_id, start, as_of, days, messages=False):
        rows = conn.execute("""
            SELECT (occurred_at AT TIME ZONE 'UTC')::date AS date, COUNT(*) AS count
            FROM event WHERE broadcaster_id = %s AND occurred_at >= %s AND occurred_at <= %s
        """ + (" AND event_type = 'message'" if messages else " AND event_type <> 'message'") + " GROUP BY 1",
                            (broadcaster_id, start, as_of)).fetchall()
        counts = {row["date"]: row["count"] for row in rows}
        return [{"date": (start + timedelta(days=i)).date(),
                 "label": (start + timedelta(days=i)).strftime("%a"),
                 "count": counts.get((start + timedelta(days=i)).date(), 0)} for i in range(days)]

    @staticmethod
    def _followers(conn, broadcaster_id, period, start, as_of):
        rows = conn.execute("""
            SELECT
                'fchg:' || f.sync_date::text || ':' || f.follower_user_id || ':' || f.change_type AS event_id,
                f.follower_user_id AS user_id,
                COALESCE(u.display_name, f.follower_user_id) AS user_name,
                CASE f.change_type
                    WHEN 'followed' THEN COALESCE(f.followed_at, f.detected_at)
                    ELSE f.detected_at
                END AS occurred_at,
                f.change_type
            FROM follower_daily_change f
            LEFT JOIN users u ON u.user_id = f.follower_user_id
            WHERE f.broadcaster_id = %s
              AND f.sync_date >= %s::date
              AND f.sync_date <= %s::date
            ORDER BY f.sync_date DESC, f.detected_at DESC, f.follower_user_id DESC
        """, (broadcaster_id, start.date(), as_of.date())).fetchall()
        new = [row for row in rows if row["change_type"] == "followed"]
        lost = [row for row in rows if row["change_type"] == "unfollowed"]
        return {"broadcaster_id": broadcaster_id, "period": period,
                "new_followers": new, "lost_followers": lost, "net_change": len(new) - len(lost)}

    @staticmethod
    def _activity_by_type(conn, broadcaster_id, start, as_of, days):
        rows = conn.execute("""
            SELECT (occurred_at AT TIME ZONE 'UTC')::date AS date, event_type, COUNT(*) AS count
            FROM event WHERE broadcaster_id = %s AND occurred_at >= %s AND occurred_at <= %s
            GROUP BY 1, 2
        """, (broadcaster_id, start, as_of)).fetchall()
        counts = {(row["event_type"], row["date"]): row["count"] for row in rows}
        dates = [(start + timedelta(days=i)).date() for i in range(days)]
        labels = [(start + timedelta(days=i)).strftime("%a") for i in range(days)]
        return {
            kind: [{"date": day, "label": label, "count": counts.get((kind, day), 0)}
                   for day, label in zip(dates, labels)]
            for kind in ("message", "follow", "sub", "sub_end", "gifting_sub", "cheer")
        }

    @transaction
    def dashboard(self, conn, broadcaster_id, period="7d"):
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        start, as_of, days = self._period(conn, broadcaster_id, period)
        recent = conn.execute(EVENT_SELECT + """
            WHERE e.broadcaster_id = %s AND e.occurred_at >= %s AND e.occurred_at <= %s
              AND e.event_type <> 'message'
            ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT 10
        """, (None, broadcaster_id, start, as_of)).fetchall()
        by_type = self._activity_by_type(conn, broadcaster_id, start, as_of, days)
        non_message_kinds = ("follow", "sub", "sub_end", "gifting_sub", "cheer")
        event_activity = [
            {
                "date": by_type["follow"][i]["date"],
                "label": by_type["follow"][i]["label"],
                "count": sum(by_type[kind][i]["count"] for kind in non_message_kinds),
            }
            for i in range(days)
        ]
        return {"broadcaster_id": broadcaster_id, "period": period,
                "metrics": self._metrics(conn, broadcaster_id, start, as_of, days),
                "event_activity": event_activity,
                "event_activity_by_type": by_type,
                "recent_events": recent}

    @transaction
    def follower_changes(self, conn, broadcaster_id, period="7d"):
        start, as_of, _ = self._period(conn, broadcaster_id, period)
        return self._followers(conn, broadcaster_id, period, start, as_of)

    @transaction
    def overview(self, conn, broadcaster_id, period="7d"):
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        start, as_of, days = self._period(conn, broadcaster_id, period)
        distribution = conn.execute("""
            SELECT event_type, COUNT(*) AS count FROM event
            WHERE broadcaster_id = %s AND occurred_at >= %s AND occurred_at <= %s GROUP BY 1
        """, (broadcaster_id, start, as_of)).fetchall()
        counts = {row["event_type"]: row["count"] for row in distribution}
        activity = conn.execute("""
            SELECT (e.occurred_at AT TIME ZONE 'UTC')::date AS day,
                   CASE WHEN COUNT(*) FILTER (WHERE e.event_type = 'cheer') = COUNT(c.bits)
                        THEN COALESCE(SUM(c.bits), 0) END AS bits,
                   COUNT(*) FILTER (WHERE e.event_type = 'follow') AS follows
            FROM event e LEFT JOIN cheer_event c USING (event_id)
            WHERE e.broadcaster_id = %s AND e.occurred_at >= %s AND e.occurred_at <= %s
            GROUP BY 1
        """, (broadcaster_id, start - timedelta(days=days), as_of)).fetchall()
        activity_by_day = {row["day"]: row for row in activity}
        daily_follows, daily_bits = [], []
        for index in range(days):
            day = (start + timedelta(days=index)).date()
            point = {"date": day, "label": day.isoformat()}
            daily_follows.append({**point, "count": activity_by_day.get(day, {}).get("follows", 0)})
            daily_bits.append({**point, "bits": activity_by_day.get(day, {}).get("bits", 0)})

        def bits_total(rows):
            values = [row["bits"] for row in rows]
            return sum(values) if all(value is not None for value in values) else None

        current_bits = bits_total(daily_bits)
        previous_bits = bits_total([row for row in activity if row["day"] < start.date()])
        metrics = self._metrics(conn, broadcaster_id, start, as_of, days)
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
        tiers = conn.execute("""
            SELECT s.tier, COUNT(*) AS count
            FROM event e LEFT JOIN sub_event s USING (event_id)
            WHERE e.broadcaster_id = %s AND e.event_type = 'sub'
              AND e.occurred_at >= %s AND e.occurred_at <= %s GROUP BY 1
        """, (broadcaster_id, start, as_of)).fetchall()
        tier_counts = {row["tier"]: row["count"] for row in tiers}
        subscriptions = [{"tier": f"Tier {index}", "tier_code": code, "count": tier_counts.get(code, 0)}
                         for index, code in enumerate(("1000", "2000", "3000"), 1)]
        if None in tier_counts:
            subscriptions.append({"tier": "Unknown tier", "tier_code": None, "count": tier_counts[None]})
        gifts = conn.execute("""
            SELECT e.user_id, u.display_name AS user_name, g.is_anonymous, g.total
            FROM event e LEFT JOIN gifting_sub_event g USING (event_id)
            LEFT JOIN users u ON u.user_id = e.user_id
            WHERE e.broadcaster_id = %s AND e.event_type = 'gifting_sub'
              AND e.occurred_at >= %s AND e.occurred_at <= %s
        """, (broadcaster_id, start, as_of)).fetchall()
        quantities_known = all(gift["total"] is not None for gift in gifts)
        total_gifted = sum(gift["total"] for gift in gifts) if quantities_known else None
        gifters = {}
        for gift in gifts:
            if gift["user_id"] and gift["user_name"] and gift["is_anonymous"] is False and gift["total"] is not None:
                entry = gifters.setdefault(gift["user_id"], {"name": gift["user_name"], "total": 0})
                entry["total"] += gift["total"]
        top = sorted(gifters.items(), key=lambda item: (-item[1]["total"], item[0]))
        top_gifter = top[0][1] if top and quantities_known else None
        summaries = conn.execute("""
            SELECT (e.occurred_at AT TIME ZONE 'UTC')::date AS day,
                   COUNT(*) FILTER (WHERE event_type <> 'message') AS events, COALESCE(SUM(c.bits), 0) AS bits,
                   COUNT(*) FILTER (WHERE event_type = 'message') AS messages,
                   COUNT(*) FILTER (WHERE event_type = 'sub') AS subscriptions,
                   COUNT(*) FILTER (WHERE event_type = 'follow') AS follows
            FROM event e LEFT JOIN cheer_event c USING (event_id)
            WHERE e.broadcaster_id = %s AND e.occurred_at >= %s AND e.occurred_at <= %s GROUP BY 1
        """, (broadcaster_id, datetime.combine(as_of.date() - timedelta(days=1), time.min, UTC), as_of)).fetchall()
        by_day = {row["day"]: row for row in summaries}
        empty = dict.fromkeys(("events", "bits", "messages", "subscriptions", "follows"), 0)
        return {
            "broadcaster_id": broadcaster_id, "period": period,
            "metrics": metrics,
            "daily_messages": self._activity(conn, broadcaster_id, start, as_of, days, messages=True),
            "daily_follows": daily_follows, "daily_bits": daily_bits,
            "subscription_distribution": subscriptions,
            "gift_stats": {
                "total_gifted": total_gifted,
                "top_gifter": top_gifter["name"] if top_gifter else None,
                "top_gifter_count": top_gifter["total"] if top_gifter else None,
                "avg_gift_batch": round(total_gifted / len(gifts), 2) if gifts and quantities_known else None,
            },
            "event_distribution": [{"event_type": kind, "count": counts.get(kind, 0)}
                                   for kind in ("message", "follow", "sub", "gifting_sub", "cheer")],
            "today": by_day.get(as_of.date(), empty),
            "yesterday": by_day.get(as_of.date() - timedelta(days=1), empty),
            "follower_changes": self._followers(conn, broadcaster_id, period, start, as_of),
        }

    @transaction
    def interactions(self, conn, broadcaster_id):
        self._user(conn, broadcaster_id, True)
        mongo = get_mongo_db()
        searches = list(mongo.search_logs.aggregate([
            {"$match": {"$or": [
                {"broadcaster_id": broadcaster_id},
                {"broadcaster_id": None, "result_broadcaster_ids": broadcaster_id},
            ]}},
            {"$match": {"$expr": {"$eq": [{"$type": "$keyword"}, "string"]}}},
            {"$set": {"normalized": {"$ifNull": [
                "$keyword_norm", {"$toLower": {"$trim": {"input": "$keyword"}}},
            ]}}},
            {"$match": {"normalized": {"$ne": ""}}},
            {"$group": {"_id": "$normalized", "count": {"$sum": 1}}},
            {"$sort": {"count": -1, "_id": 1}}, {"$limit": 10},
            {"$project": {"_id": 0, "keyword": "$_id", "count": 1}},
        ]))
        threads = list(mongo.thread_view_logs.aggregate([
            {"$match": {"broadcaster_id": broadcaster_id}},
            {"$group": {"_id": "$root_event_id", "view_count": {"$sum": 1}}},
            {"$sort": {"view_count": -1, "_id": 1}}, {"$limit": 10},
        ]))
        roots = conn.execute("""
            SELECT m.event_id, m.message FROM message_event m JOIN event e USING (event_id)
            WHERE m.event_id = ANY(%s) AND e.broadcaster_id = %s
        """, ([item["_id"] for item in threads], broadcaster_id)).fetchall()
        texts = {row["event_id"]: row["message"] for row in roots}
        return {"broadcaster_id": broadcaster_id, "trending_searches": searches, "hot_threads": [
            {"root_event_id": row["_id"], "message": texts[row["_id"]], "view_count": row["view_count"]}
            for row in threads if row["_id"] in texts
        ]}

    @transaction
    def timeline(self, conn, stream_id, bucket_minutes=5):
        stream = self._stream(conn, stream_id)
        end = stream["ended_at"] or now()
        buckets = conn.execute("""
            WITH activity AS (
                SELECT date_bin(make_interval(mins => %s), e.occurred_at, %s) AS started_at,
                       COUNT(*) FILTER (WHERE e.event_type = 'message') AS message_count,
                       COUNT(*) FILTER (WHERE m.reply_to_event_id IS NOT NULL) AS reply_count,
                       COALESCE(SUM(c.bits), 0) AS cheer_bits,
                       COUNT(*) FILTER (WHERE e.event_type = 'sub') AS new_subs,
                       COUNT(*) FILTER (WHERE e.event_type = 'follow') AS new_follows
                FROM event e LEFT JOIN message_event m USING (event_id)
                LEFT JOIN cheer_event c USING (event_id)
                WHERE e.stream_id = %s AND e.occurred_at >= %s AND e.occurred_at <= %s GROUP BY 1
            )
            SELECT b.started_at, COALESCE(a.message_count, 0) AS message_count,
                   COALESCE(a.reply_count, 0) AS reply_count, COALESCE(a.cheer_bits, 0) AS cheer_bits,
                   COALESCE(a.new_subs, 0) AS new_subs, COALESCE(a.new_follows, 0) AS new_follows
            FROM generate_series(%s::timestamptz, %s::timestamptz, make_interval(mins => %s)) b(started_at)
            LEFT JOIN activity a USING (started_at) ORDER BY b.started_at
        """, (bucket_minutes, stream["started_at"], str(stream_id), stream["started_at"], end,
              stream["started_at"], end, bucket_minutes)).fetchall()
        scores = [row["message_count"] + row["reply_count"] + row["cheer_bits"] / 100
                  + row["new_subs"] * 3 + row["new_follows"] for row in buckets]
        peak = max(scores, default=0)
        for row, score in zip(buckets, scores):
            row["is_highlight"] = peak > 0 and score >= peak * .8
        return {"stream_id": str(stream_id), "bucket_minutes": bucket_minutes, "buckets": buckets,
                "highlights": [row for row in buckets if row["is_highlight"]]}

    @transaction
    def tag_performance(self, conn, broadcaster_id):
        self._user(conn, broadcaster_id, True)
        rows = conn.execute("""
            WITH per_stream AS MATERIALIZED (
                SELECT s.stream_id, s.game_name,
                       GREATEST(EXTRACT(EPOCH FROM (COALESCE(s.ended_at, %s) - s.started_at))/3600, 0) AS hours,
                       COUNT(*) FILTER (WHERE e.event_type = 'message') AS messages,
                       COUNT(*) FILTER (WHERE m.reply_to_event_id IS NOT NULL) AS replies,
                       COALESCE(SUM(c.bits), 0) AS bits,
                       COUNT(*) FILTER (WHERE e.event_type = 'sub') AS subs
                FROM stream s LEFT JOIN event e ON e.stream_id = s.stream_id
                LEFT JOIN message_event m USING (event_id) LEFT JOIN cheer_event c USING (event_id)
                WHERE s.broadcaster_id = %s GROUP BY s.stream_id
            ), groups AS (
                SELECT 'tag' AS kind, t.tag_id, t.tag_name, NULL::text AS stream_category, p.*
                FROM tag t LEFT JOIN stream_tag st USING (tag_id)
                LEFT JOIN per_stream p USING (stream_id) WHERE t.broadcaster_id = %s
                UNION ALL
                SELECT 'category', NULL, NULL, p.game_name, p.* FROM per_stream p
            )
            SELECT kind, tag_id, tag_name, stream_category, COUNT(stream_id) AS stream_count,
                   COALESCE(ROUND(SUM(messages)/NULLIF(SUM(hours), 0), 2), 0) AS messages_per_hour,
                   COALESCE(ROUND(SUM(replies)::numeric/NULLIF(SUM(messages), 0), 4), 0) AS reply_rate,
                   COALESCE(ROUND(AVG(bits), 2), 0) AS average_bits,
                   COALESCE(ROUND(AVG(subs), 2), 0) AS average_new_subs
            FROM groups GROUP BY kind, tag_id, tag_name, stream_category
            ORDER BY kind, tag_id, stream_category
        """, (now(), broadcaster_id, broadcaster_id)).fetchall()
        return {"broadcaster_id": broadcaster_id,
                "tags": [row for row in rows if row["kind"] == "tag"],
                "categories": [row for row in rows if row["kind"] == "category"]}

    @transaction
    def top_interactors(self, conn, broadcaster_id, period="30d"):
        start, as_of, _ = self._period(conn, broadcaster_id, period)
        rows = conn.execute("""
            WITH scoped AS MATERIALIZED (
                SELECT * FROM event WHERE broadcaster_id = %s AND occurred_at >= %s AND occurred_at <= %s
            ), activity AS (
                SELECT e.user_id, COUNT(*) FILTER (WHERE e.event_type = 'message') AS message_count,
                       COALESCE(SUM(c.bits), 0) AS bits, COALESCE(SUM(g.total), 0) AS gifted_subs
                FROM scoped e LEFT JOIN cheer_event c USING (event_id)
                LEFT JOIN gifting_sub_event g USING (event_id)
                WHERE e.user_id IS NOT NULL GROUP BY e.user_id
            ), replies AS (
                SELECT p.user_id, COUNT(*) AS replies_received FROM scoped e
                JOIN message_event m USING (event_id) JOIN event p ON p.event_id = m.reply_to_event_id
                WHERE p.user_id IS NOT NULL GROUP BY p.user_id
            ), totals AS (
                SELECT COALESCE(a.user_id, r.user_id) AS user_id,
                       COALESCE(a.message_count, 0) AS message_count, COALESCE(a.bits, 0) AS bits,
                       COALESCE(a.gifted_subs, 0) AS gifted_subs, COALESCE(r.replies_received, 0) AS replies_received
                FROM activity a FULL JOIN replies r USING (user_id)
            )
            SELECT t.*, u.display_name AS user_name,
                   message_count + replies_received * 2 + bits / 100 + gifted_subs * 5 AS score
            FROM totals t JOIN users u USING (user_id) ORDER BY score DESC, user_id
        """, (broadcaster_id, start, as_of)).fetchall()
        return {"broadcaster_id": broadcaster_id, "period": period, "items": rows}

    def _ingest(self, conn, notification_id, subscription_type, event):
        inserted = conn.execute("""
            INSERT INTO webhook_message (twitch_message_id, message_type, subscription_type)
            VALUES (%s, 'notification', %s)
            ON CONFLICT (twitch_message_id) DO NOTHING RETURNING twitch_message_id
        """, (notification_id, subscription_type)).fetchone()
        if not inserted:
            if subscription_type in STREAM_SUBSCRIPTIONS:
                stream_id = None
                if subscription_type == "stream.online":
                    raw_id = event.get("id")
                    if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) and str(raw_id).strip():
                        stream_id = str(raw_id).strip()
                return {"status": "accepted", "duplicate": True, "event_id": None, "stream_id": stream_id}
            # At READ COMMITTED this statement sees the competing transaction after the insert waits.
            existing = conn.execute("SELECT event_id FROM event WHERE twitch_message_id = %s",
                                    (notification_id,)).fetchone()
            if not existing:
                raise RepositoryError(409, "Notification has no associated event")
            return {"status": "accepted", "duplicate": True, "event_id": existing["event_id"], "stream_id": None}
        if subscription_type in STREAM_SUBSCRIPTIONS:
            broadcaster_id = event.get("broadcaster_user_id")
            if not isinstance(broadcaster_id, str):
                raise RepositoryError(404, "Broadcaster not found")
            broadcaster = self._user(conn, broadcaster_id, True)
            if subscription_type == "stream.online":
                raw_started = event.get("started_at")
                try:
                    started_at = instant(raw_started) if raw_started else now()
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
                    else f"{broadcaster['display_name']}'s Live Stream"
                )
                raw_game = event.get("game_name") or event.get("category_name")
                game_name = raw_game.strip() if isinstance(raw_game, str) and raw_game.strip() else "Just Chatting"
                conn.execute("""
                    INSERT INTO stream (stream_id, broadcaster_id, title, game_name, started_at)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (stream_id) DO NOTHING
                """, (stream_id, broadcaster_id, title, game_name, started_at))
                return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": stream_id}
            if subscription_type == "stream.offline":
                raw_ended = event.get("ended_at") or event.get("occurred_at")
                try:
                    ended_at = instant(raw_ended) if raw_ended else now()
                except (ValueError, TypeError, AttributeError):
                    raise RepositoryError(400, "Invalid event timestamp") from None
                open_stream = conn.execute("""
                    SELECT stream_id FROM stream
                    WHERE broadcaster_id = %s AND ended_at IS NULL
                    ORDER BY started_at DESC, stream_id DESC
                    LIMIT 1
                """, (broadcaster_id,)).fetchone()
                if not open_stream:
                    return {"status": "accepted", "duplicate": False, "event_id": None, "stream_id": None}
                conn.execute(
                    "UPDATE stream SET ended_at = GREATEST(started_at, %s) WHERE stream_id = %s",
                    (ended_at, open_stream["stream_id"]),
                )
                return {
                    "status": "accepted",
                    "duplicate": False,
                    "event_id": None,
                    "stream_id": open_stream["stream_id"],
                }
            raw_title = event.get("title")
            title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else None
            raw_game = event.get("category_name") or event.get("game_name")
            game_name = raw_game.strip() if isinstance(raw_game, str) and raw_game.strip() else None
            open_stream = conn.execute("""
                SELECT stream_id FROM stream
                WHERE broadcaster_id = %s AND ended_at IS NULL
                ORDER BY started_at DESC, stream_id DESC
                LIMIT 1
            """, (broadcaster_id,)).fetchone()
            if open_stream and (title is not None or game_name is not None):
                conn.execute("""
                    UPDATE stream
                    SET title = COALESCE(%s, title), game_name = COALESCE(%s, game_name)
                    WHERE stream_id = %s
                """, (title, game_name, open_stream["stream_id"]))
            return {
                "status": "accepted",
                "duplicate": False,
                "event_id": None,
                "stream_id": open_stream["stream_id"] if open_stream else None,
            }
        kind = KINDS.get(subscription_type)
        if not kind:
            raise RepositoryError(400, "Unsupported EventSub subscription type")
        broadcaster_id = event.get("broadcaster_user_id")
        if not isinstance(broadcaster_id, str):
            raise RepositoryError(404, "Broadcaster not found")
        self._user(conn, broadcaster_id, True)
        anonymous = event.get("is_anonymous", False)
        if not isinstance(anonymous, bool) or (anonymous and kind not in ("cheer", "gifting_sub")):
            raise RepositoryError(400, "Invalid anonymous event")
        prefix = "chatter_user" if kind == "message" else "user"
        user_id = None if anonymous else event.get(f"{prefix}_id")
        if not anonymous and (not isinstance(user_id, str) or not user_id.strip()):
            raise RepositoryError(400, "Event requires a user ID")
        timestamp = event.get("followed_at") or event.get("message_sent_at") or event.get("occurred_at")
        try:
            occurred = instant(timestamp) if timestamp else now()
        except (ValueError, TypeError, AttributeError):
            raise RepositoryError(400, "Invalid event timestamp") from None
        if user_id:
            login, name = event.get(f"{prefix}_login", user_id), event.get(f"{prefix}_name", user_id)
            if not isinstance(login, str) or not isinstance(name, str):
                raise RepositoryError(400, "Invalid user name or login")
            conn.execute("""
                INSERT INTO users (user_id, login, display_name) VALUES (%s, %s, %s)
                ON CONFLICT (user_id) DO NOTHING
            """, (user_id, login, name))
        stream = conn.execute("""
            SELECT stream_id FROM stream WHERE broadcaster_id = %s AND started_at <= %s
              AND (ended_at IS NULL OR ended_at >= %s) ORDER BY started_at DESC, stream_id LIMIT 1
        """, (broadcaster_id, occurred, occurred)).fetchone()
        event_id = f"ev_{uuid4().hex}"
        conn.execute("""
            INSERT INTO event (event_id, broadcaster_id, user_id, stream_id, event_type, occurred_at, twitch_message_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (event_id, broadcaster_id, user_id, stream["stream_id"] if stream else None,
              kind, occurred, notification_id))
        if kind == "message":
            message, message_id = event.get("message"), event.get("message_id")
            text = message.get("text") if isinstance(message, dict) else None
            if not isinstance(text, str) or not text.strip():
                raise RepositoryError(400, "Chat message requires message.text")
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
                parent = conn.execute("""
                    SELECT m.event_id, e.broadcaster_id FROM message_event m JOIN event e USING (event_id)
                    WHERE m.twitch_chat_message_id = %s
                       OR (m.twitch_chat_message_id IS NULL AND m.event_id = %s)
                    FOR SHARE OF e
                """, (parent_message, parent_message)).fetchone()
                if not parent:
                    raise RepositoryError(404, "Parent message not found")
                if parent["broadcaster_id"] != broadcaster_id:
                    raise RepositoryError(400, "Reply must belong to the same broadcaster")
                parent_id = parent["event_id"]
            color = event.get("color")
            if color is not None and not isinstance(color, str):
                raise RepositoryError(400, "Invalid chat color")
            conn.execute("""
                INSERT INTO message_event (event_id, message, color, reply_to_event_id, twitch_chat_message_id)
                VALUES (%s, %s, %s, %s, %s)
            """, (event_id, text, color, parent_id, message_id))
        elif kind == "follow":
            conn.execute("INSERT INTO follow_event (event_id, followed_at) VALUES (%s, %s)", (event_id, occurred))
        elif kind == "sub_end":
            self._tier(event)
            conn.execute("INSERT INTO sub_end_event (event_id, tier, ended_at) VALUES (%s, %s, %s)",
                         (event_id, event.get("tier", "1000"), occurred))
        elif kind == "sub":
            self._tier(event)
            if not isinstance(event.get("is_gift", False), bool):
                raise RepositoryError(400, "Invalid gift flag")
            conn.execute("""
                INSERT INTO sub_event (event_id, tier, is_gift, cumulative_months, streak_months, duration_months)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (event_id, event.get("tier", "1000"), event.get("is_gift", False),
                  event.get("cumulative_months", 1), event.get("streak_months"), event.get("duration_months", 1)))
        else:
            amount = event.get("bits" if kind == "cheer" else "total")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise RepositoryError(400, "Bits or gift total must be a positive integer")
            if kind == "cheer":
                text = event.get("message", "")
                if not isinstance(text, str):
                    raise RepositoryError(400, "Cheer message must be text")
                conn.execute("""
                    INSERT INTO cheer_event (event_id, bits, message, is_anonymous) VALUES (%s, %s, %s, %s)
                """, (event_id, amount, text, anonymous))
            else:
                self._tier(event)
                conn.execute("""
                    INSERT INTO gifting_sub_event (event_id, tier, total, cumulative_total, is_anonymous)
                    VALUES (%s, %s, %s, %s, %s)
                """, (event_id, event.get("tier", "1000"), amount, event.get("cumulative_total"), anonymous))
        return {"status": "accepted", "duplicate": False, "event_id": event_id, "stream_id": None}

    @staticmethod
    def _tier(event):
        if event.get("tier", "1000") not in ("1000", "2000", "3000"):
            raise RepositoryError(400, "Invalid subscription tier")

    @transaction
    def ingest(self, conn, notification_id, subscription_type, event):
        return self._ingest(conn, notification_id, subscription_type, event)
