import { mockApi } from './mockData'

// Default to 'http' pointing at FastAPI; set VITE_API_MODE=mock for standalone preview.
const API_MODE = import.meta.env.VITE_API_MODE || 'http'
const API_BASE = import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? 'http://localhost:8000/api' : '/api')

async function http(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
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
    const error = new Error(detail)
    error.status = res.status
    throw error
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
  getAdminBroadcasters: () =>
    API_MODE === 'mock' ? mockApi.getAdminBroadcasters() : http('/admin/broadcasters'),
  syncFollowers: (broadcasterId = null) =>
    API_MODE === 'mock'
      ? mockApi.syncFollowers(broadcasterId)
      : http(`/admin/sync-followers${qs({ broadcaster_id: broadcasterId })}`, { method: 'POST' }),
  getAuthMe: () => (API_MODE === 'mock' ? mockApi.getAuthMe() : http('/auth/me')),
  getTwitchLoginUrl: () => `${API_BASE}/auth/twitch/login`,
  getBroadcasterAuthorizeUrl: () => `${API_BASE}/auth/twitch/authorize-broadcaster`,
  revokeBroadcaster: () =>
    API_MODE === 'mock' ? mockApi.revokeBroadcaster() : http('/auth/broadcaster/revoke', { method: 'POST' }),
  revokeAllAuth: () =>
    API_MODE === 'mock' ? mockApi.revokeAllAuth() : http('/auth/revoke', { method: 'POST' }),
  logout: () => (API_MODE === 'mock' ? mockApi.logout() : http('/auth/logout', { method: 'POST' })),
  syncEventSub: () => (API_MODE === 'mock' ? mockApi.syncEventSub() : http('/auth/eventsub/sync', { method: 'POST' })),
  loginMockAdmin: () =>
    API_MODE === 'mock' ? mockApi.loginMockAdmin() : http('/auth/mock/login', { method: 'POST' }),
  emitMockEvent: (body) =>
    API_MODE === 'mock'
      ? mockApi.emitMockEvent(body)
      : http('/simulator/emit', { method: 'POST', body: JSON.stringify(body) }),
  loginMockTwitch: () => mockApi.loginMockTwitch(),
  authorizeMockBroadcaster: () => mockApi.authorizeMockBroadcaster(),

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

  getEventInitiators: (params) =>
    API_MODE === 'mock'
      ? mockApi.getEventInitiators(params)
      : http(`/events/initiators${qs(params)}`),

  searchUsers: (params) =>
    API_MODE === 'mock' ? mockApi.searchUsers(params) : http(`/users/search${qs(params)}`),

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

  getAnalyticsOverview: (params) =>
    API_MODE === 'mock'
      ? mockApi.getAnalyticsOverview(params)
      : http(`/analytics/overview${qs(params)}`),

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
    const [tagPerf, topInteractors] = await Promise.all([
      http(`/analytics/tag-performance${qs(params)}`),
      http(`/analytics/top-interactors${qs(params)}`),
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
    }
  },
}
