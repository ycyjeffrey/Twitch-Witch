import { reactive, computed, ref, watch, onBeforeUnmount } from 'vue'

const state = reactive({
  currentPage: 'dashboard',
  role: 'broadcaster', // 'broadcaster' | 'viewer'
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
      state.viewerUserId = users[0].user_id
    }
    state.identityError = ''
    state.identityStatus = 'ready'
  }

  async function initializeUsers(getUsers) {
    const request = ++identityRequest
    state.identityStatus = 'loading'
    state.identityError = ''
    try {
      const res = await getUsers()
      if (request !== identityRequest) return
      setUsers(Array.isArray(res) ? res : res?.users ?? res?.items)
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

  function navigate(page, opts = {}) {
    state.currentPage = page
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
    usePageDraft,
    setUsers,
    initializeUsers,
    navigate,
    notify,
    triggerRefresh,
  }
}
