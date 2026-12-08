-- Named statements use psycopg %(name)s binding, never string interpolation.
-- Timestamps are UTC; all time windows are [start_date, end_date).
-- NULL optional filters mean "all". Use nonnegative offset and limit in 1..100.
-- Keyword matching is literal case-insensitive substring matching, not SQL wildcard input.

-- name: Q1
-- Message search. Parameters: keyword, broadcaster_id, chatter_id, start_date,
-- end_date, viewer_user_id, limit, offset. Empty pages carry no total row.
SELECT e.event_id, COALESCE(m.twitch_chat_message_id, e.event_id) AS message_id,
       e.user_id, u.display_name AS user_name,
       e.broadcaster_id, b.display_name AS broadcaster_name, m.message, m.color,
       m.reply_to_event_id, e.occurred_at,
       (m.reply_to_event_id IS NOT NULL OR EXISTS (
           SELECT 1 FROM message_event r WHERE r.reply_to_event_id = m.event_id
       )) AS has_thread,
       EXISTS (SELECT 1 FROM collects c WHERE c.event_id = e.event_id
               AND c.user_id = %(viewer_user_id)s AND c.status = 'in_collection') AS is_collected,
       COUNT(*) OVER () AS total
FROM event e
JOIN message_event m USING (event_id)
LEFT JOIN users u ON u.user_id = e.user_id
JOIN users b ON b.user_id = e.broadcaster_id
WHERE (%(broadcaster_id)s::TEXT IS NULL OR e.broadcaster_id = %(broadcaster_id)s)
  AND (%(chatter_id)s::TEXT IS NULL OR e.user_id = %(chatter_id)s)
  AND (%(start_date)s::TIMESTAMPTZ IS NULL OR e.occurred_at >= %(start_date)s)
  AND (%(end_date)s::TIMESTAMPTZ IS NULL OR e.occurred_at < %(end_date)s)
  AND (%(keyword)s::TEXT IS NULL OR m.message ILIKE
       '%%' || replace(replace(replace(%(keyword)s, E'\\', E'\\\\'), '%%', E'\\%%'), '_', E'\\_') || '%%')
ORDER BY e.occurred_at DESC, e.event_id
LIMIT %(limit)s OFFSET %(offset)s;

-- name: Q2
-- Full conversation: climb from any focal node, then expand all branches.
-- Parameters: event_id, viewer_user_id. Path guards terminate malformed cycles.
WITH RECURSIVE ancestors AS (
    SELECT m.event_id, m.reply_to_event_id, ARRAY[m.event_id]::VARCHAR[] AS path
    FROM message_event m WHERE m.event_id = %(event_id)s
    UNION ALL
    SELECT p.event_id, p.reply_to_event_id, a.path || p.event_id
    FROM ancestors a JOIN message_event p ON p.event_id = a.reply_to_event_id
    WHERE NOT p.event_id = ANY(a.path)
), root AS (
    SELECT event_id FROM ancestors ORDER BY cardinality(path) DESC LIMIT 1
), tree AS (
    SELECT m.event_id, m.reply_to_event_id, 0 AS depth, ARRAY[m.event_id]::VARCHAR[] AS path
    FROM message_event m JOIN root r USING (event_id)
    UNION ALL
    SELECT c.event_id, c.reply_to_event_id, t.depth + 1, t.path || c.event_id
    FROM tree t JOIN message_event c ON c.reply_to_event_id = t.event_id
    WHERE NOT c.event_id = ANY(t.path)
)
SELECT r.event_id AS root_event_id, %(event_id)s::TEXT AS focal_event_id,
       t.event_id, t.reply_to_event_id, t.depth, e.user_id, u.display_name AS user_name,
       e.broadcaster_id, b.display_name AS broadcaster_name, m.message, e.occurred_at,
       EXISTS (SELECT 1 FROM collects c WHERE c.event_id = e.event_id
               AND c.user_id = %(viewer_user_id)s AND c.status = 'in_collection') AS is_collected
FROM tree t JOIN event e USING (event_id) JOIN message_event m USING (event_id)
LEFT JOIN users u ON u.user_id = e.user_id
JOIN users b ON b.user_id = e.broadcaster_id CROSS JOIN root r
ORDER BY t.path;

-- name: Q3
-- Role-scoped support events; the caller must authorize the supplied identity.
-- Parameters: role, viewer_user_id, broadcaster_id, event_type, query,
-- start_date, end_date, limit, offset. Invalid roles fail closed.
WITH scoped AS (
    SELECT e.*, u.display_name AS user_name, b.display_name AS broadcaster_name,
           COALESCE(c.is_anonymous, g.is_anonymous, FALSE) AS is_anonymous,
           c.bits, c.message, COALESCE(s.tier, se.tier, g.tier) AS tier,
           g.total AS gift_total, s.cumulative_months,
           EXISTS (SELECT 1 FROM collects x WHERE x.event_id = e.event_id
                   AND x.user_id = %(viewer_user_id)s AND x.status = 'in_collection') AS is_collected
    FROM event e LEFT JOIN users u ON u.user_id = e.user_id
    JOIN users b ON b.user_id = e.broadcaster_id
    LEFT JOIN cheer_event c USING (event_id)
    LEFT JOIN gifting_sub_event g USING (event_id)
    LEFT JOIN sub_event s USING (event_id)
    LEFT JOIN sub_end_event se USING (event_id)
    WHERE e.event_type <> 'message'
      AND ((%(role)s = 'viewer' AND e.user_id = %(viewer_user_id)s)
           OR (%(role)s = 'broadcaster' AND e.broadcaster_id = %(broadcaster_id)s))
      AND (%(broadcaster_id)s::TEXT IS NULL OR e.broadcaster_id = %(broadcaster_id)s)
      AND (%(event_type)s::TEXT IS NULL OR e.event_type = %(event_type)s)
      AND (%(start_date)s::TIMESTAMPTZ IS NULL OR e.occurred_at >= %(start_date)s)
      AND (%(end_date)s::TIMESTAMPTZ IS NULL OR e.occurred_at < %(end_date)s)
      AND (%(query)s::TEXT IS NULL
           OR strpos(lower(COALESCE(u.display_name, '')), lower(%(query)s)) > 0
           OR strpos(lower(COALESCE(c.message, '')), lower(%(query)s)) > 0)
)
SELECT *, COUNT(*) OVER () AS total,
       COALESCE(SUM(bits) OVER (), 0) AS total_bits,
       COALESCE(SUM(gift_total) OVER (), 0) AS total_gifted_subs,
       COUNT(*) FILTER (WHERE event_type = 'sub') OVER () AS total_subscriptions,
       COALESCE(MAX(cumulative_months) OVER (), 0) AS sub_months_est
FROM scoped ORDER BY occurred_at DESC, event_id LIMIT %(limit)s OFFSET %(offset)s;

-- name: Q4
-- Active personal collections. Parameters: user_id, event_type (NULL or 'all'),
-- sort (collected_at|occurred_at|broadcaster), limit, offset.
SELECT e.*, b.display_name AS broadcaster_name, u.display_name AS user_name,
       m.message, ch.bits, g.total AS gift_total, COALESCE(s.tier, g.tier, se.tier) AS tier,
       c.collected_at, c.updated_at,
       (m.reply_to_event_id IS NOT NULL OR EXISTS (
           SELECT 1 FROM message_event r WHERE r.reply_to_event_id = e.event_id
       )) AS has_thread,
       COUNT(*) OVER () AS total
FROM collects c JOIN event e USING (event_id)
JOIN users b ON b.user_id = e.broadcaster_id LEFT JOIN users u ON u.user_id = e.user_id
LEFT JOIN message_event m USING (event_id) LEFT JOIN cheer_event ch USING (event_id)
LEFT JOIN gifting_sub_event g USING (event_id) LEFT JOIN sub_event s USING (event_id)
LEFT JOIN sub_end_event se USING (event_id)
WHERE c.user_id = %(user_id)s AND c.status = 'in_collection'
  AND (%(event_type)s::TEXT IS NULL OR %(event_type)s = 'all' OR e.event_type = %(event_type)s)
ORDER BY CASE WHEN %(sort)s = 'broadcaster' THEN b.display_name END,
         CASE WHEN %(sort)s = 'occurred_at' THEN e.occurred_at END DESC,
         c.collected_at DESC, e.event_id
LIMIT %(limit)s OFFSET %(offset)s;

-- name: Q5
-- Scoped keyword counts, including zero matches and paused keyword history.
-- Parameters: user_id, today_start (UTC midnight), today_end (next UTC midnight).
SELECT k.*, b.display_name AS broadcaster_name,
       matches.total_matches, matches.today_matches,
       COALESCE(latest.items, '[]'::JSONB) AS latest_matches
FROM tracked_keyword k LEFT JOIN users b ON b.user_id = k.broadcaster_id
CROSS JOIN LATERAL (
    SELECT COUNT(*) AS total_matches,
           COUNT(*) FILTER (WHERE e.occurred_at >= %(today_start)s
                            AND e.occurred_at < %(today_end)s) AS today_matches
    FROM message_event m JOIN event e USING (event_id)
    WHERE (k.broadcaster_id IS NULL OR e.broadcaster_id = k.broadcaster_id)
      AND m.message ILIKE '%%' ||
          replace(replace(replace(k.keyword, E'\\', E'\\\\'), '%%', E'\\%%'), '_', E'\\_') || '%%'
) matches
LEFT JOIN LATERAL (
    SELECT jsonb_agg(to_jsonb(recent) ORDER BY recent.occurred_at DESC, recent.event_id) AS items
    FROM (
        SELECT e.event_id, u.display_name AS user_name, m.message, e.occurred_at
        FROM message_event m JOIN event e USING (event_id)
        LEFT JOIN users u ON u.user_id = e.user_id
        WHERE (k.broadcaster_id IS NULL OR e.broadcaster_id = k.broadcaster_id)
          AND m.message ILIKE '%%' ||
              replace(replace(replace(k.keyword, E'\\', E'\\\\'), '%%', E'\\%%'), '_', E'\\_') || '%%'
        ORDER BY e.occurred_at DESC, e.event_id LIMIT 5
    ) recent
) latest ON TRUE
WHERE k.user_id = %(user_id)s ORDER BY k.created_at, k.keyword_id;

-- name: Q6
-- Channel dashboard/overview. Parameters: broadcaster_id, start_date, end_date
-- (UTC midnights; end > start). Missing dates are zero-filled, not evidence of coverage.
WITH current_events AS (
    SELECT e.*, c.bits FROM event e LEFT JOIN cheer_event c USING (event_id)
    WHERE e.broadcaster_id = %(broadcaster_id)s
      AND e.occurred_at >= %(start_date)s AND e.occurred_at < %(end_date)s
), current_follower_changes AS (
    SELECT fdc.broadcaster_id, fdc.sync_date, fdc.follower_user_id,
           fdc.change_type, fdc.followed_at, fdc.detected_at
    FROM follower_daily_change fdc
    WHERE fdc.broadcaster_id = %(broadcaster_id)s
      AND fdc.sync_date >= (%(start_date)s::TIMESTAMPTZ AT TIME ZONE 'UTC')::DATE
      AND fdc.sync_date < (%(end_date)s::TIMESTAMPTZ AT TIME ZONE 'UTC')::DATE
), totals AS (
    SELECT COUNT(*) AS total_events,
           COUNT(*) FILTER (WHERE event_type = 'message') AS messages,
           COUNT(*) FILTER (WHERE event_type = 'follow') AS new_follows,
           (SELECT COUNT(*) FROM current_follower_changes WHERE change_type = 'unfollowed') AS unfollows,
           COUNT(*) FILTER (WHERE event_type = 'sub') AS total_subscriptions,
           COALESCE(SUM(bits), 0) AS total_bits
    FROM current_events
), previous AS (
    SELECT COUNT(*) AS total_events FROM event
    WHERE broadcaster_id = %(broadcaster_id)s AND occurred_at < %(start_date)s
      AND occurred_at >= %(start_date)s::TIMESTAMPTZ -
          (%(end_date)s::TIMESTAMPTZ - %(start_date)s::TIMESTAMPTZ)
), daily AS (
    SELECT d.day::DATE AS date, COUNT(e.event_id) AS count,
           COUNT(e.event_id) FILTER (WHERE e.event_type = 'message') AS messages
    FROM generate_series(%(start_date)s::TIMESTAMPTZ AT TIME ZONE 'UTC',
                         %(end_date)s::TIMESTAMPTZ AT TIME ZONE 'UTC' - INTERVAL '1 day',
                         INTERVAL '1 day') d(day)
    LEFT JOIN current_events e ON (e.occurred_at AT TIME ZONE 'UTC')::DATE = d.day::DATE
    GROUP BY d.day
), distribution AS (
    SELECT event_type, COUNT(*) AS count FROM current_events GROUP BY event_type
)
SELECT t.*, t.new_follows - t.unfollows AS net_follows,
       p.total_events AS previous_total_events,
       ROUND(100.0 * (t.total_events - p.total_events) / NULLIF(p.total_events, 0), 2) AS change_pct,
       COALESCE((SELECT jsonb_agg(to_jsonb(daily) ORDER BY date) FROM daily), '[]'::JSONB) AS event_activity,
       COALESCE((SELECT jsonb_agg(to_jsonb(distribution) ORDER BY event_type)
                 FROM distribution), '[]'::JSONB) AS event_distribution,
       COALESCE((SELECT jsonb_agg(jsonb_build_object(
           'broadcaster_id', broadcaster_id, 'sync_date', sync_date,
           'user_id', follower_user_id, 'change_type', change_type,
           'followed_at', followed_at, 'detected_at', detected_at)
           ORDER BY sync_date, detected_at, follower_user_id, change_type)
           FROM current_follower_changes), '[]'::JSONB) AS follower_changes
FROM totals t CROSS JOIN previous p;

-- name: Q7
-- Stream highlight buckets. Parameters: stream_id, bucket_minutes (positive), as_of.
WITH bounds AS (
    SELECT *, make_interval(mins => %(bucket_minutes)s) AS stride,
           LEAST(COALESCE(ended_at, %(as_of)s), %(as_of)s::TIMESTAMPTZ) AS stop
    FROM stream WHERE stream_id = %(stream_id)s
), buckets AS (
    SELECT x.bucket_start, b.stride FROM bounds b
    CROSS JOIN LATERAL generate_series(b.started_at, b.stop - INTERVAL '1 microsecond',
                                      b.stride) x(bucket_start)
), activity AS (
    SELECT date_bin(b.stride, e.occurred_at, b.started_at) AS bucket_start,
           COUNT(*) FILTER (WHERE e.event_type = 'message') AS message_count,
           COUNT(*) FILTER (WHERE m.reply_to_event_id IS NOT NULL) AS reply_count,
           COALESCE(SUM(c.bits), 0) AS cheer_bits,
           COUNT(*) FILTER (WHERE e.event_type = 'follow') AS new_follows,
           COUNT(*) FILTER (WHERE e.event_type = 'sub') AS new_subs
    FROM bounds b JOIN event e ON e.stream_id = b.stream_id
    LEFT JOIN message_event m USING (event_id) LEFT JOIN cheer_event c USING (event_id)
    WHERE e.occurred_at >= b.started_at AND e.occurred_at < b.stop
    GROUP BY 1
), filled AS (
    SELECT b.bucket_start, COALESCE(a.message_count, 0) AS message_count,
           COALESCE(a.reply_count, 0) AS reply_count, COALESCE(a.cheer_bits, 0) AS cheer_bits,
           COALESCE(a.new_follows, 0) AS new_follows, COALESCE(a.new_subs, 0) AS new_subs
    FROM buckets b LEFT JOIN activity a USING (bucket_start)
)
SELECT *, (message_count > 0 AND message_count >= 2 * AVG(message_count) OVER ())
          OR (cheer_bits > 0 AND cheer_bits >= 2 * AVG(cheer_bits) OVER ()) AS is_highlight
FROM filled ORDER BY bucket_start;

-- name: Q8
-- Tag/category performance, pre-aggregated per stream to prevent join fan-out.
-- Parameters: broadcaster_id, as_of. A multiply-tagged stream contributes to each tag.
WITH per_stream AS (
    SELECT s.stream_id, s.game_name,
           GREATEST(EXTRACT(EPOCH FROM (LEAST(COALESCE(s.ended_at, %(as_of)s),
                    %(as_of)s::TIMESTAMPTZ) - s.started_at)) / 3600.0, 0) AS hours,
           COUNT(*) FILTER (WHERE e.event_type = 'message') AS messages,
           COUNT(*) FILTER (WHERE m.reply_to_event_id IS NOT NULL) AS replies,
           COALESCE(SUM(c.bits), 0) AS bits,
           COUNT(*) FILTER (WHERE e.event_type = 'sub') AS new_subs
    FROM stream s LEFT JOIN event e ON e.stream_id = s.stream_id
        AND e.occurred_at >= s.started_at
        AND e.occurred_at < LEAST(COALESCE(s.ended_at, %(as_of)s), %(as_of)s::TIMESTAMPTZ)
    LEFT JOIN message_event m USING (event_id) LEFT JOIN cheer_event c USING (event_id)
    WHERE s.broadcaster_id = %(broadcaster_id)s AND s.started_at < %(as_of)s
    GROUP BY s.stream_id
)
SELECT t.tag_id, t.tag_name, p.game_name, COUNT(*) AS stream_count,
       SUM(p.messages) AS message_count, SUM(p.bits) AS total_bits,
       ROUND(SUM(p.messages) / NULLIF(SUM(p.hours), 0), 2) AS messages_per_hour,
       ROUND(SUM(p.replies)::NUMERIC / NULLIF(SUM(p.messages), 0), 4) AS reply_rate,
       ROUND(AVG(p.bits), 2) AS avg_bits, ROUND(AVG(p.new_subs), 2) AS avg_new_subs
FROM per_stream p LEFT JOIN stream_tag st USING (stream_id) LEFT JOIN tag t USING (tag_id)
GROUP BY t.tag_id, t.tag_name, p.game_name ORDER BY t.tag_id NULLS LAST, p.game_name;

-- name: Q9
-- Core interactors. Parameters: broadcaster_id, start_date, end_date, limit.
-- Score = messages + 2*received_replies + bits/100 + 5*gifted_subs.
WITH scoped AS (
    SELECT * FROM event WHERE broadcaster_id = %(broadcaster_id)s
      AND occurred_at >= %(start_date)s AND occurred_at < %(end_date)s
), activity AS (
    SELECT e.user_id, COUNT(*) FILTER (WHERE e.event_type = 'message') AS message_count,
           COALESCE(SUM(c.bits), 0) AS total_bits, COALESCE(SUM(g.total), 0) AS gifted_subs
    FROM scoped e LEFT JOIN cheer_event c USING (event_id)
    LEFT JOIN gifting_sub_event g USING (event_id)
    WHERE e.user_id IS NOT NULL GROUP BY e.user_id
), replies AS (
    SELECT parent.user_id, COUNT(*) AS received_replies
    FROM scoped child JOIN message_event m ON m.event_id = child.event_id
    JOIN event parent ON parent.event_id = m.reply_to_event_id
    WHERE parent.user_id IS NOT NULL GROUP BY parent.user_id
), scores AS (
    SELECT COALESCE(a.user_id, r.user_id) AS user_id,
           COALESCE(a.message_count, 0) AS message_count,
           COALESCE(r.received_replies, 0) AS received_replies,
           COALESCE(a.total_bits, 0) AS total_bits, COALESCE(a.gifted_subs, 0) AS gifted_subs
    FROM activity a FULL JOIN replies r USING (user_id)
)
SELECT s.*, u.display_name AS user_name,
       s.message_count + 2*s.received_replies + s.total_bits/100.0 + 5*s.gifted_subs AS score
FROM scores s JOIN users u USING (user_id)
ORDER BY score DESC, s.user_id LIMIT %(limit)s;

-- name: collect_add
-- Q4 write companion: execute in a transaction. ON CONFLICT acquires the row lock,
-- including the first-insert race that SELECT FOR UPDATE alone cannot protect.
INSERT INTO collects (user_id, event_id) VALUES (%(user_id)s, %(event_id)s)
ON CONFLICT (user_id, event_id) DO UPDATE
SET status = 'in_collection', collected_at = clock_timestamp()
RETURNING *;

-- name: collect_remove
UPDATE collects SET status = 'removed'
WHERE user_id = %(user_id)s AND event_id = %(event_id)s
RETURNING *;

-- name: tag_update
-- Optimistic concurrency: zero returned rows means stale version or wrong owner.
UPDATE tag SET tag_name = %(tag_name)s, description = %(description)s
WHERE tag_id = %(tag_id)s AND broadcaster_id = %(broadcaster_id)s
  AND updated_at = %(expected_updated_at)s
RETURNING *;
