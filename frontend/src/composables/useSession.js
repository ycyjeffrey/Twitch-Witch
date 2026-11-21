import { reactive, computed } from 'vue'

const state = reactive({
  currentPage: 'dashboard',
  role: 'broadcaster', // 'broadcaster' | 'viewer'
  viewerUserId: 'u_viewer_01',
  broadcasterId: 'u_streamer_abc',
  selectedStreamIdForTimeline: 'st_101',
  analyticsSubTab: 'overview',
  messageSearchKeyword: '',
  messageSearchBroadcasterId: '',
  users: [
    {
      user_id: 'u_streamer_abc',
      user_login: 'streamer_abc',
      user_name: 'streamer_abc',
      is_broadcaster: true,
      collection_status: 'active',
    },
    {
      user_id: 'u_streamer_xyz',
      user_login: 'streamer_xyz',
      user_name: 'streamer_xyz',
      is_broadcaster: true,
      collection_status: 'active',
    },
    {
      user_id: 'u_viewer_01',
      user_login: 'viewer_01',
      user_name: 'viewer_01',
      is_broadcaster: false,
      collection_status: null,
    },
    {
      user_id: 'u_viewer_02',
      user_login: 'viewer_02',
      user_name: 'viewer_02',
      is_broadcaster: false,
      collection_status: null,
    },
    {
      user_id: 'u_viewer_03',
      user_login: 'viewer_03',
      user_name: 'viewer_03',
      is_broadcaster: false,
      collection_status: null,
    },
  ],
  refreshTick: 0,
  toast: null,
})

let toastTimer = null

export function useSession() {
  const broadcasters = computed(() => state.users.filter((u) => u.is_broadcaster))
  const viewers = computed(() => state.users)
  const activeBroadcaster = computed(
    () => broadcasters.value.find((b) => b.user_id === state.broadcasterId) || broadcasters.value[0]
  )
  const activeViewer = computed(
    () => state.users.find((u) => u.user_id === state.viewerUserId) || state.users[0]
  )

  function setUsers(users) {
    if (Array.isArray(users) && users.length > 0) {
      state.users = users
      if (!users.some((u) => u.user_id === state.broadcasterId && u.is_broadcaster)) {
        const firstBc = users.find((u) => u.is_broadcaster)
        if (firstBc) state.broadcasterId = firstBc.user_id
      }
      if (!users.some((u) => u.user_id === state.viewerUserId)) {
        state.viewerUserId = users[0].user_id
      }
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
    setUsers,
    navigate,
    notify,
    triggerRefresh,
  }
}
