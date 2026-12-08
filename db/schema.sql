-- PostgreSQL 16. Apply once to an empty database, in a transaction.
-- Performance indexes live in indexes.sql; integrity indexes belong here.
CREATE TABLE users (
    user_id VARCHAR(64) PRIMARY KEY,
    login VARCHAR(64) NOT NULL UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    profile_image_url TEXT,
    broadcaster_type VARCHAR(32) NOT NULL DEFAULT '',
    is_broadcaster BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE webhook_message (
    twitch_message_id VARCHAR(128) PRIMARY KEY,
    message_type VARCHAR(64) NOT NULL,
    subscription_type VARCHAR(64) NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    payload_hash VARCHAR(128)
);

CREATE TABLE stream (
    stream_id VARCHAR(64) PRIMARY KEY,
    broadcaster_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    game_name VARCHAR(128) NOT NULL DEFAULT 'Just Chatting',
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    CHECK (ended_at IS NULL OR ended_at >= started_at),
    UNIQUE (stream_id, broadcaster_id)
);

CREATE TABLE tag (
    tag_id VARCHAR(64) PRIMARY KEY,
    broadcaster_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    tag_name VARCHAR(64) NOT NULL CHECK (btrim(tag_name) <> ''),
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (broadcaster_id, tag_name),
    UNIQUE (tag_id, broadcaster_id)
);

CREATE TABLE stream_tag (
    stream_id VARCHAR(64) NOT NULL,
    tag_id VARCHAR(64) NOT NULL,
    broadcaster_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (stream_id, tag_id),
    FOREIGN KEY (stream_id, broadcaster_id)
        REFERENCES stream(stream_id, broadcaster_id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id, broadcaster_id)
        REFERENCES tag(tag_id, broadcaster_id) ON DELETE CASCADE
);

CREATE TABLE event (
    event_id VARCHAR(64) PRIMARY KEY,
    broadcaster_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    user_id VARCHAR(64) REFERENCES users(user_id) ON DELETE SET NULL,
    stream_id VARCHAR(64) REFERENCES stream(stream_id) ON DELETE SET NULL,
    event_type VARCHAR(32) NOT NULL CHECK (
        event_type IN ('message', 'follow', 'sub', 'sub_end', 'gifting_sub', 'cheer')
    ),
    occurred_at TIMESTAMPTZ NOT NULL,
    twitch_message_id VARCHAR(128) UNIQUE
        REFERENCES webhook_message(twitch_message_id) ON DELETE SET NULL
);

CREATE TABLE message_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    twitch_chat_message_id VARCHAR(128) UNIQUE,
    message TEXT NOT NULL CHECK (btrim(message) <> ''),
    color VARCHAR(16),
    reply_to_event_id VARCHAR(64) REFERENCES message_event(event_id) ON DELETE SET NULL,
    CHECK (reply_to_event_id IS NULL OR reply_to_event_id <> event_id)
);

CREATE TABLE follow_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    followed_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE sub_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    tier VARCHAR(8) NOT NULL CHECK (tier IN ('1000', '2000', '3000')),
    is_gift BOOLEAN NOT NULL DEFAULT FALSE,
    cumulative_months INT NOT NULL DEFAULT 1 CHECK (cumulative_months >= 1),
    streak_months INT CHECK (streak_months IS NULL OR streak_months >= 0),
    duration_months INT NOT NULL DEFAULT 1 CHECK (duration_months >= 1)
);

CREATE TABLE sub_end_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    tier VARCHAR(8) NOT NULL CHECK (tier IN ('1000', '2000', '3000')),
    ended_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE gifting_sub_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    tier VARCHAR(8) NOT NULL CHECK (tier IN ('1000', '2000', '3000')),
    total INT NOT NULL CHECK (total > 0),
    cumulative_total INT CHECK (cumulative_total IS NULL OR cumulative_total >= total),
    is_anonymous BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE cheer_event (
    event_id VARCHAR(64) PRIMARY KEY REFERENCES event(event_id) ON DELETE CASCADE,
    bits INT NOT NULL CHECK (bits > 0),
    message TEXT NOT NULL DEFAULT '',
    is_anonymous BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE collects (
    user_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    event_id VARCHAR(64) NOT NULL REFERENCES event(event_id) ON DELETE CASCADE,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status VARCHAR(20) NOT NULL DEFAULT 'in_collection'
        CHECK (status IN ('in_collection', 'removed')),
    PRIMARY KEY (user_id, event_id)
);

CREATE TABLE tracked_keyword (
    keyword_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    broadcaster_id VARCHAR(64) REFERENCES users(user_id) ON DELETE CASCADE,
    keyword VARCHAR(100) NOT NULL CHECK (btrim(keyword) <> ''),
    status VARCHAR(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_tracked_keyword_scope
    ON tracked_keyword (user_id, COALESCE(broadcaster_id, ''), lower(keyword));

CREATE TABLE broadcaster_oauth_token (
    broadcaster_id VARCHAR(64) PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    access_token_enc TEXT NOT NULL,
    refresh_token_enc TEXT NOT NULL,
    granted_scopes TEXT[] NOT NULL DEFAULT '{}',
    expires_at TIMESTAMPTZ NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked', 'refresh_failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE follower_sync_run (
    run_id VARCHAR(64) PRIMARY KEY,
    broadcaster_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    sync_date DATE NOT NULL,
    is_baseline BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(16) NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    follower_count INT NOT NULL DEFAULT 0 CHECK (follower_count >= 0),
    gained_count INT NOT NULL DEFAULT 0 CHECK (gained_count >= 0),
    lost_count INT NOT NULL DEFAULT 0 CHECK (lost_count >= 0),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    error_message TEXT
);

CREATE TABLE follower_daily_change (
    broadcaster_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    sync_date DATE NOT NULL,
    follower_user_id VARCHAR(64) NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    change_type VARCHAR(16) NOT NULL CHECK (change_type IN ('followed', 'unfollowed')),
    followed_at TIMESTAMPTZ,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (broadcaster_id, sync_date, follower_user_id, change_type)
);

CREATE FUNCTION check_event_subtype() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    parent event%ROWTYPE;
    anonymous BOOLEAN;
BEGIN
    SELECT * INTO parent FROM event WHERE event_id = NEW.event_id FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Missing parent event %', NEW.event_id USING ERRCODE = '23503';
    END IF;
    IF parent.event_type <> TG_ARGV[0] THEN
        RAISE EXCEPTION 'Subtype % does not match event type %', TG_TABLE_NAME, parent.event_type
            USING ERRCODE = '23514';
    END IF;
    IF TG_ARGV[0] IN ('cheer', 'gifting_sub') THEN
        anonymous := (to_jsonb(NEW)->>'is_anonymous')::BOOLEAN;
        IF anonymous IS DISTINCT FROM (parent.user_id IS NULL) THEN
            RAISE EXCEPTION 'Anonymous flag and event user must agree'
                USING ERRCODE = '23514';
        END IF;
    ELSIF parent.user_id IS NULL THEN
        -- FK cleanup must still detach replies authored by subsequently deleted users.
        IF TG_OP = 'UPDATE' AND TG_ARGV[0] = 'message'
           AND to_jsonb(NEW)->>'reply_to_event_id' IS NULL
           AND to_jsonb(OLD)->>'reply_to_event_id' IS NOT NULL
           AND (to_jsonb(NEW) - 'reply_to_event_id') = (to_jsonb(OLD) - 'reply_to_event_id')
           AND NOT EXISTS (
               SELECT 1 FROM message_event
               WHERE event_id = to_jsonb(OLD)->>'reply_to_event_id'
           ) THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Non-anonymous subtype requires event.user_id'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER check_message_subtype BEFORE INSERT OR UPDATE ON message_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('message');
CREATE TRIGGER check_follow_subtype BEFORE INSERT OR UPDATE ON follow_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('follow');
CREATE TRIGGER check_sub_subtype BEFORE INSERT OR UPDATE ON sub_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('sub');
CREATE TRIGGER check_sub_end_subtype BEFORE INSERT OR UPDATE ON sub_end_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('sub_end');
CREATE TRIGGER check_gifting_sub_subtype BEFORE INSERT OR UPDATE ON gifting_sub_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('gifting_sub');
CREATE TRIGGER check_cheer_subtype BEFORE INSERT OR UPDATE ON cheer_event
    FOR EACH ROW EXECUTE FUNCTION check_event_subtype('cheer');

CREATE FUNCTION check_reply_broadcaster() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    source_channel VARCHAR(64);
    parent_channel VARCHAR(64);
BEGIN
    IF NEW.reply_to_event_id IS NOT NULL THEN
        SELECT broadcaster_id INTO source_channel FROM event WHERE event_id = NEW.event_id;
        SELECT e.broadcaster_id INTO parent_channel
        FROM message_event m JOIN event e USING (event_id)
        WHERE m.event_id = NEW.reply_to_event_id FOR SHARE OF e;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Reply target must be an existing message'
                USING ERRCODE = '23503';
        END IF;
        IF source_channel <> parent_channel THEN
            RAISE EXCEPTION 'A reply must belong to the same broadcaster'
                USING ERRCODE = '23514';
        END IF;
        IF EXISTS (
            WITH RECURSIVE ancestors AS (
                SELECT m.event_id, m.reply_to_event_id, ARRAY[m.event_id]::VARCHAR[] AS path
                FROM message_event m WHERE m.event_id = NEW.reply_to_event_id
                UNION ALL
                SELECT m.event_id, m.reply_to_event_id, a.path || m.event_id
                FROM ancestors a JOIN message_event m ON m.event_id = a.reply_to_event_id
                WHERE NOT m.event_id = ANY(a.path)
            )
            SELECT 1 FROM ancestors WHERE event_id = NEW.event_id
        ) THEN
            RAISE EXCEPTION 'Reply relationships cannot contain a cycle'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER check_message_reply BEFORE INSERT OR UPDATE ON message_event
    FOR EACH ROW EXECUTE FUNCTION check_reply_broadcaster();

-- A transaction may insert the supertype before its subtype, but not commit an orphan.
CREATE FUNCTION require_event_subtype() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    target_id VARCHAR(64);
    kind VARCHAR(32);
    present BOOLEAN;
BEGIN
    target_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.event_id ELSE NEW.event_id END;
    SELECT event_type INTO kind FROM event WHERE event_id = target_id;
    IF FOUND THEN
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I WHERE event_id = $1)', kind || '_event')
            INTO present USING target_id;
        IF NOT present THEN
            RAISE EXCEPTION 'Event % requires a % subtype', target_id, kind
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER require_event_subtype
    AFTER INSERT OR UPDATE ON event DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_event_subtype();

DO $$
DECLARE
    kind TEXT;
BEGIN
    FOREACH kind IN ARRAY ARRAY['message', 'follow', 'sub', 'sub_end', 'gifting_sub', 'cheer']
    LOOP
        EXECUTE format(
            'CREATE CONSTRAINT TRIGGER retain_event_subtype AFTER DELETE ON %I
             DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_event_subtype()',
            kind || '_event'
        );
    END LOOP;
END;
$$;

-- Historical identity is immutable; nullable FK cleanup remains allowed on user deletion.
CREATE FUNCTION protect_event_identity() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_id <> OLD.event_id OR NEW.event_type <> OLD.event_type
       OR NEW.broadcaster_id <> OLD.broadcaster_id THEN
        RAISE EXCEPTION 'Event identity, subtype, and broadcaster are immutable'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.user_id IS DISTINCT FROM OLD.user_id
       AND NOT (NEW.user_id IS NULL AND NOT EXISTS (
           SELECT 1 FROM users WHERE user_id = OLD.user_id
       )) THEN
        RAISE EXCEPTION 'Event actor is immutable except for deleted-user FK cleanup'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_event_identity BEFORE UPDATE ON event
    FOR EACH ROW EXECUTE FUNCTION protect_event_identity();

CREATE FUNCTION protect_subtype_identity() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event_id <> OLD.event_id THEN
        RAISE EXCEPTION 'Subtype event_id is immutable' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

DO $$
DECLARE
    kind TEXT;
BEGIN
    FOREACH kind IN ARRAY ARRAY['message', 'follow', 'sub', 'sub_end', 'gifting_sub', 'cheer']
    LOOP
        EXECUTE format(
            'CREATE TRIGGER protect_subtype_identity BEFORE UPDATE ON %I
             FOR EACH ROW EXECUTE FUNCTION protect_subtype_identity()', kind || '_event'
        );
    END LOOP;
END;
$$;

CREATE FUNCTION touch_updated_at() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END;
$$;

CREATE TRIGGER touch_users BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER touch_tag BEFORE UPDATE ON tag
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER touch_collects BEFORE UPDATE ON collects
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER touch_broadcaster_oauth_token BEFORE UPDATE ON broadcaster_oauth_token
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
