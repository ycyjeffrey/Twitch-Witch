import { reactive, computed, ref, watch, onBeforeUnmount } from 'vue'

export const ROLE_PAGES = Object.freeze({
  broadcaster: Object.freeze(['dashboard', 'messages', 'events', 'analytics', 'streams']),
  viewer: Object.freeze(['messages', 'events', 'collections', 'keywords']),
})

export const DEFAULT_ROLE_PAGE = Object.freeze({
  broadcaster: 'dashboard',
  viewer: 'messages',
})

export function isPageAllowed(role, page) {
  return Boolean(ROLE_PAGES[role]?.includes(page))
}

export function resolvePageForRole(role, page) {
  if (isPageAllowed(role, page)) return page
  return DEFAULT_ROLE_PAGE[role] || DEFAULT_ROLE_PAGE.viewer
}

export function isRoleAllowed(role, authenticated) {
  if (role === 'viewer') return true
  if (role === 'broadcaster') return Boolean(authenticated)
  return false
}

export function resolveRoleForAuth(role, authenticated) {
  return role === 'broadcaster' && Boolean(authenticated) ? 'broadcaster' : 'viewer'
}

const state = reactive({
  currentPage: 'messages',
  role: 'viewer', // 'broadcaster' | 'viewer'
  authenticated: false,
  authUser: null,
  twitchConfigured: false,
  eventsubStatus: '',
  viewerUserId: '',
  broadcasterId: '',
  selectedStreamIdForTimeline: 'st_101',
  analyticsSubTab: 'overview',
  messageSearchKeyword: '',
  messageSearchBroadcasterId: '',
  users: [],
  identityStatus: 'idle',
  identityError: '',
  refreshTick: 0,
  toast: null,
})

let toastTimer = null
let identityRequest = 0
const retainedPageDrafts = new Map()
watch(() => state.currentPage, () => retainedPageDrafts.clear(), { flush: 'sync' })
watch(
  () => state.role,
  (role) => {
    const effectiveRole = resolveRoleForAuth(role, state.authenticated)
    if (state.role !== effectiveRole) {
      state.role = effectiveRole
      return
    }
    const nextPage = resolvePageForRole(effectiveRole, state.currentPage)
    if (state.currentPage !== nextPage) {
      state.currentPage = nextPage
    }
  },
  { flush: 'sync' },
)
watch(
  () => state.authenticated,
  (authenticated) => {
    if (!authenticated) {
      state.eventsubStatus = ''
      if (state.role !== 'viewer') {
        state.role = 'viewer'
      }
      const nextPage = resolvePageForRole('viewer', state.currentPage)
      if (state.currentPage !== nextPage) {
        state.currentPage = nextPage
      }
    }
  },
  { flush: 'sync' },
)

export function useSession() {
  const broadcasters = computed(() => state.users.filter((u) => u.is_broadcaster))
  const viewers = computed(() => state.users)
  const activeBroadcaster = computed(
    () => broadcasters.value.find((b) => b.user_id === state.broadcasterId)
  )
  const activeViewer = computed(
    () => state.users.find((u) => u.user_id === state.viewerUserId)
  )
  const sessionReady = computed(
    () => state.identityStatus === 'ready' && !!activeBroadcaster.value && !!activeViewer.value
  )

  function usePageDraft(page, defaults) {
    const draft = ref(retainedPageDrafts.get(page) || defaults)
    // Snapshot only input, so pending work in the old page cannot mutate the new draft.
    onBeforeUnmount(() => {
      if (state.currentPage === page) {
        retainedPageDrafts.set(page, JSON.parse(JSON.stringify(draft.value)))
      }
    })
    return draft
  }

  function setUsers(users) {
    if (!Array.isArray(users) || users.length === 0) {
      throw new Error('No users are available. Please retry after users have been loaded on the server.')
    }
    if (users.some((u) => !u || typeof u.user_id !== 'string' || !u.user_id.trim()
      || typeof u.is_broadcaster !== 'boolean')
      || new Set(users.map((u) => u.user_id)).size !== users.length) {
      throw new Error('The server returned an invalid user list.')
    }
    const firstBc = users.find((u) => u.is_broadcaster)
    if (!firstBc) {
      throw new Error('No broadcaster is available. Please retry after a channel has been loaded on the server.')
    }
    state.users = users
    if (!users.some((u) => u.user_id === state.broadcasterId && u.is_broadcaster)) {
      state.broadcasterId = firstBc.user_id
    }
    if (!users.some((u) => u.user_id === state.viewerUserId)) {
      const firstViewer = users.find((u) => !u.is_broadcaster) || users[0]
      state.viewerUserId = firstViewer.user_id
    }
    state.identityError = ''
    state.identityStatus = 'ready'
  }

  function setAuth(authData, { switchToBroadcaster = false } = {}) {
    state.authenticated = Boolean(authData?.authenticated)
    state.authUser = authData?.user || null
    state.twitchConfigured = Boolean(authData?.twitch_configured)

    if (state.authenticated && state.authUser) {
      const uid = state.authUser.user_id
      if (typeof uid === 'string' && uid.trim()) {
        const idx = state.users.findIndex((u) => u.user_id === uid)
        if (idx >= 0) {
          const existing = state.users[idx]
          state.users[idx] = {
            ...existing,
            ...state.authUser,
            is_broadcaster: true,
          }
        } else {
          state.users = [
            {
              user_login: state.authUser.user_login || state.authUser.user_name || uid,
              user_name: state.authUser.user_name || state.authUser.user_login || uid,
              collection_status: state.authUser.collection_status ?? 'active',
              ...state.authUser,
              is_broadcaster: true,
            },
            ...state.users,
          ]
        }
        state.broadcasterId = uid
        state.viewerUserId = uid
      }
      if (switchToBroadcaster) {
        state.role = 'broadcaster'
        state.currentPage = 'dashboard'
      }
    }

    if (!state.authenticated) {
      state.eventsubStatus = ''
      state.role = 'viewer'
      state.currentPage = resolvePageForRole('viewer', state.currentPage)
    }
  }

  function formatAuthError(code) {
    if (code === 'twitch_not_configured') {
      return 'Twitch OAuth is not configured. Please set TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in .env.'
    }
    if (code === 'access_denied') {
      return 'Twitch login was cancelled or denied.'
    }
    if (code === 'invalid_state') {
      return 'Twitch login session expired or state mismatch. Please try again.'
    }
    return `Twitch login failed (${code}).`
  }

  async function initializeUsers(getUsers) {
    const request = ++identityRequest
    state.identityStatus = 'loading'
    state.identityError = ''
    try {
      const res = await getUsers()
      if (request !== identityRequest) return
      setUsers(Array.isArray(res) ? res : res?.users ?? res?.items)
      if (state.authenticated && state.authUser) {
        setAuth({
          authenticated: state.authenticated,
          user: state.authUser,
          twitch_configured: state.twitchConfigured,
        })
      }
    } catch (err) {
      if (request !== identityRequest) return
      state.users = []
      state.broadcasterId = ''
      state.viewerUserId = ''
      state.identityStatus = 'error'
      state.identityError = err.message || 'Unable to load identities.'
      notify(state.identityError, 'error')
    }
  }

  async function initializeSession(getUsers, getAuthMe) {
    const request = ++identityRequest
    state.identityStatus = 'loading'
    state.identityError = ''

    let authParam = null
    let authErrorParam = null
    let eventsubParam = null
    if (typeof window !== 'undefined' && window.location) {
      const params = new URLSearchParams(window.location.search)
      authParam = params.get('auth')
      authErrorParam = params.get('auth_error')
      eventsubParam = params.get('eventsub')
      if (authParam !== null || authErrorParam !== null || eventsubParam !== null) {
        params.delete('auth')
        params.delete('auth_error')
        params.delete('eventsub')
        const cleanSearch = params.toString()
        const cleanUrl = `${window.location.pathname}${cleanSearch ? `?${cleanSearch}` : ''}${window.location.hash || ''}`
        window.history?.replaceState?.({}, '', cleanUrl)
      }
    }

    const authPromise = typeof getAuthMe === 'function'
      ? Promise.resolve()
        .then(() => getAuthMe())
        .catch(() => ({ authenticated: false, user: null, twitch_configured: false }))
      : Promise.resolve({ authenticated: false, user: null, twitch_configured: false })

    try {
      const [usersRes, authData] = await Promise.all([getUsers(), authPromise])
      if (request !== identityRequest) return
      setUsers(Array.isArray(usersRes) ? usersRes : usersRes?.users ?? usersRes?.items)
      const switchToBroadcaster = Boolean(authParam === 'success' && authData?.authenticated)
      setAuth(authData, { switchToBroadcaster })

      if (authErrorParam) {
        notify(formatAuthError(authErrorParam), 'error')
      } else if (authParam === 'success' && state.authenticated && state.authUser) {
        state.eventsubStatus = eventsubParam || ''
        const name = state.authUser.user_name
        if (eventsubParam === 'subscribed') {
          notify(`Welcome, ${name}! Broadcaster tools unlocked & EventSub live.`, 'success')
        } else if (eventsubParam === 'skipped_non_https') {
          notify(`Welcome, ${name}! Broadcaster tools unlocked (EventSub requires HTTPS).`, 'success')
        } else {
          notify(`Welcome, ${name}! Broadcaster tools unlocked.`, 'success')
        }
      }
    } catch (err) {
      if (request !== identityRequest) return
      state.users = []
      state.broadcasterId = ''
      state.viewerUserId = ''
      state.identityStatus = 'error'
      state.identityError = err.message || 'Unable to load identities.'
      notify(authErrorParam ? formatAuthError(authErrorParam) : state.identityError, 'error')
    }
  }

  function setRole(nextRole) {
    if (nextRole !== 'broadcaster' && nextRole !== 'viewer') return
    const effectiveRole = isRoleAllowed(nextRole, state.authenticated) ? nextRole : 'viewer'
    state.role = effectiveRole
    const allowedPage = resolvePageForRole(effectiveRole, state.currentPage)
    if (state.currentPage !== allowedPage) {
      state.currentPage = allowedPage
    }
  }

  function navigate(page, opts = {}) {
    const effectiveRole = resolveRoleForAuth(state.role, state.authenticated)
    if (state.role !== effectiveRole) {
      state.role = effectiveRole
    }
    const targetPage = resolvePageForRole(effectiveRole, page)
    state.currentPage = targetPage
    if (targetPage !== page) return
    if (opts.streamId) {
      state.selectedStreamIdForTimeline = opts.streamId
    }
    if (opts.analyticsTab) {
      state.analyticsSubTab = opts.analyticsTab
    }
    if (opts.keyword !== undefined) {
      state.messageSearchKeyword = opts.keyword
    }
    if (opts.broadcasterId !== undefined) {
      state.messageSearchBroadcasterId = opts.broadcasterId
    }
  }

  function notify(message, type = 'info') {
    state.toast = { message, type }
    if (toastTimer) clearTimeout(toastTimer)
    toastTimer = setTimeout(() => {
      state.toast = null
    }, 3200)
  }

  function triggerRefresh() {
    state.refreshTick += 1
  }

  return {
    state,
    broadcasters,
    viewers,
    activeBroadcaster,
    activeViewer,
    sessionReady,
    isPageAllowed,
    resolvePageForRole,
    isRoleAllowed,
    resolveRoleForAuth,
    usePageDraft,
    setUsers,
    setAuth,
    initializeUsers,
    initializeSession,
    setRole,
    navigate,
    notify,
    triggerRefresh,
  }
}
