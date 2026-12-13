// In-memory mock dataset matching docs/api-contract.md for standalone frontend verification

const mockUsers = [
  { user_id: 'u_streamer_abc', user_login: 'streamer_abc', user_name: 'streamer_abc', is_broadcaster: true, collection_status: 'active' },
  { user_id: 'u_streamer_xyz', user_login: 'streamer_xyz', user_name: 'streamer_xyz', is_broadcaster: true, collection_status: 'active' },
  { user_id: 'u_viewer_01', user_login: 'viewer_01', user_name: 'viewer_01', is_broadcaster: false, collection_status: null },
  { user_id: 'u_viewer_02', user_login: 'viewer_02', user_name: 'viewer_02', is_broadcaster: false, collection_status: null },
  { user_id: 'u_viewer_03', user_login: 'viewer_03', user_name: 'viewer_03', is_broadcaster: false, collection_status: null },
  { user_id: 'u_viewer_04', user_login: 'viewer_04', user_name: 'viewer_04', is_broadcaster: false, collection_status: null },
]

const mockBroadcasters = mockUsers.filter((u) => u.is_broadcaster)

function recentUtcIso(daysAgo, hour = 4) {
  const d = new Date()
  d.setUTCHours(hour, 0, 0, 0)
  d.setUTCDate(d.getUTCDate() - daysAgo)
  return d.toISOString()
}

const mockFollowerDailyChanges = [
  { broadcaster_id: 'u_streamer_abc', change_type: 'followed', user_id: 'u_viewer_01', user_name: 'viewer_01', occurred_at: recentUtcIso(1, 14) },
  { broadcaster_id: 'u_streamer_abc', change_type: 'followed', user_id: 'u_viewer_02', user_name: 'viewer_02', occurred_at: recentUtcIso(3, 15) },
  { broadcaster_id: 'u_streamer_abc', change_type: 'unfollowed', user_id: 'u_viewer_04', user_name: 'viewer_04', occurred_at: recentUtcIso(2, 4) },
  { broadcaster_id: 'u_streamer_xyz', change_type: 'followed', user_id: 'u_viewer_03', user_name: 'viewer_03', occurred_at: recentUtcIso(2, 16) },
  { broadcaster_id: 'u_streamer_xyz', change_type: 'unfollowed', user_id: 'u_viewer_02', user_name: 'viewer_02', occurred_at: recentUtcIso(4, 4) },
]

let mockAuthUser = null
let nextKeywordId = 10
let nextTagId = 10
let nextSimulatedEventId = 1000
let nextSimulatedStreamId = 300

const mockMessages = [
  {
    event_id: 501,
    message_id: '550e8400-e29b-41d4-a716-446655440501',
    user_id: 'u_streamer_abc',
    user_name: 'streamer_abc',
    color: '#9146FF',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    message: 'Did you see that play?',
    reply_to_event_id: null,
    occurred_at: '2026-11-05T14:30:00Z',
  },
  {
    event_id: 502,
    message_id: '550e8400-e29b-41d4-a716-446655440502',
    user_id: 'u_viewer_01',
    user_name: 'viewer_01',
    color: '#34D399',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    message: 'That was an amazing play! PogChamp',
    reply_to_event_id: 501,
    occurred_at: '2026-11-05T14:32:00Z',
  },
  {
    event_id: 503,
    message_id: '550e8400-e29b-41d4-a716-446655440503',
    user_id: 'u_viewer_02',
    user_name: 'viewer_02',
    color: '#60A5FA',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    message: "Let's gooooo! clutch moment!",
    reply_to_event_id: null,
    occurred_at: '2026-11-05T14:33:00Z',
  },
  {
    event_id: 504,
    message_id: '550e8400-e29b-41d4-a716-446655440504',
    user_id: 'u_viewer_03',
    user_name: 'viewer_03',
    color: '#FBBF24',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    message: 'Absolutely incredible! GG',
    reply_to_event_id: 502,
    occurred_at: '2026-11-05T14:35:00Z',
  },
  {
    event_id: 505,
    message_id: '550e8400-e29b-41d4-a716-446655440505',
    user_id: 'u_viewer_03',
    user_name: 'viewer_03',
    color: '#FBBF24',
    broadcaster_id: 'u_streamer_xyz',
    broadcaster_name: 'streamer_xyz',
    message: 'GG everyone! LOL what a match',
    reply_to_event_id: null,
    occurred_at: '2026-11-05T15:10:00Z',
  },
]

const mockEvents = [
  {
    event_id: 601,
    event_type: 'follow',
    user_id: 'u_viewer_01',
    user_name: 'viewer_01',
    is_anonymous: false,
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    summary: 'Started following the channel',
    bits: null,
    tier: null,
    gift_total: null,
    occurred_at: '2026-11-05T14:30:00Z',
  },
  {
    event_id: 602,
    event_type: 'sub',
    user_id: 'u_viewer_02',
    user_name: 'viewer_02',
    is_anonymous: false,
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    summary: 'Subscribed at Tier 1',
    bits: null,
    tier: '1000',
    gift_total: null,
    occurred_at: '2026-11-05T14:33:00Z',
  },
  {
    event_id: 603,
    event_type: 'cheer',
    user_id: 'u_viewer_03',
    user_name: 'viewer_03',
    is_anonymous: false,
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    summary: 'Cheered 100 Bits — clutch play!',
    bits: 100,
    tier: null,
    gift_total: null,
    occurred_at: '2026-11-05T14:35:00Z',
  },
  {
    event_id: 604,
    event_type: 'gifting_sub',
    user_id: 'u_viewer_04',
    user_name: 'viewer_04',
    is_anonymous: false,
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    summary: 'Gifted 5 Tier 1 subscriptions',
    bits: null,
    tier: '1000',
    gift_total: 5,
    occurred_at: '2026-11-05T14:38:00Z',
  },
  {
    event_id: 605,
    event_type: 'cheer',
    user_id: 'u_viewer_01',
    user_name: 'viewer_01',
    is_anonymous: false,
    broadcaster_id: 'u_streamer_xyz',
    broadcaster_name: 'streamer_xyz',
    summary: 'Cheered 500 Bits — Keep it up!',
    bits: 500,
    tier: null,
    gift_total: null,
    occurred_at: '2026-11-05T16:12:00Z',
  },
]

// Map key `${user_id}:${event_id}` -> { collected_at, status }
const mockCollections = new Map([
  ['u_viewer_01:501', { user_id: 'u_viewer_01', event_id: 501, collected_at: '2026-11-05T15:00:00Z', status: 'in_collection' }],
  ['u_viewer_01:601', { user_id: 'u_viewer_01', event_id: 601, collected_at: '2026-11-05T15:02:00Z', status: 'in_collection' }],
  ['u_viewer_01:504', { user_id: 'u_viewer_01', event_id: 504, collected_at: '2026-11-05T15:05:00Z', status: 'in_collection' }],
  ['u_streamer_abc:501', { user_id: 'u_streamer_abc', event_id: 501, collected_at: '2026-11-05T15:00:00Z', status: 'in_collection' }],
  ['u_streamer_abc:603', { user_id: 'u_streamer_abc', event_id: 603, collected_at: '2026-11-05T15:10:00Z', status: 'in_collection' }],
])

const mockKeywords = [
  { keyword_id: 1, user_id: 'u_viewer_01', keyword: 'GG', broadcaster_id: 'u_streamer_abc', broadcaster_name: 'streamer_abc', status: 'active', created_at: new Date().toISOString(), base_matches: 854, today_matches: 64 },
  { keyword_id: 2, user_id: 'u_viewer_01', keyword: 'PogChamp', broadcaster_id: 'u_streamer_abc', broadcaster_name: 'streamer_abc', status: 'active', created_at: new Date().toISOString(), base_matches: 641, today_matches: 48 },
  { keyword_id: 3, user_id: 'u_viewer_01', keyword: 'LOL', broadcaster_id: 'u_streamer_xyz', broadcaster_name: 'streamer_xyz', status: 'active', created_at: new Date().toISOString(), base_matches: 517, today_matches: 39 },
  { keyword_id: 4, user_id: 'u_viewer_01', keyword: 'clutch', broadcaster_id: null, broadcaster_name: null, status: 'active', created_at: new Date().toISOString(), base_matches: 439, today_matches: 33 },
]

const mockTags = [
  { tag_id: 1, broadcaster_id: 'u_streamer_abc', tag_name: '聯動合作', description: '與其他實況主雙排或多台聯動企劃', updated_at: '2026-11-05T10:00:00Z' },
  { tag_id: 2, broadcaster_id: 'u_streamer_abc', tag_name: '工商推廣', description: '品牌贊助或新遊戲試玩工商場次', updated_at: '2026-11-05T10:05:00Z' },
  { tag_id: 3, broadcaster_id: 'u_streamer_abc', tag_name: '觀眾同樂', description: '開放聊天室觀眾進房對戰或問答互動', updated_at: '2026-11-05T10:10:00Z' },
  { tag_id: 4, broadcaster_id: 'u_streamer_abc', tag_name: '耐久挑戰', description: '高強度排位連勝或通關挑戰台', updated_at: '2026-11-05T10:15:00Z' },
  { tag_id: 5, broadcaster_id: 'u_streamer_xyz', tag_name: '歌回雜談', description: '深夜點歌與聊天室深度互動', updated_at: '2026-11-05T11:00:00Z' },
]

const mockStreams = [
  {
    stream_id: 'st_100',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    stream_title: '【LIVE】APEX 大師衝分 & 聊天室觀眾同樂熱身場',
    stream_category: 'Apex Legends',
    vod_id: null,
    vod_status: 'live',
    started_at: '2026-11-21T06:00:00Z',
    ended_at: null,
    tag_ids: [3, 4],
    message_count: 980,
    cheer_bits: 4200,
    new_follows: 46,
    new_subs: 16,
  },
  {
    stream_id: 'st_101',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    stream_title: '【聯動】APEX 大師排位衝分 ft. streamer_xyz',
    stream_category: 'Apex Legends',
    vod_id: 'v_9800101',
    vod_status: 'available',
    started_at: '2026-11-05T13:00:00Z',
    ended_at: '2026-11-05T16:30:00Z',
    tag_ids: [1, 4],
    message_count: 3420,
    cheer_bits: 14500,
    new_follows: 128,
    new_subs: 42,
  },
  {
    stream_id: 'st_102',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    stream_title: '【工商】新作 RPG 搶先體驗！抽 10 份序號',
    stream_category: 'Elden Ring',
    vod_id: 'v_9800102',
    vod_status: 'available',
    started_at: '2026-11-03T12:00:00Z',
    ended_at: '2026-11-03T15:00:00Z',
    tag_ids: [2],
    message_count: 2180,
    cheer_bits: 8200,
    new_follows: 95,
    new_subs: 24,
  },
  {
    stream_id: 'st_103',
    broadcaster_id: 'u_streamer_abc',
    broadcaster_name: 'streamer_abc',
    stream_title: '週五觀眾內戰場！贏家決定下週懲罰',
    stream_category: 'Valorant',
    vod_id: null,
    vod_status: 'unavailable',
    started_at: '2026-10-18T13:00:00Z',
    ended_at: '2026-10-18T17:00:00Z',
    tag_ids: [3],
    message_count: 2921,
    cheer_bits: 11300,
    new_follows: 84,
    new_subs: 31,
  },
  {
    stream_id: 'st_201',
    broadcaster_id: 'u_streamer_xyz',
    broadcaster_name: 'streamer_xyz',
    stream_title: '深夜歌回 & 聊天室 Q&A',
    stream_category: 'Just Chatting',
    vod_id: 'v_9800201',
    vod_status: 'available',
    started_at: '2026-11-05T14:00:00Z',
    ended_at: '2026-11-05T17:00:00Z',
    tag_ids: [5],
    message_count: 1960,
    cheer_bits: 9400,
    new_follows: 67,
    new_subs: 29,
  },
]

const mockSearchLogs = [
  { keyword: 'clutch', count: 142 },
  { keyword: 'PogChamp', count: 118 },
  { keyword: 'GG', count: 96 },
  { keyword: '聯動', count: 74 },
  { keyword: '序號', count: 51 },
]

function isCollectedBy(userId, eventId) {
  const rec = mockCollections.get(`${userId}:${eventId}`)
  return Boolean(rec && rec.status === 'in_collection')
}

function hasThread(eventId) {
  const msg = mockMessages.find((m) => m.event_id === eventId)
  if (!msg) return false
  if (msg.reply_to_event_id !== null) return true
  return mockMessages.some((m) => m.reply_to_event_id === eventId)
}

export const mockApi = {
  async getHealth() {
    return { status: 'ok', mode: 'mock', postgres: false, mongodb: false }
  },

  async getUsers() {
    return { users: mockUsers }
  },

  async searchUsers({ q = '', scope = 'broadcaster', broadcaster_id = '', limit = 8 } = {}) {
    const term = q.trim().toLowerCase()
    if (!term) return { users: [] }

    let candidates = []
    if (scope === 'broadcaster') {
      candidates = mockUsers.filter((u) => u.is_broadcaster)
    } else if (scope === 'chatter') {
      const actorIds = new Set(
        mockMessages
          .filter((m) => !broadcaster_id || m.broadcaster_id === broadcaster_id)
          .map((m) => m.user_id),
      )
      candidates = mockUsers.filter((u) => actorIds.has(u.user_id))
    } else if (scope === 'initiator') {
      const actorIds = new Set(
        mockEvents
          .filter((e) => e.broadcaster_id === broadcaster_id && e.user_id)
          .map((e) => e.user_id),
      )
      candidates = mockUsers.filter((u) => actorIds.has(u.user_id))
    }

    const matched = candidates.filter(
      (u) =>
        (u.user_login || '').toLowerCase().includes(term) ||
        (u.user_name || '').toLowerCase().includes(term),
    )
    return { users: matched.slice(0, limit) }
  },

  async getEventInitiators({ broadcaster_id = '' } = {}) {
    const actorIds = new Set(
      mockEvents
        .filter((event) => event.broadcaster_id === broadcaster_id && event.user_id)
        .map((event) => event.user_id),
    )
    return {
      users: mockUsers.filter((user) => actorIds.has(user.user_id)),
    }
  },

  async getAuthMe() {
    return {
      authenticated: Boolean(mockAuthUser),
      user: mockAuthUser ? { ...mockAuthUser } : null,
      is_admin: Boolean(mockAuthUser?.is_admin),
      twitch_configured: true,
      mock_mode: true,
      dev_login_enabled: true,
    }
  },

  async getAdminBroadcasters() {
    const items = mockUsers
      .filter((u) => u.is_broadcaster)
      .map((u, idx) => ({
        user_id: u.user_id,
        user_login: u.user_login,
        user_name: u.user_name,
        profile_image_url: u.profile_image_url || null,
        token_status: idx === 0 ? 'active' : 'missing',
        token_expires_at: idx === 0 ? new Date(Date.now() + 3 * 3600 * 1000).toISOString() : null,
        granted_scopes: idx === 0
          ? ['user:read:chat', 'user:bot', 'channel:bot', 'moderator:read:followers', 'channel:read:subscriptions', 'bits:read']
          : [],
        missing_scopes: idx === 0
          ? []
          : ['user:read:chat', 'user:bot', 'channel:bot', 'moderator:read:followers', 'channel:read:subscriptions', 'bits:read'],
        total_events: 0,
        total_messages: 0,
        total_streams: 0,
        last_event_at: null,
      }))
    return { total: items.length, items }
  },

  async syncFollowers(broadcasterId = null) {
    const sync_date = new Date().toISOString().slice(0, 10)
    const matched = broadcasterId
      ? mockBroadcasters.filter((b) => b.user_id === broadcasterId)
      : mockBroadcasters
    const targets = matched.length ? matched : (broadcasterId ? [{ user_id: broadcasterId }] : [])
    return {
      sync_date,
      total_broadcasters: broadcasterId ? 1 : mockBroadcasters.length,
      succeeded: broadcasterId ? 1 : mockBroadcasters.length,
      failed: 0,
      results: targets.map((b) => ({
        broadcaster_id: b.user_id,
        sync_date,
        status: 'completed',
        is_baseline: false,
        follower_count: 2340,
        gained_count: 2,
        lost_count: 1,
        error: null,
      })),
    }
  },

  async loginMockAdmin() {
    const baseBroadcaster = mockBroadcasters[0] || mockUsers[0]
    mockAuthUser = {
      ...baseBroadcaster,
      is_broadcaster: true,
      is_admin: true,
      collection_status: 'active',
      profile_image_url: baseBroadcaster.profile_image_url ?? null,
    }
    return {
      authenticated: true,
      user: { ...mockAuthUser },
      is_admin: true,
      twitch_configured: true,
      mock_mode: true,
      dev_login_enabled: true,
    }
  },

  async emitMockEvent(body = {}) {
    const type = body?.subscription_type
    const broadcaster =
      mockUsers.find((u) => u.user_id === body?.broadcaster_id) || mockBroadcasters[0] || mockUsers[0]
    const actor =
      mockUsers.find((u) => u.user_id === body?.user_id) ||
      mockUsers.find((u) => !u.is_broadcaster) ||
      mockUsers[0]
    const now = new Date().toISOString()
    const liveStream = mockStreams.find(
      (s) => s.broadcaster_id === broadcaster.user_id && !s.ended_at,
    )
    const tier = String(body?.tier || '1000')
    const tierLabel = tier === '3000' ? 'Tier 3' : tier === '2000' ? 'Tier 2' : 'Tier 1'

    if (type === 'channel.chat.message') {
      const eventId = ++nextSimulatedEventId
      const msgText = (body?.message || '').trim() || 'PogChamp! Simulated chat message'
      mockMessages.unshift({
        event_id: eventId,
        message_id: `sim-msg-${eventId}`,
        user_id: actor.user_id,
        user_name: actor.user_name,
        color: body?.color || '#9146FF',
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        message: msgText,
        reply_to_event_id: body?.reply_to_event_id ? Number(body.reply_to_event_id) : null,
        occurred_at: now,
      })
      if (liveStream) liveStream.message_count = (liveStream.message_count || 0) + 1
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'channel.follow') {
      const eventId = ++nextSimulatedEventId
      mockEvents.unshift({
        event_id: eventId,
        event_type: 'follow',
        user_id: actor.user_id,
        user_name: actor.user_name,
        is_anonymous: false,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        summary: 'Started following the channel',
        bits: null,
        tier: null,
        gift_total: null,
        occurred_at: now,
      })
      if (liveStream) liveStream.new_follows = (liveStream.new_follows || 0) + 1
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'channel.subscribe') {
      const eventId = ++nextSimulatedEventId
      mockEvents.unshift({
        event_id: eventId,
        event_type: 'sub',
        user_id: actor.user_id,
        user_name: actor.user_name,
        is_anonymous: false,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        summary: body?.is_gift
          ? `Received a gifted ${tierLabel} subscription`
          : `Subscribed at ${tierLabel}`,
        bits: null,
        tier,
        gift_total: null,
        occurred_at: now,
      })
      if (liveStream) liveStream.new_subs = (liveStream.new_subs || 0) + 1
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'channel.subscription.end') {
      const eventId = ++nextSimulatedEventId
      mockEvents.unshift({
        event_id: eventId,
        event_type: 'sub_end',
        user_id: actor.user_id,
        user_name: actor.user_name,
        is_anonymous: false,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        summary: `${tierLabel} subscription ended`,
        bits: null,
        tier,
        gift_total: null,
        occurred_at: now,
      })
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'channel.subscription.gift') {
      const eventId = ++nextSimulatedEventId
      const total = Math.max(1, Number(body?.total) || 5)
      const isAnonymous = Boolean(body?.is_anonymous)
      mockEvents.unshift({
        event_id: eventId,
        event_type: 'gifting_sub',
        user_id: isAnonymous ? null : actor.user_id,
        user_name: isAnonymous ? 'Anonymous' : actor.user_name,
        is_anonymous: isAnonymous,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        summary: `Gifted ${total} ${tierLabel} subscription${total === 1 ? '' : 's'}`,
        bits: null,
        tier,
        gift_total: total,
        occurred_at: now,
      })
      if (liveStream) liveStream.new_subs = (liveStream.new_subs || 0) + total
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'channel.cheer') {
      const eventId = ++nextSimulatedEventId
      const bits = Math.max(1, Number(body?.bits) || 100)
      const isAnonymous = Boolean(body?.is_anonymous)
      const cheerMsg = (body?.message || '').trim()
      mockEvents.unshift({
        event_id: eventId,
        event_type: 'cheer',
        user_id: isAnonymous ? null : actor.user_id,
        user_name: isAnonymous ? 'Anonymous' : actor.user_name,
        is_anonymous: isAnonymous,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        summary: cheerMsg ? `Cheered ${bits} Bits — ${cheerMsg}` : `Cheered ${bits} Bits`,
        bits,
        tier: null,
        gift_total: null,
        occurred_at: now,
      })
      if (liveStream) liveStream.cheer_bits = (liveStream.cheer_bits || 0) + bits
      return {
        status: 'accepted',
        duplicate: false,
        event_id: eventId,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    if (type === 'stream.online') {
      if (liveStream) {
        liveStream.ended_at = now
        liveStream.vod_status = 'available'
      }
      const streamId = `st_sim_${++nextSimulatedStreamId}`
      mockStreams.unshift({
        stream_id: streamId,
        broadcaster_id: broadcaster.user_id,
        broadcaster_name: broadcaster.user_name,
        stream_title: (body?.title || '').trim() || `【LIVE】${broadcaster.user_name} Simulated Stream`,
        stream_category: (body?.game_name || '').trim() || 'Just Chatting',
        vod_id: null,
        vod_status: 'live',
        started_at: now,
        ended_at: null,
        tag_ids: [],
        message_count: 0,
        cheer_bits: 0,
        new_follows: 0,
        new_subs: 0,
      })
      return {
        status: 'accepted',
        duplicate: false,
        event_id: null,
        stream_id: streamId,
      }
    }

    if (type === 'stream.offline') {
      if (liveStream) {
        liveStream.ended_at = now
        liveStream.vod_status = 'available'
        liveStream.vod_id = liveStream.vod_id || `v_sim_${Date.now()}`
      }
      return {
        status: 'accepted',
        duplicate: false,
        event_id: null,
        stream_id: liveStream?.stream_id ?? null,
      }
    }

    throw new Error(`Unsupported subscription_type: ${type}`)
  },

  async loginMockTwitch() {
    const baseUser = mockUsers.find((u) => !u.is_broadcaster) || mockUsers[0]
    const alreadyBroadcaster = Boolean(mockAuthUser?.is_broadcaster)
    mockAuthUser = {
      ...baseUser,
      ...(mockAuthUser || {}),
      is_broadcaster: alreadyBroadcaster,
      is_admin: true,
      collection_status: alreadyBroadcaster ? 'active' : null,
      profile_image_url: (mockAuthUser || baseUser).profile_image_url ?? null,
    }
    return {
      authenticated: true,
      user: { ...mockAuthUser },
      twitch_configured: true,
      is_admin: true,
      mock_mode: true,
    }
  },

  async authorizeMockBroadcaster() {
    if (!mockAuthUser) {
      const baseUser = mockUsers.find((u) => !u.is_broadcaster) || mockUsers[0]
      mockAuthUser = {
        ...baseUser,
        profile_image_url: baseUser.profile_image_url ?? null,
      }
    }
    mockAuthUser = {
      ...mockAuthUser,
      is_broadcaster: true,
      is_admin: true,
      collection_status: 'active',
    }
    return {
      authenticated: true,
      user: { ...mockAuthUser },
      twitch_configured: true,
      is_admin: true,
      mock_mode: true,
    }
  },

  async revokeBroadcaster() {
    if (mockAuthUser) {
      mockAuthUser = {
        ...mockAuthUser,
        is_broadcaster: false,
        collection_status: null,
      }
    }
    return {
      authenticated: Boolean(mockAuthUser),
      user: mockAuthUser ? { ...mockAuthUser } : null,
      twitch_configured: true,
      is_admin: Boolean(mockAuthUser?.is_admin),
      mock_mode: true,
      twitch_connections_url: 'https://www.twitch.tv/settings/connections',
    }
  },

  async revokeAllAuth() {
    if (mockAuthUser) {
      mockAuthUser = {
        ...mockAuthUser,
        is_broadcaster: false,
        collection_status: null,
      }
    }
    mockAuthUser = null
    return {
      authenticated: false,
      user: null,
      twitch_configured: true,
      is_admin: false,
      mock_mode: true,
      twitch_connections_url: 'https://www.twitch.tv/settings/connections',
    }
  },

  async logout() {
    mockAuthUser = null
    return {
      ok: true,
      authenticated: false,
      user: null,
      twitch_configured: true,
      mock_mode: true,
    }
  },

  async syncEventSub() {
    return {
      status: 'subscribed',
      callback_url: 'https://mock.local/api/webhooks/eventsub',
      subscribed: [
        'channel.chat.message',
        'channel.follow',
        'channel.subscribe',
        'channel.subscription.end',
        'channel.subscription.gift',
        'channel.cheer',
      ],
      already_subscribed: [],
      errors: [],
    }
  },

  async getDashboard({ broadcaster_id = 'u_streamer_abc', period = '7d' } = {}) {
    const scale = period === '30d' ? 3.4 : period === '15d' ? 1.9 : 1
    const recent = mockEvents
      .filter((e) => !broadcaster_id || e.broadcaster_id === broadcaster_id)
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))
      .slice(0, 6)

    const days = [
      { date: '2026-10-30', label: 'Mon' },
      { date: '2026-10-31', label: 'Tue' },
      { date: '2026-11-01', label: 'Wed' },
      { date: '2026-11-02', label: 'Thu' },
      { date: '2026-11-03', label: 'Fri' },
      { date: '2026-11-04', label: 'Sat' },
      { date: '2026-11-05', label: 'Sun' },
    ]
    const buildSeries = (counts) => days.map((d, i) => ({ ...d, count: Math.round(counts[i] * scale) }))
    const event_activity_by_type = {
      follow: buildSeries([42, 58, 51, 64, 60, 88, 76]),
      sub: buildSeries([12, 16, 14, 19, 17, 25, 22]),
      sub_end: buildSeries([2, 3, 2, 4, 3, 4, 3]),
      gifting_sub: buildSeries([3, 5, 4, 7, 6, 11, 9]),
      cheer: buildSeries([8, 11, 9, 14, 12, 19, 16]),
      message: buildSeries([1100, 1420, 1310, 1780, 1650, 2320, 2120]),
    }

    return {
      broadcaster_id,
      period,
      metrics: {
        total_events: { value: Math.round(12480 * scale), change_pct: 12.5 },
        messages: { value: Math.round(8521 * scale), change_pct: 8.2 },
        followers: { value: Math.round(2340 * (scale * 0.45 + 0.55)), change_pct: 5.1 },
        total_subscriptions: { value: Math.round(486 * scale), change_pct: 3.4 },
      },
      event_activity: days.map((d, i) => ({
        ...d,
        count: ['follow', 'sub', 'sub_end', 'gifting_sub', 'cheer']
          .reduce((sum, kind) => sum + event_activity_by_type[kind][i].count, 0),
      })),
      event_activity_by_type,
      recent_events: recent,
    }
  },

  async searchMessages({ keyword = '', broadcaster_id = '', chatter_id = '', start_date = '', end_date = '', viewer_user_id = 'u_viewer_01', limit = 30, offset = 0 } = {}) {
    if (keyword.trim()) {
      const existing = mockSearchLogs.find((k) => k.keyword.toLowerCase() === keyword.trim().toLowerCase())
      if (existing) existing.count += 1
      else mockSearchLogs.unshift({ keyword: keyword.trim(), count: 1 })
    }
    const kw = keyword.trim().toLowerCase()
    const filtered = mockMessages
      .filter((m) => {
        if (kw && !m.message.toLowerCase().includes(kw) && !m.user_name.toLowerCase().includes(kw)) return false
        if (broadcaster_id && m.broadcaster_id !== broadcaster_id) return false
        if (chatter_id && m.user_id !== chatter_id) return false
        if (start_date && m.occurred_at.slice(0, 10) < start_date) return false
        if (end_date && m.occurred_at.slice(0, 10) > end_date) return false
        return true
      })
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))

    return {
      total: filtered.length,
      items: filtered.slice(offset, offset + limit).map((m) => ({
        ...m,
        has_thread: hasThread(m.event_id),
        is_collected: isCollectedBy(viewer_user_id, m.event_id),
      })),
    }
  },

  async getMessageThread(eventId, { viewer_user_id = 'u_viewer_01' } = {}) {
    const id = Number(eventId)
    let root = mockMessages.find((m) => m.event_id === id)
    if (!root) return { root_event_id: id, focal_event_id: id, nodes: [] }
    while (root.reply_to_event_id !== null) {
      const parent = mockMessages.find((m) => m.event_id === root.reply_to_event_id)
      if (!parent) break
      root = parent
    }
    const nodes = []
    function dfs(msg, depth) {
      nodes.push({
        ...msg,
        depth,
        is_collected: isCollectedBy(viewer_user_id, msg.event_id),
      })
      const children = mockMessages
        .filter((m) => m.reply_to_event_id === msg.event_id)
        .sort((a, b) => a.occurred_at.localeCompare(b.occurred_at))
      children.forEach((child) => dfs(child, depth + 1))
    }
    dfs(root, 0)
    return { root_event_id: root.event_id, focal_event_id: id, nodes }
  },

  async searchEvents({ role = 'broadcaster', viewer_user_id = 'u_viewer_01', broadcaster_id = '', user_id = '', event_type = '', query = '', start_date = '', end_date = '', limit = 30, offset = 0 } = {}) {
    const q = query.trim().toLowerCase()
    const actorFilter = role === 'viewer' ? viewer_user_id : user_id
    const filtered = mockEvents
      .filter((e) => {
        if (actorFilter && e.user_id !== actorFilter) return false
        if (broadcaster_id && e.broadcaster_id !== broadcaster_id) return false
        if (event_type && e.event_type !== event_type) return false
        if (q && !e.user_name.toLowerCase().includes(q) && !e.summary.toLowerCase().includes(q)) return false
        if (start_date && e.occurred_at.slice(0, 10) < start_date) return false
        if (end_date && e.occurred_at.slice(0, 10) > end_date) return false
        return true
      })
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))

    const totalBits = filtered.reduce((acc, e) => acc + (e.bits || 0), 0)
    const totalGifted = filtered.reduce((acc, e) => acc + (e.gift_total || 0), 0)
    const totalSubs = filtered.filter((e) => e.event_type === 'sub').length

    return {
      total: filtered.length,
      items: filtered.slice(offset, offset + limit).map((e) => ({
        ...e,
        is_collected: isCollectedBy(viewer_user_id, e.event_id),
      })),
      statistics: {
        follow_days: filtered.some((e) => e.event_type === 'follow') ? 185 : 0,
        sub_months_est: totalSubs,
        total_subscriptions: totalSubs,
        total_bits: totalBits,
        total_gifted_subs: totalGifted,
      },
    }
  },

  async getCollections({ user_id = 'u_viewer_01', event_type = 'all', sort = 'collected_at' } = {}) {
    const allLookup = new Map()
    mockMessages.forEach((m) => {
      allLookup.set(m.event_id, {
        event_id: m.event_id,
        event_type: 'message',
        sub_badge: m.reply_to_event_id ? 'Reply' : 'Original Message',
        user_id: m.user_id,
        user_name: m.user_name,
        broadcaster_id: m.broadcaster_id,
        broadcaster_name: m.broadcaster_name,
        summary: m.message,
        has_thread: hasThread(m.event_id),
        occurred_at: m.occurred_at,
      })
    })
    mockEvents.forEach((e) => {
      allLookup.set(e.event_id, {
        event_id: e.event_id,
        event_type: e.event_type,
        sub_badge: null,
        user_id: e.user_id,
        user_name: e.user_name,
        broadcaster_id: e.broadcaster_id,
        broadcaster_name: e.broadcaster_name,
        summary: e.summary,
        has_thread: false,
        occurred_at: e.occurred_at,
      })
    })

    const saved = []
    for (const rec of mockCollections.values()) {
      if (rec.user_id === user_id && rec.status === 'in_collection') {
        const target = allLookup.get(rec.event_id)
        if (target && (event_type === 'all' || target.event_type === event_type)) {
          saved.push({ ...target, collected_at: rec.collected_at, is_collected: true })
        }
      }
    }
    saved.sort((a, b) => {
      if (sort === 'occurred_at') return b.occurred_at.localeCompare(a.occurred_at)
      if (sort === 'broadcaster') return a.broadcaster_name.localeCompare(b.broadcaster_name)
      return b.collected_at.localeCompare(a.collected_at)
    })
    return { total: saved.length, items: saved }
  },

  async addCollection({ user_id, event_id }) {
    mockCollections.set(`${user_id}:${event_id}`, {
      user_id,
      event_id: Number(event_id),
      collected_at: new Date().toISOString(),
      status: 'in_collection',
    })
    return { ok: true, status: 'in_collection' }
  },

  async removeCollection(eventId, { user_id }) {
    const rec = mockCollections.get(`${user_id}:${Number(eventId)}`)
    if (rec) rec.status = 'removed'
    return { ok: true, status: 'removed' }
  },

  async getKeywords({ user_id = 'u_viewer_01' } = {}) {
    const items = mockKeywords
      .filter((k) => (k.user_id === user_id || user_id === 'u_streamer_abc') && k.status !== 'deleted')
      .map((k) => {
        const kw = k.keyword.toLowerCase()
        const matched = mockMessages.filter(
          (m) => m.message.toLowerCase().includes(kw) && (!k.broadcaster_id || m.broadcaster_id === k.broadcaster_id)
        )
        const totalMatches = k.base_matches + matched.length
        return {
          ...k,
          match_count: totalMatches,
          total_matches: totalMatches,
          today_matches: k.today_matches + matched.length,
          latest_matches: matched.slice(0, 3),
        }
      })
    return {
      summary: {
        tracked_keywords: items.filter((i) => i.status === 'active').length,
        total_matches: items.reduce((acc, i) => acc + i.total_matches, 0),
        matches_today: items.reduce((acc, i) => acc + i.today_matches, 0),
      },
      items,
    }
  },

  async addKeyword({ user_id = 'u_viewer_01', keyword, broadcaster_id = null }) {
    const normalized = (keyword || '').trim()
    if (!normalized) {
      throw new Error('Please enter a keyword to track.')
    }
    const targetBc = broadcaster_id || null
    const duplicate = mockKeywords.find(
      (k) =>
        k.user_id === user_id &&
        k.status !== 'deleted' &&
        k.keyword.toLowerCase() === normalized.toLowerCase() &&
        (k.broadcaster_id || null) === targetBc
    )
    if (duplicate) {
      const scopeLabel = duplicate.broadcaster_name || 'All Channels'
      const err = new Error(`409 Conflict: Keyword "${normalized}" is already tracked for ${scopeLabel}.`)
      err.status = 409
      throw err
    }
    const bc = mockUsers.find((u) => u.user_id === targetBc)
    const item = {
      keyword_id: ++nextKeywordId,
      user_id,
      keyword: normalized,
      broadcaster_id: targetBc,
      broadcaster_name: bc ? bc.user_name : null,
      status: 'active',
      created_at: new Date().toISOString(),
      base_matches: 12,
      today_matches: 3,
    }
    mockKeywords.unshift(item)
    return item
  },

  async toggleKeyword(keywordId, { status }) {
    const kw = mockKeywords.find((k) => k.keyword_id === Number(keywordId))
    if (kw && status) kw.status = status
    return kw
  },

  async deleteKeyword(keywordId) {
    const kw = mockKeywords.find((k) => k.keyword_id === Number(keywordId))
    if (kw) kw.status = 'deleted'
    return { ok: true }
  },

  async getStreams({ broadcaster_id = 'u_streamer_abc', tag_id = '' } = {}) {
    const items = mockStreams
      .filter(
        (s) =>
          (!broadcaster_id || s.broadcaster_id === broadcaster_id) &&
          (!tag_id || s.tag_ids.some((tid) => String(tid) === String(tag_id))),
      )
      .map((s) => {
        const eventCount =
          s.event_count ?? (s.new_follows || 0) + (s.new_subs || 0) + Math.round((s.cheer_bits || 0) / 250)
        return {
          ...s,
          title: s.stream_title,
          stream_category: s.stream_category,
          game_name: s.stream_category,
          event_count: eventCount,
          tags: s.tag_ids.map((tid) => mockTags.find((t) => String(t.tag_id) === String(tid))).filter(Boolean),
        }
      })
    return { total: items.length, items }
  },

  async getTags({ broadcaster_id = 'u_streamer_abc' } = {}) {
    return { items: mockTags.filter((t) => !broadcaster_id || t.broadcaster_id === broadcaster_id) }
  },

  async createTag({ broadcaster_id, tag_name, description = '' }) {
    const cleanName = (tag_name || '').trim()
    if (!cleanName) throw new Error('Tag name is required.')
    const exists = mockTags.some(
      (t) => t.broadcaster_id === broadcaster_id && t.tag_name.toLowerCase() === cleanName.toLowerCase()
    )
    if (exists) {
      const err = new Error(`409 Conflict: Custom tag "${cleanName}" already exists in this channel.`)
      err.status = 409
      throw err
    }
    const created = {
      tag_id: ++nextTagId,
      broadcaster_id,
      tag_name: cleanName,
      description: (description || '').trim(),
      updated_at: new Date().toISOString(),
    }
    mockTags.push(created)
    return created
  },

  async updateTag(tagId, { broadcaster_id, tag_name, description, expected_updated_at }) {
    const tag = mockTags.find((t) => t.tag_id === Number(tagId))
    if (!tag) {
      const err = new Error('Tag not found')
      err.status = 404
      throw err
    }
    if (expected_updated_at && tag.updated_at !== expected_updated_at) {
      const err = new Error('Tag has been modified; reload before updating')
      err.status = 409
      throw err
    }
    const cleanName = tag_name.trim()
    const targetBroadcaster = broadcaster_id || tag.broadcaster_id
    const duplicate = mockTags.find(
      (t) =>
        t.tag_id !== tag.tag_id &&
        t.broadcaster_id === targetBroadcaster &&
        t.tag_name.toLowerCase() === cleanName.toLowerCase(),
    )
    if (duplicate) {
      const err = new Error('Tag name already exists for this broadcaster')
      err.status = 409
      throw err
    }
    tag.tag_name = cleanName
    tag.description = (description || '').trim()
    tag.updated_at = new Date().toISOString()
    return tag
  },

  async deleteTag(tagId) {
    const tid = Number(tagId)
    const idx = mockTags.findIndex((t) => t.tag_id === tid)
    if (idx !== -1) mockTags.splice(idx, 1)
    mockStreams.forEach((s) => {
      s.tag_ids = s.tag_ids.filter((id) => id !== tid)
    })
    return { ok: true }
  },

  async attachStreamTag(streamId, { tag_id }) {
    const s = mockStreams.find((st) => st.stream_id === streamId)
    const tid = Number(tag_id)
    if (s && !s.tag_ids.includes(tid)) s.tag_ids.push(tid)
    return { ok: true }
  },

  async detachStreamTag(streamId, tagId) {
    const s = mockStreams.find((st) => st.stream_id === streamId)
    if (s) s.tag_ids = s.tag_ids.filter((id) => id !== Number(tagId))
    return { ok: true }
  },

  async getAnalyticsOverview({ broadcaster_id = 'u_streamer_abc', period = '7d' } = {}) {
    const days = Number(period.slice(0, -1))
    const asOf = new Date()
    const start = new Date(asOf)
    start.setUTCHours(0, 0, 0, 0)
    start.setUTCDate(start.getUTCDate() - days + 1)
    const previousStart = new Date(start.getTime() - days * 86400000)
    const all = [
      ...mockEvents,
      ...mockMessages.map((message) => ({ ...message, event_type: 'message' })),
    ].filter((event) => event.broadcaster_id === broadcaster_id)
    const events = all.filter((event) => new Date(event.occurred_at) >= start && new Date(event.occurred_at) <= asOf)
    const previous = all.filter((event) => new Date(event.occurred_at) >= previousStart && new Date(event.occurred_at) < start)
    const ofType = (items, type) => items.filter((event) => event.event_type === type)
    const bitsTotal = (items) => {
      const cheers = ofType(items, 'cheer')
      return cheers.every((event) => event.bits != null) ? cheers.reduce((sum, event) => sum + event.bits, 0) : null
    }
    const metric = (current, old) => ({
      value: current,
      change_pct: current == null || old == null ? null
        : old ? Math.round((current - old) * 10000 / old) / 100 : current ? 100 : 0,
    })
    const metrics = {
      total_events: metric(events.length, previous.length),
      messages: metric(ofType(events, 'message').length, ofType(previous, 'message').length),
      followers: metric(ofType(events, 'follow').length, ofType(previous, 'follow').length),
      total_subscriptions: metric(ofType(events, 'sub').length, ofType(previous, 'sub').length),
      total_bits: metric(bitsTotal(events), bitsTotal(previous)),
    }
    metrics.avg_messages_per_day = {
      value: Math.round(metrics.messages.value * 100 / days) / 100,
      change_pct: metrics.messages.change_pct,
    }
    const daily = Array.from({ length: days }, (_, index) => {
      const date = new Date(start.getTime() + index * 86400000).toISOString().slice(0, 10)
      const items = events.filter((event) => new Date(event.occurred_at).toISOString().slice(0, 10) === date)
      return { date, label: date, items }
    })
    const subs = ofType(events, 'sub')
    const subscription_distribution = ['1000', '2000', '3000'].map((code, index) => ({
      tier: `Tier ${index + 1}`, tier_code: code, count: subs.filter((event) => event.tier === code).length,
    }))
    const unknownTiers = subs.filter((event) => !['1000', '2000', '3000'].includes(event.tier)).length
    if (unknownTiers) subscription_distribution.push({ tier: 'Unknown tier', tier_code: null, count: unknownTiers })
    const gifts = ofType(events, 'gifting_sub')
    const quantitiesKnown = gifts.every((event) => event.gift_total != null)
    const totalGifted = quantitiesKnown ? gifts.reduce((sum, event) => sum + event.gift_total, 0) : null
    const gifters = new Map()
    for (const gift of gifts) {
      if (gift.user_id && gift.user_name && gift.is_anonymous === false && gift.gift_total != null) {
        const entry = gifters.get(gift.user_id) || { name: gift.user_name, total: 0 }
        entry.total += gift.gift_total
        gifters.set(gift.user_id, entry)
      }
    }
    const ranked = [...gifters.entries()].sort((a, b) => b[1].total - a[1].total || a[0].localeCompare(b[0]))
    const top = quantitiesKnown && ranked.length ? ranked[0][1] : null
    const summary = (date) => {
      const items = events.filter((event) => new Date(event.occurred_at).toISOString().slice(0, 10) === date)
      return {
        messages: ofType(items, 'message').length, events: items.length,
        bits: bitsTotal(items), subscriptions: ofType(items, 'sub').length, follows: ofType(items, 'follow').length,
      }
    }
    const newest = (items) => [...items].sort((a, b) => new Date(b.occurred_at) - new Date(a.occurred_at) || (b.event_id || 0) - (a.event_id || 0))
    const dailyDiffs = mockFollowerDailyChanges.filter(
      (c) => c.broadcaster_id === broadcaster_id && new Date(c.occurred_at) >= start && new Date(c.occurred_at) <= asOf,
    )
    const eventFollows = ofType(events, 'follow').map(({ user_id, user_name, occurred_at }) => ({ user_id, user_name, occurred_at }))
    const diffFollows = dailyDiffs
      .filter((c) => c.change_type === 'followed')
      .map(({ user_id, user_name, occurred_at }) => ({ user_id, user_name, occurred_at }))
    const newFollowers = newest(eventFollows.length ? eventFollows : diffFollows)
    const lostFollowers = newest(
      dailyDiffs
        .filter((c) => c.change_type === 'unfollowed')
        .map(({ user_id, user_name, occurred_at }) => ({ user_id, user_name, occurred_at })),
    )
    return {
      broadcaster_id,
      period,
      metrics,
      daily_messages: daily.map(({ date, label, items }) => ({ date, label, count: ofType(items, 'message').length })),
      daily_follows: daily.map(({ date, label, items }) => ({ date, label, count: ofType(items, 'follow').length })),
      daily_bits: daily.map(({ date, label, items }) => ({ date, label, bits: bitsTotal(items) })),
      event_distribution: ['message', 'follow', 'sub', 'gifting_sub', 'cheer'].map((event_type) => ({
        event_type, count: ofType(events, event_type).length,
      })),
      subscription_distribution,
      gift_stats: {
        total_gifted: totalGifted,
        top_gifter: top?.name ?? null,
        top_gifter_count: top?.total ?? null,
        avg_gift_batch: gifts.length && quantitiesKnown ? Math.round(totalGifted * 100 / gifts.length) / 100 : null,
      },
      today: summary(asOf.toISOString().slice(0, 10)),
      yesterday: summary(new Date(asOf.getTime() - 86400000).toISOString().slice(0, 10)),
      follower_changes: {
        broadcaster_id, period,
        new_count: newFollowers.length, lost_count: lostFollowers.length,
        net_change: newFollowers.length - lostFollowers.length,
        new_followers: newFollowers, lost_followers: lostFollowers,
      },
    }
  },

  async getFollowerChanges(params = {}) {
    const overview = await this.getAnalyticsOverview(params)
    return overview.follower_changes
  },

  async getStreamTimeline(streamId = 'st_101') {
    const stream = mockStreams.find((s) => s.stream_id === streamId) || mockStreams[0]
    const rawBuckets = [
      { bucket_label: '00:00', messages: 180, replies: 24, cheer_bits: 300, subs_and_gifts: 3, is_highlight: false, note: '開播暖場' },
      { bucket_label: '00:30', messages: 340, replies: 58, cheer_bits: 1200, subs_and_gifts: 6, is_highlight: false, note: '' },
      { bucket_label: '01:00', messages: 790, replies: 196, cheer_bits: 5800, subs_and_gifts: 18, is_highlight: true, note: '🔥 1v3 Clutch 逆轉高光' },
      { bucket_label: '01:30', messages: 510, replies: 92, cheer_bits: 1900, subs_and_gifts: 5, is_highlight: false, note: '' },
      { bucket_label: '02:00', messages: 640, replies: 145, cheer_bits: 3900, subs_and_gifts: 12, is_highlight: true, note: '🔥 聯動隊友雙殺精華' },
      { bucket_label: '02:30', messages: 460, replies: 74, cheer_bits: 900, subs_and_gifts: 4, is_highlight: false, note: '' },
      { bucket_label: '03:00', messages: 500, replies: 88, cheer_bits: 500, subs_and_gifts: 2, is_highlight: false, note: '下播感謝時間' },
    ]
    const buckets = rawBuckets.map((b) => ({
      ...b,
      cheers_bits: b.cheer_bits,
      subs_and_follows: b.subs_and_gifts,
      highlight_note: b.is_highlight ? b.note : null,
    }))
    return { stream, buckets }
  },

  async getTagPerformance({ broadcaster_id = 'u_streamer_abc' } = {}) {
    return {
      broadcaster_id,
      tag_comparison: [
        { tag_name: '聯動合作', stream_count: 6, avg_messages_per_hour: 1120, msgs_per_hour: 1120, reply_rate_pct: 22.4, avg_bits: 13800, bits_total: 82800, avg_new_subs: 38, subs_gained: 228 },
        { tag_name: '觀眾同樂', stream_count: 8, avg_messages_per_hour: 960, msgs_per_hour: 960, reply_rate_pct: 26.8, avg_bits: 9400, bits_total: 75200, avg_new_subs: 27, subs_gained: 216 },
        { tag_name: '耐久挑戰', stream_count: 5, avg_messages_per_hour: 840, msgs_per_hour: 840, reply_rate_pct: 17.5, avg_bits: 11200, bits_total: 56000, avg_new_subs: 31, subs_gained: 155 },
        { tag_name: '工商推廣', stream_count: 4, avg_messages_per_hour: 710, msgs_per_hour: 710, reply_rate_pct: 14.2, avg_bits: 6800, bits_total: 27200, avg_new_subs: 19, subs_gained: 76 },
      ],
      category_comparison: [
        { category: 'Apex Legends', stream_count: 11, avg_messages_per_hour: 1050, msgs_per_hour: 1050, avg_bits: 12400, bits_total: 136400, subs_gained: 352 },
        { category: 'Valorant', stream_count: 7, avg_messages_per_hour: 930, msgs_per_hour: 930, avg_bits: 10100, bits_total: 70700, subs_gained: 196 },
        { category: 'Elden Ring', stream_count: 5, avg_messages_per_hour: 780, msgs_per_hour: 780, avg_bits: 7900, bits_total: 39500, subs_gained: 110 },
      ],
    }
  },

  async getTopInteractors({ broadcaster_id = 'u_streamer_abc' } = {}) {
    return {
      broadcaster_id,
      items: [
        { rank: 1, user_id: 'u_viewer_03', user_name: 'viewer_03', messages: 428, replies_sparked: 94, replies_sent: 94, total_bits: 12500, bits_cheered: 12500, gifted_subs: 15, interaction_score: 982 },
        { rank: 2, user_id: 'u_viewer_01', user_name: 'viewer_01', messages: 392, replies_sparked: 81, replies_sent: 81, total_bits: 6400, bits_cheered: 6400, gifted_subs: 10, interaction_score: 845 },
        { rank: 3, user_id: 'u_viewer_04', user_name: 'viewer_04', messages: 165, replies_sparked: 32, replies_sent: 32, total_bits: 18000, bits_cheered: 18000, gifted_subs: 35, interaction_score: 810 },
        { rank: 4, user_id: 'u_viewer_02', user_name: 'viewer_02', messages: 284, replies_sparked: 59, replies_sent: 59, total_bits: 3200, bits_cheered: 3200, gifted_subs: 5, interaction_score: 620 },
      ],
    }
  },

  async getBehaviorInsights({ broadcaster_id = 'u_streamer_abc' } = {}) {
    const trending = mockSearchLogs.slice(0, 5)
    const threads = [
      { root_event_id: 501, preview: 'Did you see that play?', author: 'streamer_abc', view_count: 89 },
      { root_event_id: 503, preview: "Let's gooooo! clutch moment!", author: 'viewer_02', view_count: 54 },
    ]
    return {
      broadcaster_id,
      source: 'MongoDB Aggregation (Mock Preview)',
      top_searched_keywords: trending,
      trending_searches: trending,
      most_viewed_threads: threads,
      hot_threads: threads,
    }
  },

  async getAnalyticsInteractions({ broadcaster_id = 'u_streamer_abc' } = {}) {
    const [tagPerf, topInteractors, behavior] = await Promise.all([
      this.getTagPerformance({ broadcaster_id }),
      this.getTopInteractors({ broadcaster_id }),
      this.getBehaviorInsights({ broadcaster_id }),
    ])
    return {
      broadcaster_id,
      tag_comparison: tagPerf.tag_comparison,
      category_comparison: tagPerf.category_comparison,
      top_interactors: topInteractors.items,
      behavior_insights: behavior,
      trending_searches: behavior.trending_searches,
      hot_threads: behavior.hot_threads,
    }
  },
}
