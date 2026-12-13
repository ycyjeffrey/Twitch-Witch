import { reactive, computed, ref, watch, onBeforeUnmount } from 'vue'

export const GUEST_PAGES = Object.freeze(['messages'])

export const ROLE_PAGES = Object.freeze({
  guest: GUEST_PAGES,
  broadcaster: Object.freeze(['dashboard', 'messages', 'events', 'analytics', 'streams']),
  viewer: Object.freeze(['messages', 'events', 'collections', 'keywords']),
  admin: Object.freeze(['admin', 'dashboard', 'messages', 'events', 'analytics', 'streams']),
})

export const DEFAULT_ROLE_PAGE = Object.freeze({
  guest: 'messages',
  broadcaster: 'dashboard',
  viewer: 'messages',
  admin: 'admin',
})

export function isRoleAllowed(role, authenticated, isBroadcaster = false, isAdmin = false) {
  if (role === 'viewer') return true
  if (role === 'broadcaster') return Boolean(authenticated && isBroadcaster)
  if (role === 'admin') return Boolean(authenticated && isAdmin)
  return false
}

export function resolveRoleForAuth(role, authenticated, isBroadcaster = false, isAdmin = false) {
  if (role === 'admin' && Boolean(authenticated && isAdmin)) return 'admin'
  if (role === 'broadcaster' && Boolean(authenticated && isBroadcaster)) return 'broadcaster'
  return 'viewer'
}

export function isPageAllowed(role, page, authenticated = true, isBroadcaster = false, isAdmin = false) {
  if (!authenticated) {
    return GUEST_PAGES.includes(page)
  }
  if (role === 'admin' && isAdmin) {
    return ROLE_PAGES.admin.includes(page)
  }
  if (role === 'broadcaster' && isBroadcaster) {
    return ROLE_PAGES.broadcaster.includes(page)
  }
  return ROLE_PAGES.viewer.includes(page)
}

export function resolvePageForRole(role, page, authenticated = true, isBroadcaster = false, isAdmin = false) {
  if (isPageAllowed(role, page, authenticated, isBroadcaster, isAdmin)) return page
  if (role === 'admin' && authenticated && isAdmin) {
    return DEFAULT_ROLE_PAGE.admin
  }
  if (role === 'broadcaster' && authenticated && isBroadcaster) {
    return DEFAULT_ROLE_PAGE.broadcaster
  }
  return DEFAULT_ROLE_PAGE.viewer
}

const state = reactive({
  currentPage: 'messages',
  role: 'viewer', // 'broadcaster' | 'viewer' | 'admin'
  authenticated: false,
  authUser: null,
  isAdmin: false,
  mockMode: false,
  devLoginEnabled: false,
  mockDrawerOpen: false,
  twitchConfigured: false,
  twitchConnectionsUrl: 'https://www.twitch.tv/settings/connections',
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
    const isBc = Boolean(state.authUser?.is_broadcaster)
    const isAdm = Boolean(state.authenticated && state.isAdmin)
    const effectiveRole = resolveRoleForAuth(role, state.authenticated, isBc, isAdm)
    if (state.role !== effectiveRole) {
      state.role = effectiveRole
      return
    }
    const nextPage = resolvePageForRole(effectiveRole, state.currentPage, state.authenticated, isBc, isAdm)
    if (state.currentPage !== nextPage) {
      state.currentPage = nextPage
    }
  },
  { flush: 'sync' },
)
watch(
  () => [state.authenticated, Boolean(state.authUser?.is_broadcaster), Boolean(state.isAdmin)],
  ([authenticated, isBc, isAdm]) => {
    if (!authenticated || !isBc) {
      state.eventsubStatus = ''
    }
    const effectiveAdmin = Boolean(authenticated && isAdm)
    const effectiveRole = resolveRoleForAuth(state.role, authenticated, isBc, effectiveAdmin)
    if (state.role !== effectiveRole) {
      state.role = effectiveRole
    }
    const nextPage = resolvePageForRole(effectiveRole, state.currentPage, authenticated, isBc, effectiveAdmin)
    if (state.currentPage !== nextPage) {
      state.currentPage = nextPage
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
  const isBroadcasterAuthorized = computed(() => Boolean(state.authenticated && state.authUser?.is_broadcaster))
  const isAdmin = computed(() => Boolean(state.authenticated && state.isAdmin))
  const isAdminInspecting = computed(
    () => isAdmin.value && state.role === 'admin' && Boolean(state.broadcasterId),
  )
  const isAdminInspectingOther = computed(
    () => isAdminInspecting.value && state.broadcasterId !== state.authUser?.user_id,
  )
  const sessionReady = computed(() => state.identityStatus === 'ready')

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
    if (!Array.isArray(users)) {
      throw new Error('The server returned an invalid user list.')
    }
    if (users.some((u) => !u || typeof u.user_id !== 'string' || !u.user_id.trim()
      || typeof u.is_broadcaster !== 'boolean')
      || new Set(users.map((u) => u.user_id)).size !== users.length) {
      throw new Error('The server returned an invalid user list.')
    }
    state.users = users
    state.identityError = ''
    state.identityStatus = 'ready'
  }

  function setAuth(authData, { switchToBroadcaster = false, switchToAdmin = false } = {}) {
    const previousRole = state.role
    state.authenticated = Boolean(authData?.authenticated && authData?.user)
    state.authUser = state.authenticated ? authData.user : null
    state.isAdmin = Boolean(state.authenticated && authData?.is_admin)
    if (authData && Object.prototype.hasOwnProperty.call(authData, 'mock_mode')) {
      state.mockMode = Boolean(authData.mock_mode)
    } else if (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_MODE === 'mock') {
      state.mockMode = true
    }
    if (authData && Object.prototype.hasOwnProperty.call(authData, 'dev_login_enabled')) {
      state.devLoginEnabled = Boolean(authData.dev_login_enabled || state.mockMode)
    } else if (authData && Object.prototype.hasOwnProperty.call(authData, 'mock_mode')) {
      state.devLoginEnabled = Boolean(authData.mock_mode)
    } else if (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_MODE === 'mock') {
      state.devLoginEnabled = true
    }
    state.twitchConfigured = Boolean(authData?.twitch_configured)
    if (authData?.twitch_connections_url) {
      state.twitchConnectionsUrl = authData.twitch_connections_url
    }

    if (state.authenticated && state.authUser) {
      const isBc = Boolean(state.authUser.is_broadcaster)
      const isAdm = state.isAdmin
      const uid = typeof state.authUser.user_id === 'string' ? state.authUser.user_id.trim() : ''
      state.viewerUserId = uid
      if (isAdm && state.role === 'admin' && state.broadcasterId) {
        if (!isBc && state.broadcasterId === uid) {
          state.broadcasterId = ''
          state.currentPage = 'admin'
        }
      } else {
        state.broadcasterId = isBc ? uid : ''
      }

      if (uid) {
        const idx = state.users.findIndex((u) => u.user_id === uid)
        if (idx >= 0) {
          const existing = state.users[idx]
          state.users[idx] = {
            ...existing,
            ...state.authUser,
            is_broadcaster: isBc,
          }
        } else {
          state.users = [
            {
              user_login: state.authUser.user_login || state.authUser.user_name || uid,
              user_name: state.authUser.user_name || state.authUser.user_login || uid,
              collection_status: state.authUser.collection_status ?? (isBc ? 'active' : null),
              ...state.authUser,
              is_broadcaster: isBc,
            },
            ...state.users,
          ]
        }
      }

      if (state.authenticated && state.isAdmin && switchToAdmin) {
        state.role = 'admin'
        state.broadcasterId = ''
        state.currentPage = 'admin'
      } else if (isBc && switchToBroadcaster) {
        state.broadcasterId = uid
        state.role = 'broadcaster'
        state.currentPage = 'dashboard'
      } else if (!isBc && previousRole === 'broadcaster') {
        state.role = isAdm ? 'admin' : 'viewer'
        if (isAdm) {
          state.broadcasterId = ''
        }
        state.eventsubStatus = ''
        state.currentPage = resolvePageForRole(state.role, state.currentPage, true, false, isAdm)
      }
    } else {
      state.isAdmin = false
      state.viewerUserId = ''
      state.broadcasterId = ''
      state.eventsubStatus = ''
      state.role = 'viewer'
      state.currentPage = resolvePageForRole('viewer', state.currentPage, false, false, false)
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
    if (code === 'login_required') {
      return 'Please login with Twitch first before authorizing Broadcaster access.'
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
          is_admin: state.isAdmin,
          twitch_configured: state.twitchConfigured,
          mock_mode: state.mockMode,
          dev_login_enabled: state.devLoginEnabled,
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
      const isBc = Boolean(authData?.authenticated && authData?.user?.is_broadcaster)
      const switchToBroadcaster = Boolean(
        isBc && (authParam === 'success' || authParam === 'broadcaster_authorized'),
      )
      setAuth(authData, { switchToBroadcaster })

      if (authErrorParam) {
        notify(formatAuthError(authErrorParam), 'error')
      } else if (authParam === 'broadcaster_authorized' && state.authenticated && state.authUser) {
        state.eventsubStatus = eventsubParam || ''
        const name = state.authUser.user_name || state.authUser.user_login || 'Broadcaster'
        if (eventsubParam === 'subscribed') {
          notify(`Broadcaster authorized for ${name}! EventSub live.`, 'success')
        } else if (eventsubParam === 'skipped_non_https') {
          notify(`Broadcaster authorized for ${name}! (EventSub requires HTTPS)`, 'success')
        } else {
          notify(`Broadcaster authorized for ${name}!`, 'success')
        }
      } else if (authParam === 'success' && state.authenticated && state.authUser) {
        const name = state.authUser.user_name || state.authUser.user_login || 'User'
        if (state.authUser.is_broadcaster) {
          state.eventsubStatus = eventsubParam || ''
          notify(`Welcome back, ${name}! Broadcaster tools are unlocked.`, 'success')
        } else {
          notify(`Welcome, ${name}! Collections & Keyword Tracking unlocked.`, 'success')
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
    if (nextRole !== 'broadcaster' && nextRole !== 'viewer' && nextRole !== 'admin') return
    const isBc = isBroadcasterAuthorized.value
    const isAdm = isAdmin.value
    const effectiveRole = isRoleAllowed(nextRole, state.authenticated, isBc, isAdm) ? nextRole : 'viewer'
    if (effectiveRole === 'broadcaster' && state.authUser?.user_id) {
      state.broadcasterId = state.authUser.user_id
    }
    state.role = effectiveRole
    if (effectiveRole === 'admin') {
      state.broadcasterId = ''
      state.currentPage = 'admin'
      return
    }
    const allowedPage = resolvePageForRole(effectiveRole, state.currentPage, state.authenticated, isBc, isAdm)
    if (state.currentPage !== allowedPage) {
      state.currentPage = allowedPage
    }
  }

  function inspectBroadcaster(broadcasterId, page = 'dashboard') {
    if (!isAdmin.value || !broadcasterId) return
    state.broadcasterId = String(broadcasterId)
    state.role = 'admin'
    const targetPage = ROLE_PAGES.broadcaster.includes(page) ? page : 'dashboard'
    state.currentPage = targetPage
  }

  function exitAdminInspection() {
    if (!isAdmin.value) return
    state.broadcasterId = ''
    state.role = 'admin'
    state.currentPage = 'admin'
  }

  function navigate(page, opts = {}) {
    const isBc = isBroadcasterAuthorized.value
    const isAdm = isAdmin.value
    const effectiveRole = resolveRoleForAuth(state.role, state.authenticated, isBc, isAdm)
    if (state.role !== effectiveRole) {
      state.role = effectiveRole
    }
    if (effectiveRole === 'admin' && page !== 'admin' && !state.broadcasterId) {
      state.currentPage = 'admin'
      return
    }
    const targetPage = resolvePageForRole(effectiveRole, page, state.authenticated, isBc, isAdm)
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

  function openMockDrawer() {
    state.mockDrawerOpen = true
  }

  function closeMockDrawer() {
    state.mockDrawerOpen = false
  }

  function toggleMockDrawer() {
    state.mockDrawerOpen = !state.mockDrawerOpen
  }

  return {
    state,
    broadcasters,
    viewers,
    activeBroadcaster,
    activeViewer,
    isBroadcasterAuthorized,
    isAdmin,
    isAdminInspecting,
    isAdminInspectingOther,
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
    inspectBroadcaster,
    exitAdminInspection,
    navigate,
    notify,
    triggerRefresh,
    openMockDrawer,
    closeMockDrawer,
    toggleMockDrawer,
  }
}
