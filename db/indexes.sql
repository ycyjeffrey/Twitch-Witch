-- Apply separately after the baseline EXPLAIN (ANALYZE, BUFFERS) measurements.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS idx_message_event_trgm
    ON message_event USING GIN (message gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_users_login_trgm
    ON users USING GIN (login gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_users_display_name_trgm
    ON users USING GIN (display_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_event_broadcaster_occurred
    ON event (broadcaster_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_event_broadcaster_type_occurred
    ON event (broadcaster_id, event_type, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_event_user_occurred
    ON event (user_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_event_stream_occurred
    ON event (stream_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_message_reply_to
    ON message_event (reply_to_event_id) WHERE reply_to_event_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_collects_user_status_time
    ON collects (user_id, status, collected_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_tag_broadcaster_lower_name
    ON tag (broadcaster_id, lower(tag_name));
CREATE INDEX IF NOT EXISTS idx_follower_sync_run_broadcaster_date
    ON follower_sync_run (broadcaster_id, sync_date DESC, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_follower_daily_change_lookup
    ON follower_daily_change (broadcaster_id, sync_date DESC, change_type);
CREATE INDEX IF NOT EXISTS idx_follower_daily_change_user
    ON follower_daily_change (follower_user_id, broadcaster_id, sync_date DESC);
