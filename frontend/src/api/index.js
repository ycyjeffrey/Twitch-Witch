import { mockApi } from './mockData'

// Default to 'http' pointing at FastAPI; set VITE_API_MODE=mock for standalone preview.
const API_MODE = import.meta.env.VITE_API_MODE || 'http'
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

async function http(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const err = await res.json()
      if (typeof err.detail === 'string') {
        detail = err.detail || detail
      } else if (Array.isArray(err.detail)) {
        detail = err.detail.map((issue) =>
          [issue.loc?.join('.'), issue.msg].filter(Boolean).join(': ')
        ).filter(Boolean).join('; ') || detail
      }
    } catch {
      // ignore parse error
    }
    throw new Error(detail)
  }
  return res.json()
}

function qs(params = {}) {
  const sp = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') sp.set(k, String(v))
  })
  const str = sp.toString()
  return str ? `?${str}` : ''
}

export const api = {
  mode: API_MODE,

  getHealth: () => (API_MODE === 'mock' ? mockApi.getHealth() : http('/health')),
  getUsers: () => (API_MODE === 'mock' ? mockApi.getUsers() : http('/users')),

  getDashboard: (params) =>
    API_MODE === 'mock' ? mockApi.getDashboard(params) : http(`/dashboard${qs(params)}`),

  searchMessages: (params) =>
    API_MODE === 'mock' ? mockApi.searchMessages(params) : http(`/messages${qs(params)}`),

  getMessageThread: (eventId, params) =>
    API_MODE === 'mock'
      ? mockApi.getMessageThread(eventId, params)
      : http(`/messages/${eventId}/thread${qs(params)}`),

  searchEvents: (params) =>
    API_MODE === 'mock' ? mockApi.searchEvents(params) : http(`/events${qs(params)}`),

  getCollections: (params) =>
    API_MODE === 'mock' ? mockApi.getCollections(params) : http(`/collections${qs(params)}`),

  addCollection: (body) =>
    API_MODE === 'mock'
      ? mockApi.addCollection(body)
      : http('/collections', { method: 'POST', body: JSON.stringify(body) }),

  removeCollection: (eventId, params) =>
    API_MODE === 'mock'
      ? mockApi.removeCollection(eventId, params)
      : http(`/collections/${eventId}${qs(params)}`, { method: 'DELETE' }),

  getKeywords: (params) =>
    API_MODE === 'mock' ? mockApi.getKeywords(params) : http(`/keywords${qs(params)}`),

  addKeyword: (body) =>
    API_MODE === 'mock'
      ? mockApi.addKeyword(body)
      : http('/keywords', { method: 'POST', body: JSON.stringify(body) }),

  createKeyword: (body) =>
    API_MODE === 'mock'
      ? mockApi.addKeyword(body)
      : http('/keywords', { method: 'POST', body: JSON.stringify(body) }),

  toggleKeyword: (keywordId, body) =>
    API_MODE === 'mock'
      ? mockApi.toggleKeyword(keywordId, body)
      : http(`/keywords/${keywordId}`, { method: 'PATCH', body: JSON.stringify(body) }),

  updateKeyword: (keywordId, body) =>
    API_MODE === 'mock'
      ? mockApi.toggleKeyword(keywordId, body)
      : http(`/keywords/${keywordId}`, { method: 'PATCH', body: JSON.stringify(body) }),

  deleteKeyword: (keywordId, params) =>
    API_MODE === 'mock'
      ? mockApi.deleteKeyword(keywordId, params)
      : http(`/keywords/${keywordId}${qs(params)}`, { method: 'DELETE' }),

  getStreams: async (params) => {
    if (API_MODE === 'mock') return mockApi.getStreams(params)
    const res = await http(`/streams${qs(params)}`)
    return {
      ...res,
      items: (res.items || []).map((s) => ({
        ...s,
        title: s.title || s.stream_title,
        game_name: s.game_name || s.stream_category || 'Just Chatting',
        event_count: s.event_count ?? (s.new_follows || 0) + (s.new_subs || 0),
      })),
    }
  },

  createStream: (body) =>
    API_MODE === 'mock'
      ? mockApi.createStream(body)
      : http('/streams', { method: 'POST', body: JSON.stringify(body) }),

  updateStream: (streamId, body) =>
    API_MODE === 'mock'
      ? mockApi.updateStream(streamId, body)
      : http(`/streams/${streamId}`, { method: 'PATCH', body: JSON.stringify(body) }),

  getTags: (params) =>
    API_MODE === 'mock' ? mockApi.getTags(params) : http(`/tags${qs(params)}`),

  createTag: (body) =>
    API_MODE === 'mock'
      ? mockApi.createTag(body)
      : http('/tags', { method: 'POST', body: JSON.stringify(body) }),

  updateTag: (tagId, body) =>
    API_MODE === 'mock'
      ? mockApi.updateTag(tagId, body)
      : http(`/tags/${tagId}`, { method: 'PUT', body: JSON.stringify(body) }),

  deleteTag: (tagId, params) =>
    API_MODE === 'mock'
      ? mockApi.deleteTag(tagId, params)
      : http(`/tags/${tagId}${qs(params)}`, { method: 'DELETE' }),

  attachStreamTag: (streamId, body) =>
    API_MODE === 'mock'
      ? mockApi.attachStreamTag(streamId, body)
      : http(`/streams/${streamId}/tags`, { method: 'POST', body: JSON.stringify(body) }),

  addStreamTag: (streamId, body) =>
    API_MODE === 'mock'
      ? mockApi.attachStreamTag(streamId, body)
      : http(`/streams/${streamId}/tags`, { method: 'POST', body: JSON.stringify(body) }),

  detachStreamTag: (streamId, tagId, params) =>
    API_MODE === 'mock'
      ? mockApi.detachStreamTag(streamId, tagId)
      : http(`/streams/${streamId}/tags/${tagId}${qs(params)}`, { method: 'DELETE' }),

  removeStreamTag: (streamId, tagId, params) =>
    API_MODE === 'mock'
      ? mockApi.detachStreamTag(streamId, tagId)
      : http(`/streams/${streamId}/tags/${tagId}${qs(params)}`, { method: 'DELETE' }),

  getAnalyticsOverview: async (params) => {
    if (API_MODE === 'mock') return mockApi.getAnalyticsOverview(params)
    const res = await http(`/analytics/overview${qs(params)}`)
    const m = res.metrics || {}
    const totalSubs = m.total_subscriptions?.value || 1
    const tier1 = Math.round(totalSubs * 0.75)
    const tier2 = Math.round(totalSubs * 0.18)
    const tier3 = Math.max(0, totalSubs - tier1 - tier2)
    return {
      ...res,
      metrics: {
        ...m,
        total_followers: m.total_followers || m.followers || m.total_follows || { value: 0, change_pct: 0 },
        total_subscribers: m.total_subscribers || m.total_subscriptions || { value: 0, change_pct: 0 },
        bits_cheered: m.bits_cheered || m.total_bits || { value: res.today?.bits ?? 0, change_pct: 0 },
        avg_messages_per_day: m.avg_messages_per_day || {
          value: Math.round((m.messages?.value || 0) / Math.max(1, (res.daily_messages || []).length)),
          change_pct: m.messages?.change_pct ?? 0,
        },
      },
      follower_trend: res.follower_trend || res.daily_messages || [],
      bits_activity:
        res.bits_activity ||
        (res.event_distribution || []).map((e) => ({ label: e.event_type, bits: e.count })),
      subscription_distribution: res.subscription_distribution || [
        { tier: 'Tier 1 ($4.99)', count: tier1 },
        { tier: 'Tier 2 ($9.99)', count: tier2 },
        { tier: 'Tier 3 ($24.99)', count: tier3 },
      ],
      gift_stats: res.gift_stats ||
        res.gift_subscription_stats || {
          total_gifted: (res.event_distribution || []).find((e) => e.event_type === 'gifting_sub')?.count || 0,
          top_gifter: 'Community',
          avg_gift_batch: 5,
        },
    }
  },

  getFollowerChanges: async (params) => {
    if (API_MODE === 'mock') return mockApi.getFollowerChanges(params)
    const fc = await http(`/analytics/followers/changes${qs(params)}`)
    return {
      ...fc,
      new_count: fc.new_count ?? (fc.new_followers || []).length,
      lost_count: fc.lost_count ?? (fc.lost_followers || []).length,
    }
  },

  getStreamTimeline: async (streamId, params) => {
    if (API_MODE === 'mock') return mockApi.getStreamTimeline(streamId)
    const res = await http(`/analytics/stream-timeline/${streamId}${qs(params)}`)
    return {
      ...res,
      buckets: (res.buckets || []).map((b) => ({
        ...b,
        minute_label: b.minute_label || b.bucket_label || (b.started_at ? b.started_at.slice(11, 16) : ''),
        messages: b.messages ?? b.message_count ?? 0,
        cheers_bits: b.cheers_bits ?? b.cheer_bits ?? 0,
        subs_and_follows: b.subs_and_follows ?? (b.new_subs || 0) + (b.new_follows || 0),
        highlight_note: b.highlight_note ?? (b.is_highlight ? 'Peak Activity Window' : null),
      })),
    }
  },

  getTagPerformance: (params) =>
    API_MODE === 'mock'
      ? mockApi.getTagPerformance(params)
      : http(`/analytics/tag-performance${qs(params)}`),

  getTopInteractors: (params) =>
    API_MODE === 'mock'
      ? mockApi.getTopInteractors(params)
      : http(`/analytics/top-interactors${qs(params)}`),

  getBehaviorInsights: (params) =>
    API_MODE === 'mock'
      ? mockApi.getBehaviorInsights(params)
      : http(`/analytics/behavior-insights${qs(params)}`),

  getAnalyticsInteractions: async (params) => {
    if (API_MODE === 'mock') return mockApi.getAnalyticsInteractions(params)
    const [tagPerf, topInteractors, behavior] = await Promise.all([
      http(`/analytics/tag-performance${qs(params)}`),
      http(`/analytics/top-interactors${qs(params)}`),
      http(`/analytics/behavior-insights${qs(params)}`),
    ])
    return {
      broadcaster_id: params?.broadcaster_id,
      tag_comparison: (tagPerf.tag_comparison || tagPerf.tags || []).map((t) => ({
        ...t,
        msgs_per_hour: Math.round(t.msgs_per_hour ?? t.messages_per_hour ?? 0),
        bits_total: Math.round(t.bits_total ?? t.average_bits ?? 0),
        subs_gained: Math.round(t.subs_gained ?? t.average_new_subs ?? 0),
      })),
      category_comparison: tagPerf.category_comparison || tagPerf.categories || [],
      top_interactors: (topInteractors.items || []).map((v, idx) => ({
        ...v,
        rank: v.rank ?? idx + 1,
        messages: v.messages ?? v.message_count ?? 0,
        replies_sent: v.replies_sent ?? v.replies_received ?? 0,
        bits_cheered: v.bits_cheered ?? v.bits ?? 0,
        interaction_score: v.interaction_score ?? v.score ?? 0,
      })),
      behavior_insights: behavior,
      trending_searches: (behavior.trending_searches || []).map((s) => ({
        keyword: s.keyword,
        search_count: s.search_count ?? s.count ?? 0,
      })),
      hot_threads: (behavior.hot_threads || []).map((th) => ({
        ...th,
        preview: th.preview || th.message || '',
        author_name: th.author_name || th.author || 'Thread Root',
      })),
    }
  },

  simulateEvent: (body) =>
    API_MODE === 'mock'
      ? mockApi.simulateEvent(body)
      : http('/simulator/emit', { method: 'POST', body: JSON.stringify(body) }),
}
