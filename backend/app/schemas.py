"""Shared HTTP schemas, with string mock IDs and numeric database IDs supported."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

EntityId = str | int
Period = Literal["7d", "15d", "30d"]
EventType = Literal["message", "follow", "sub", "sub_end", "gifting_sub", "cheer"]
ChannelEventType = Literal["follow", "sub", "sub_end", "gifting_sub", "cheer"]
def parse_date_boundary(value: Any) -> datetime | date:
    if isinstance(value, str):
        return date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


DateBoundary = Annotated[datetime | date, BeforeValidator(parse_date_boundary)]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    mode: Literal["mock", "database"]
    postgres: bool
    mongodb: bool


class User(BaseModel):
    user_id: str
    user_login: str
    user_name: str
    profile_image_url: str | None = None
    is_broadcaster: bool
    collection_status: str


class AuthStatus(BaseModel):
    authenticated: bool
    user: User | None = None
    is_admin: bool = False
    twitch_configured: bool
    mock_mode: bool = False
    dev_login_enabled: bool = False
    twitch_connections_url: str | None = None
    missing_broadcaster_scopes: list[str] | None = None


class AdminBroadcasterItem(BaseModel):
    user_id: str
    user_login: str
    user_name: str
    profile_image_url: str | None = None
    token_status: Literal["active", "refresh_failed", "revoked", "missing"]
    token_expires_at: datetime | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    missing_scopes: list[str] = Field(default_factory=list)
    total_events: int = 0
    total_messages: int = 0
    total_streams: int = 0
    last_event_at: datetime | None = None


class AdminBroadcasterList(BaseModel):
    total: int
    items: list[AdminBroadcasterItem]


class BroadcasterFollowerSyncResult(BaseModel):
    broadcaster_id: str
    status: Literal["completed", "failed"]
    is_baseline: bool = False
    follower_count: int = 0
    gained_count: int = 0
    lost_count: int = 0
    error: str | None = None


class FollowerSyncResponse(BaseModel):
    sync_date: str
    total_broadcasters: int
    succeeded: int
    failed: int
    results: list[BroadcasterFollowerSyncResult]


class EventSubSyncResult(BaseModel):
    status: str
    callback_url: str
    subscribed: list[str]
    already_subscribed: list[str]
    errors: list[str]


class UsersResponse(BaseModel):
    users: list[User]


class EventSummary(BaseModel):
    event_id: EntityId
    event_type: EventType
    user_id: str | None
    user_name: str
    broadcaster_id: str
    broadcaster_name: str
    summary: str
    occurred_at: datetime


class Message(BaseModel):
    event_id: EntityId
    message_id: str
    user_id: str
    user_name: str
    color: str | None
    broadcaster_id: str
    broadcaster_name: str
    message: str
    reply_to_event_id: EntityId | None
    has_thread: bool
    is_collected: bool
    occurred_at: datetime


class MessageList(BaseModel):
    total: int
    items: list[Message]


class ThreadNode(BaseModel):
    event_id: EntityId
    reply_to_event_id: EntityId | None
    depth: int
    user_id: str
    user_name: str
    broadcaster_id: str
    broadcaster_name: str
    message: str
    is_collected: bool
    occurred_at: datetime


class ThreadResponse(BaseModel):
    root_event_id: EntityId
    focal_event_id: EntityId
    nodes: list[ThreadNode]


class ChannelEvent(EventSummary):
    is_anonymous: bool
    bits: int | None
    tier: Literal["1000", "2000", "3000"] | None
    gift_total: int | None
    is_collected: bool


class EventStatistics(BaseModel):
    follow_days: int
    sub_months_est: int
    total_subscriptions: int
    total_bits: int
    total_gifted_subs: int


class EventList(BaseModel):
    total: int
    items: list[ChannelEvent]
    statistics: EventStatistics


class Metric(BaseModel):
    value: int
    change_pct: float


class DashboardMetrics(BaseModel):
    total_events: Metric
    messages: Metric
    followers: Metric
    total_subscriptions: Metric


class DailyActivity(BaseModel):
    date: date
    label: str
    count: int


class DashboardResponse(BaseModel):
    broadcaster_id: str
    period: Period
    metrics: DashboardMetrics
    event_activity: list[DailyActivity]
    event_activity_by_type: dict[EventType, list[DailyActivity]]
    recent_events: list[EventSummary]


class CollectionCreate(RequestModel):
    user_id: str
    event_id: EntityId


class CollectionItem(EventSummary):
    collected_at: datetime
    has_thread: bool
    is_collected: bool
    message: str | None = None


class CollectionList(BaseModel):
    total: int
    items: list[CollectionItem]


class CollectionResult(BaseModel):
    user_id: str
    event_id: EntityId
    status: Literal["in_collection", "removed"]
    collected_at: datetime | None


class KeywordCreate(RequestModel):
    user_id: str
    keyword: NonEmpty
    broadcaster_id: str | None = None


class KeywordUpdate(RequestModel):
    user_id: str
    status: Literal["active", "paused"]


class KeywordMatch(BaseModel):
    event_id: EntityId
    user_name: str
    message: str
    occurred_at: datetime


class KeywordItem(BaseModel):
    keyword_id: EntityId
    user_id: str
    keyword: str
    broadcaster_id: str | None
    broadcaster_name: str | None
    status: Literal["active", "paused", "deleted"]
    created_at: datetime
    total_matches: int
    today_matches: int
    latest_matches: list[KeywordMatch]


class KeywordSummary(BaseModel):
    tracked_keywords: int
    total_matches: int
    matches_today: int


class KeywordList(BaseModel):
    summary: KeywordSummary
    items: list[KeywordItem]


class TagCreate(RequestModel):
    broadcaster_id: str
    tag_name: NonEmpty
    description: str = ""


class TagUpdate(TagCreate):
    expected_updated_at: datetime


class Tag(BaseModel):
    tag_id: EntityId
    broadcaster_id: str
    tag_name: str
    description: str
    updated_at: datetime


class TagList(BaseModel):
    total: int
    items: list[Tag]


class StreamTagCreate(RequestModel):
    broadcaster_id: str
    tag_id: EntityId


class Stream(BaseModel):
    stream_id: EntityId
    broadcaster_id: str
    broadcaster_name: str
    title: str
    stream_category: str
    started_at: datetime
    ended_at: datetime | None
    vod_status: str
    tags: list[Tag]
    message_count: int
    cheer_bits: int
    new_follows: int
    new_subs: int


class StreamList(BaseModel):
    total: int
    items: list[Stream]


class FollowerEntry(BaseModel):
    event_id: EntityId
    user_id: str
    user_name: str
    occurred_at: datetime


class FollowerChanges(BaseModel):
    broadcaster_id: str
    period: Period
    new_followers: list[FollowerEntry]
    lost_followers: list[FollowerEntry]
    net_change: int


class EventDistribution(BaseModel):
    event_type: EventType
    count: int


class DaySummary(BaseModel):
    messages: int
    events: int
    bits: int
    subscriptions: int
    follows: int


class QuantityMetric(BaseModel):
    value: int | None
    change_pct: float | None


class AverageMetric(BaseModel):
    value: float
    change_pct: float


class OverviewMetrics(DashboardMetrics):
    total_bits: QuantityMetric
    avg_messages_per_day: AverageMetric


class DailyBits(BaseModel):
    date: date
    label: str
    bits: int | None


class SubscriptionTier(BaseModel):
    tier: str
    tier_code: str | None
    count: int


class GiftStats(BaseModel):
    total_gifted: int | None
    top_gifter: str | None
    top_gifter_count: int | None
    avg_gift_batch: float | None


class OverviewResponse(BaseModel):
    broadcaster_id: str
    period: Period
    metrics: OverviewMetrics
    daily_messages: list[DailyActivity]
    daily_follows: list[DailyActivity]
    daily_bits: list[DailyBits]
    subscription_distribution: list[SubscriptionTier]
    gift_stats: GiftStats
    event_distribution: list[EventDistribution]
    today: DaySummary
    yesterday: DaySummary
    follower_changes: FollowerChanges


class TrendingSearch(BaseModel):
    keyword: str
    count: int


class HotThread(BaseModel):
    root_event_id: EntityId
    message: str
    view_count: int


class InteractionsResponse(BaseModel):
    broadcaster_id: str
    trending_searches: list[TrendingSearch]
    hot_threads: list[HotThread]


class TimelineBucket(BaseModel):
    started_at: datetime
    message_count: int
    reply_count: int
    cheer_bits: int
    new_subs: int
    new_follows: int
    is_highlight: bool


class TimelineResponse(BaseModel):
    stream_id: EntityId
    bucket_minutes: int
    buckets: list[TimelineBucket]
    highlights: list[TimelineBucket]


class PerformanceItem(BaseModel):
    tag_id: EntityId | None = None
    tag_name: str | None = None
    stream_category: str | None = None
    stream_count: int
    messages_per_hour: float
    reply_rate: float
    average_bits: float
    average_new_subs: float


class TagPerformanceResponse(BaseModel):
    broadcaster_id: str
    tags: list[PerformanceItem]
    categories: list[PerformanceItem]


class Interactor(BaseModel):
    user_id: str
    user_name: str
    message_count: int
    replies_received: int
    bits: int
    gifted_subs: int
    score: int


class TopInteractorsResponse(BaseModel):
    broadcaster_id: str
    period: Period
    items: list[Interactor]


class EventSubPayload(BaseModel):
    subscription: dict[str, Any] = Field(default_factory=dict)
    event: dict[str, Any] = Field(default_factory=dict)
    challenge: str | None = None
    notification_id: str | None = None


class WebhookResult(BaseModel):
    status: Literal["accepted"]
    duplicate: bool
    event_id: EntityId | None = None
    stream_id: EntityId | None = None


class MockEmitRequest(RequestModel):
    broadcaster_id: NonEmpty
    subscription_type: Literal[
        "channel.chat.message",
        "channel.follow",
        "channel.subscribe",
        "channel.subscription.end",
        "channel.subscription.gift",
        "channel.cheer",
        "stream.online",
        "stream.offline",
    ]
    user_id: str | None = None
    message: str | None = None
    color: str | None = None
    reply_to_event_id: EntityId | None = None
    tier: Literal["1000", "2000", "3000"] | None = None
    total: int | None = Field(default=None, ge=1, le=100)
    bits: int | None = Field(default=None, ge=1, le=1000000)
    is_gift: bool = False
    is_anonymous: bool = False
    title: str | None = None
    game_name: str | None = None
    notification_id: str | None = None
