<script setup>
import { onMounted, computed } from 'vue'
import { Shield, ArrowLeft, Eye } from 'lucide-vue-next'
import { api } from './api'
import { useSession } from './composables/useSession'
import { useI18n } from './composables/useI18n'
import SidebarNav from './components/SidebarNav.vue'
import MockEventDrawer from './components/MockEventDrawer.vue'

import AdminOverviewView from './views/AdminOverviewView.vue'
import DashboardView from './views/DashboardView.vue'
import MessageSearchView from './views/MessageSearchView.vue'
import EventSearchView from './views/EventSearchView.vue'
import CollectionsView from './views/CollectionsView.vue'
import KeywordTrackingView from './views/KeywordTrackingView.vue'
import AnalyticsView from './views/AnalyticsView.vue'
import StreamManagementView from './views/StreamManagementView.vue'

const {
  state,
  broadcasters,
  activeBroadcaster,
  sessionReady,
  isBroadcasterAuthorized,
  isAdmin,
  isAdminInspecting,
  isAdminInspectingOther,
  initializeSession,
  inspectBroadcaster,
  exitAdminInspection,
  resolvePageForRole,
  resolveRoleForAuth,
} = useSession()

const { t } = useI18n()

const views = {
  admin: AdminOverviewView,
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
  const isAdm = isAdmin.value
  const effectiveRole = resolveRoleForAuth(state.role, state.authenticated, isBc, isAdm)
  const resolvedPage = resolvePageForRole(effectiveRole, state.currentPage, state.authenticated, isBc, isAdm)
  if (effectiveRole === 'admin' && resolvedPage !== 'admin' && !state.broadcasterId) {
    return AdminOverviewView
  }
  return views[resolvedPage] || MessageSearchView
})
// Identity changes discard the old page instance, including any pending responses.
const identityKey = computed(() => {
  const isBc = isBroadcasterAuthorized.value
  const isAdm = isAdmin.value
  return JSON.stringify([
    state.authenticated,
    isBc,
    isAdm,
    resolveRoleForAuth(state.role, state.authenticated, isBc, isAdm),
    state.broadcasterId,
    state.viewerUserId,
  ])
})

function handleQuickSwitchBroadcaster(event) {
  const nextId = event.target.value
  if (nextId) {
    inspectBroadcaster(nextId, state.currentPage === 'admin' ? 'dashboard' : state.currentPage)
  }
}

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
        <!-- Admin Inspection Banner -->
        <div
          v-if="sessionReady && isAdminInspecting && state.currentPage !== 'admin'"
          class="mb-6 px-4 py-3 rounded-2xl bg-amber-500/10 border border-amber-500/35 flex flex-wrap items-center justify-between gap-3"
        >
          <div class="flex flex-wrap items-center gap-2.5 min-w-0">
            <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/20 text-amber-300 text-xs font-semibold">
              <Shield class="w-3.5 h-3.5" />
              {{ t('app.adminInspection') }}
            </span>
            <span class="text-sm text-zinc-200 truncate">
              {{ t('app.viewing') }}
              <strong class="text-white">
                {{ activeBroadcaster?.user_name || activeBroadcaster?.user_login || state.broadcasterId }}
              </strong>
              <span v-if="activeBroadcaster?.user_login" class="text-zinc-400 text-xs ml-1">
                (@{{ activeBroadcaster.user_login }})
              </span>
            </span>
            <span
              v-if="isAdminInspectingOther"
              class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-zinc-800 border border-zinc-700 text-[11px] font-medium text-amber-200"
            >
              <Eye class="w-3 h-3" /> {{ t('app.readOnly') }}
            </span>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <select
              :value="state.broadcasterId"
              :aria-label="t('app.switchBroadcasterAria')"
              class="bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-amber-400 cursor-pointer"
              @change="handleQuickSwitchBroadcaster"
            >
              <option v-for="bc in broadcasters" :key="bc.user_id" :value="bc.user_id">
                {{ bc.user_name }} (@{{ bc.user_login }})
              </option>
            </select>

            <button
              type="button"
              class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-zinc-100 transition cursor-pointer"
              @click="exitAdminInspection"
            >
              <ArrowLeft class="w-3.5 h-3.5" />
              <span>{{ t('app.allBroadcasters') }}</span>
            </button>
          </div>
        </div>

        <component v-if="sessionReady" :is="currentViewComponent" :key="identityKey" />
        <section v-else class="rounded-xl border border-zinc-800 bg-[#13131A] p-6" aria-live="polite">
          <p v-if="state.identityStatus === 'idle' || state.identityStatus === 'loading'" role="status">
            {{ t('app.loadingIdentities') }}
          </p>
          <template v-else>
            <p role="alert" class="text-rose-200">
              {{ state.identityError || t('app.selectIdentityFallback') }}
            </p>
            <button
              type="button"
              class="mt-4 rounded-lg bg-[#9146FF] px-4 py-2 text-sm font-medium cursor-pointer"
              @click="loadIdentities"
            >
              {{ t('common.retry') }}
            </button>
          </template>
        </section>
      </div>
    </main>

    <!-- Mock Event Simulator Drawer -->
    <MockEventDrawer v-if="sessionReady && state.mockMode" />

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
