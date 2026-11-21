import { mockApi } from './mockData'

// On feat/frontend, default to 'mock' so UI runs standalone.
// In feat/integrate-fe-be, we flip default to 'http' pointing at FastAPI.
const API_MODE = import.meta.env.VITE_API_MODE || 'mock'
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
      detail = err.detail || detail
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

  getStreams: (params) =>
    API_MODE === 'mock' ? mockApi.getStreams(params) : http(`/streams${qs(params)}`),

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

  getAnalyticsOverview: (params) =>
    API_MODE === 'mock'
      ? mockApi.getAnalyticsOverview(params)
      : http(`/analytics/overview${qs(params)}`),

  getFollowerChanges: async (params) => {
    if (API_MODE === 'mock') return mockApi.getFollowerChanges(params)
    const res = await http(`/analytics/overview${qs(params)}`)
    return res.follower_changes || res
  },

  getStreamTimeline: (streamId, params) =>
    API_MODE === 'mock'
      ? mockApi.getStreamTimeline(streamId)
      : http(`/analytics/stream-timeline/${streamId}${qs(params)}`),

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
      tag_comparison: tagPerf.tag_comparison || [],
      category_comparison: tagPerf.category_comparison || [],
      top_interactors: topInteractors.items || [],
      behavior_insights: behavior,
      trending_searches: behavior.trending_searches || behavior.top_searched_keywords || [],
      hot_threads: behavior.hot_threads || behavior.most_viewed_threads || [],
    }
  },

  simulateEvent: (body) =>
    API_MODE === 'mock'
      ? mockApi.simulateEvent(body)
      : http('/simulator/emit', { method: 'POST', body: JSON.stringify(body) }),
}
