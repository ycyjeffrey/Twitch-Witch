<script setup>
import { onMounted, computed } from 'vue'
import { api } from './api'
import { useSession } from './composables/useSession'
import SidebarNav from './components/SidebarNav.vue'

import DashboardView from './views/DashboardView.vue'
import MessageSearchView from './views/MessageSearchView.vue'
import EventSearchView from './views/EventSearchView.vue'
import CollectionsView from './views/CollectionsView.vue'
import KeywordTrackingView from './views/KeywordTrackingView.vue'
import AnalyticsView from './views/AnalyticsView.vue'
import StreamManagementView from './views/StreamManagementView.vue'

const { state, sessionReady, isBroadcasterAuthorized, initializeSession, resolvePageForRole, resolveRoleForAuth } = useSession()

const views = {
  dashboard: DashboardView,
  messages: MessageSearchView,
  events: EventSearchView,
  collections: CollectionsView,
  keywords: KeywordTrackingView,
  analytics: AnalyticsView,
  streams: StreamManagementView,
}

const currentViewComponent = computed(() => {
  const isBc = isBroadcasterAuthorized.value
  const effectiveRole = resolveRoleForAuth(state.role, state.authenticated, isBc)
  return views[resolvePageForRole(effectiveRole, state.currentPage, state.authenticated, isBc)] || MessageSearchView
})
// Identity changes discard the old page instance, including any pending responses.
const identityKey = computed(() => {
  const isBc = isBroadcasterAuthorized.value
  return JSON.stringify([
    state.authenticated,
    isBc,
    resolveRoleForAuth(state.role, state.authenticated, isBc),
    state.broadcasterId,
    state.viewerUserId,
  ])
})

function loadIdentities() {
  return initializeSession(api.getUsers, api.getAuthMe)
}

onMounted(loadIdentities)
</script>

<template>
  <div class="min-h-screen bg-[#0E0E12] text-zinc-100 flex">
    <SidebarNav v-if="sessionReady" />

    <main class="flex-1 min-w-0 p-6 md:p-8 lg:p-10 overflow-y-auto max-h-screen">
      <div class="max-w-7xl mx-auto">
        <component v-if="sessionReady" :is="currentViewComponent" :key="identityKey" />
        <section v-else class="rounded-xl border border-zinc-800 bg-[#13131A] p-6" aria-live="polite">
          <p v-if="state.identityStatus === 'idle' || state.identityStatus === 'loading'" role="status">
            Loading identities…
          </p>
          <template v-else>
            <p role="alert" class="text-rose-200">
              {{ state.identityError || 'Please select a valid channel and user before loading page data.' }}
            </p>
            <button
              type="button"
              class="mt-4 rounded-lg bg-[#9146FF] px-4 py-2 text-sm font-medium"
              @click="loadIdentities"
            >
              Retry
            </button>
          </template>
        </section>
      </div>
    </main>

    <!-- Global Toast Notification -->
    <div
      v-if="state.toast"
      class="fixed bottom-5 right-5 z-50 px-4 py-3 rounded-xl shadow-2xl border text-sm font-medium transition"
      :class="{
        'bg-emerald-950/95 border-emerald-500/50 text-emerald-200': state.toast.type === 'success',
        'bg-rose-950/95 border-rose-500/50 text-rose-200': state.toast.type === 'error',
        'bg-[#1C1C24]/95 border-purple-500/40 text-zinc-100': state.toast.type === 'info',
      }"
    >
      {{ state.toast.message }}
    </div>
  </div>
</template>
