<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import {
  Shield,
  Search,
  RefreshCw,
  Users,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Eye,
  Radio,
  MessageSquare,
  Sparkles,
} from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { formatUtc8DateTime as formatTime } from '../utils/time'

const { state, inspectBroadcaster, notify } = useSession()
const { t } = useI18n()

const broadcasters = ref([])
const loading = ref(false)
const syncingFollowers = ref(false)
const syncingBroadcasterId = ref('')
const error = ref('')
const searchQuery = ref('')
const healthFilter = ref('all') // 'all' | 'healthy' | 'attention'

const healthFilterOptions = computed(() => [
  { id: 'all', label: t('admin.filterAll') },
  { id: 'healthy', label: t('admin.filterHealthy') },
  { id: 'attention', label: t('admin.filterAttention') },
])

function isTokenHealthy(bc) {
  return bc.token_status === 'active' && (!bc.missing_scopes || bc.missing_scopes.length === 0)
}

const summary = computed(() => {
  const list = broadcasters.value
  const healthy = list.filter(isTokenHealthy).length
  const attention = list.length - healthy
  const totalEvents = list.reduce((acc, item) => acc + (item.total_events || 0), 0)
  const totalMessages = list.reduce((acc, item) => acc + (item.total_messages || 0), 0)
  return {
    totalBroadcasters: list.length,
    healthyTokens: healthy,
    needsAttention: attention,
    totalEvents,
    totalMessages,
  }
})

const filteredBroadcasters = computed(() => {
  const term = searchQuery.value.trim().toLowerCase()
  return broadcasters.value.filter((bc) => {
    if (healthFilter.value === 'healthy' && !isTokenHealthy(bc)) return false
    if (healthFilter.value === 'attention' && isTokenHealthy(bc)) return false
    if (!term) return true
    return (
      (bc.user_name || '').toLowerCase().includes(term)
      || (bc.user_login || '').toLowerCase().includes(term)
      || String(bc.user_id || '').toLowerCase().includes(term)
    )
  })
})

function tokenBadge(bc) {
  if (bc.token_status === 'active' && (!bc.missing_scopes || bc.missing_scopes.length === 0)) {
    return {
      label: t('admin.tokenHealthy'),
      cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
      icon: CheckCircle2,
    }
  }
  if (bc.token_status === 'active' && bc.missing_scopes?.length) {
    return {
      label: t('admin.tokenMissingScopes', {
        count: bc.missing_scopes.length,
        plural: bc.missing_scopes.length > 1 ? 's' : '',
      }),
      cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
      icon: AlertTriangle,
    }
  }
  if (bc.token_status === 'refresh_failed') {
    return {
      label: t('admin.tokenRefreshFailed'),
      cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
      icon: XCircle,
    }
  }
  if (bc.token_status === 'revoked') {
    return {
      label: t('admin.tokenRevoked'),
      cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
      icon: XCircle,
    }
  }
  return {
    label: t('admin.tokenNone'),
    cls: 'bg-zinc-700/40 text-zinc-300 border-zinc-600/50',
    icon: AlertTriangle,
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.getAdminBroadcasters()
    broadcasters.value = res.items || []
  } catch (err) {
    error.value = err.message || t('admin.loadError')
    notify(error.value, 'error')
  } finally {
    loading.value = false
  }
}

async function handleSyncFollowers(broadcasterId = null) {
  if (syncingFollowers.value || syncingBroadcasterId.value) return
  if (broadcasterId) {
    syncingBroadcasterId.value = broadcasterId
  } else {
    syncingFollowers.value = true
  }
  try {
    const res = await api.syncFollowers(broadcasterId)
    const succeeded = res?.succeeded ?? res?.total_broadcasters ?? (broadcasterId ? 1 : 0)
    const failed = res?.failed ?? 0
    if (failed > 0 && succeeded === 0) {
      notify(t('admin.toastSyncAllFailed', { failed }), 'error')
    } else if (failed > 0) {
      notify(t('admin.toastSyncPartial', { count: succeeded, failed }), 'info')
    } else {
      notify(t('admin.toastSyncSuccess', { count: succeeded }), 'success')
    }
    await load()
  } catch (err) {
    notify(err.message || t('admin.toastSyncError'), 'error')
  } finally {
    syncingFollowers.value = false
    syncingBroadcasterId.value = ''
  }
}

watch(() => state.refreshTick, load)
onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <!-- Header -->
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <div class="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-xs font-semibold mb-2">
          <Shield class="w-3.5 h-3.5" />
          <span>{{ t('admin.consoleBadge') }}</span>
        </div>
        <h1 class="text-3xl font-bold text-white">{{ t('admin.title') }}</h1>
        <p class="text-sm text-zinc-400 mt-1">
          {{ t('admin.subtitle') }}
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          :disabled="syncingFollowers || Boolean(syncingBroadcasterId) || loading"
          class="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] text-sm font-semibold text-white shadow-sm shadow-purple-600/20 transition cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
          @click="handleSyncFollowers()"
        >
          <RefreshCw v-if="syncingFollowers" class="w-4 h-4 animate-spin" />
          <Users v-else class="w-4 h-4" />
          <span>{{ syncingFollowers ? t('admin.syncingFollowers') : t('admin.syncFollowers') }}</span>
        </button>

        <button
          type="button"
          :disabled="loading || syncingFollowers"
          class="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#1C1C24] hover:bg-[#252530] border border-zinc-800 text-sm font-medium text-zinc-200 transition cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
          @click="load"
        >
          <RefreshCw class="w-4 h-4" :class="{ 'animate-spin': loading }" />
          <span>{{ t('common.refresh') }}</span>
        </button>
      </div>
    </div>

    <!-- Summary KPI Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
        <div class="text-xs uppercase tracking-wider text-zinc-400 font-semibold">{{ t('admin.kpiAuthorized') }}</div>
        <div class="text-3xl font-bold text-white mt-2">{{ summary.totalBroadcasters.toLocaleString() }}</div>
      </div>
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
        <div class="text-xs uppercase tracking-wider text-emerald-400/90 font-semibold">{{ t('admin.kpiHealthyTokens') }}</div>
        <div class="text-3xl font-bold text-emerald-300 mt-2">{{ summary.healthyTokens.toLocaleString() }}</div>
      </div>
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
        <div class="text-xs uppercase tracking-wider text-amber-400/90 font-semibold">{{ t('admin.kpiNeedsAttention') }}</div>
        <div class="text-3xl font-bold text-amber-300 mt-2">{{ summary.needsAttention.toLocaleString() }}</div>
      </div>
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
        <div class="text-xs uppercase tracking-wider text-purple-300 font-semibold">{{ t('admin.kpiEventsIndexed') }}</div>
        <div class="text-3xl font-bold text-white mt-2">{{ summary.totalEvents.toLocaleString() }}</div>
      </div>
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
        <div class="text-xs uppercase tracking-wider text-sky-300 font-semibold">{{ t('admin.kpiMessagesIndexed') }}</div>
        <div class="text-3xl font-bold text-white mt-2">{{ summary.totalMessages.toLocaleString() }}</div>
      </div>
    </div>

    <!-- Filter Bar -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
      <div class="relative flex-1 min-w-[240px]">
        <Search class="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          v-model="searchQuery"
          type="text"
          :placeholder="t('admin.searchPlaceholder')"
          class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl pl-10 pr-4 py-2 text-sm text-white placeholder:text-zinc-500 focus:outline-none focus:border-[#9146FF]"
        />
      </div>

      <div class="flex items-center gap-1.5 bg-[#13131A] p-1 rounded-xl border border-zinc-800">
        <button
          v-for="opt in healthFilterOptions"
          :key="opt.id"
          type="button"
          class="px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer"
          :class="
            healthFilter === opt.id
              ? 'bg-[#9146FF] text-white shadow'
              : 'text-zinc-400 hover:text-zinc-100'
          "
          @click="healthFilter = opt.id"
        >
          {{ opt.label }}
        </button>
      </div>
    </div>

    <!-- Broadcaster List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl overflow-hidden">
      <div v-if="error" class="p-6 text-sm text-rose-300">
        {{ error }}
      </div>
      <div v-else-if="loading && !broadcasters.length" class="p-8 text-center text-sm text-zinc-400">
        {{ t('admin.loading') }}
      </div>
      <div v-else-if="!filteredBroadcasters.length" class="p-8 text-center text-sm text-zinc-400">
        {{ t('admin.empty') }}
      </div>
      <div v-else class="divide-y divide-zinc-800/80">
        <div
          v-for="bc in filteredBroadcasters"
          :key="bc.user_id"
          class="p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 hover:bg-[#22222C]/70 transition"
        >
          <!-- Identity -->
          <div class="flex items-center gap-3.5 min-w-0">
            <img
              v-if="bc.profile_image_url"
              :src="bc.profile_image_url"
              :alt="bc.user_name"
              class="w-11 h-11 rounded-full object-cover border border-purple-500/40 shrink-0"
            />
            <div
              v-else
              class="w-11 h-11 rounded-full bg-[#9146FF]/80 flex items-center justify-center text-base font-bold text-white shrink-0"
            >
              {{ (bc.user_name || bc.user_login || '?').charAt(0).toUpperCase() }}
            </div>

            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-base font-bold text-white truncate">{{ bc.user_name }}</span>
                <span class="text-xs text-zinc-400">@{{ bc.user_login }}</span>
                <span
                  v-if="bc.user_id === state.authUser?.user_id"
                  class="px-2 py-0.5 rounded-full bg-purple-500/20 border border-purple-500/30 text-[10px] font-semibold text-purple-200"
                >
                  {{ t('common.you') }}
                </span>
              </div>

              <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-400 mt-1">
                <span class="inline-flex items-center gap-1">
                  <Sparkles class="w-3.5 h-3.5 text-purple-400" />
                  <strong class="text-zinc-200">{{ (bc.total_events || 0).toLocaleString() }}</strong> {{ t('admin.statEvents') }}
                </span>
                <span class="inline-flex items-center gap-1">
                  <MessageSquare class="w-3.5 h-3.5 text-sky-400" />
                  <strong class="text-zinc-200">{{ (bc.total_messages || 0).toLocaleString() }}</strong> {{ t('admin.statMsgs') }}
                </span>
                <span class="inline-flex items-center gap-1">
                  <Radio class="w-3.5 h-3.5 text-emerald-400" />
                  <strong class="text-zinc-200">{{ (bc.total_streams || 0).toLocaleString() }}</strong> {{ t('admin.statStreams') }}
                </span>
                <span v-if="bc.last_event_at">
                  {{ t('admin.lastActivity') }} <span class="text-zinc-300">{{ formatTime(bc.last_event_at) }}</span>
                </span>
              </div>
            </div>
          </div>

          <!-- Token Health + Actions -->
          <div class="flex flex-wrap items-center gap-3 lg:justify-end">
            <div class="text-right">
              <span
                class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs font-semibold"
                :class="tokenBadge(bc).cls"
                :title="bc.missing_scopes?.length ? t('admin.tokenTooltipMissing', { scopes: bc.missing_scopes.join(', ') }) : t('admin.tokenTooltipAllGranted')"
              >
                <component :is="tokenBadge(bc).icon" class="w-3.5 h-3.5" />
                <span>{{ tokenBadge(bc).label }}</span>
              </span>
              <div v-if="bc.token_expires_at" class="text-[11px] text-zinc-500 mt-1">
                {{ t('admin.expires') }} {{ formatTime(bc.token_expires_at) }}
              </div>
            </div>

            <button
              type="button"
              :disabled="syncingFollowers || Boolean(syncingBroadcasterId)"
              :title="t('admin.syncBroadcasterTitle', { name: bc.user_name })"
              :aria-label="t('admin.syncBroadcasterTitle', { name: bc.user_name })"
              class="inline-flex items-center justify-center p-2.5 rounded-xl bg-[#13131A] hover:bg-[#252530] border border-zinc-700/80 text-zinc-300 hover:text-white transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              @click="handleSyncFollowers(bc.user_id)"
            >
              <RefreshCw
                class="w-4 h-4"
                :class="{ 'animate-spin text-[#A970FF]': syncingBroadcasterId === bc.user_id }"
              />
            </button>

            <button
              type="button"
              class="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] text-sm font-semibold text-white shadow-sm shadow-purple-600/20 transition cursor-pointer"
              @click="inspectBroadcaster(bc.user_id, 'dashboard')"
            >
              <Eye class="w-4 h-4" />
              <span>{{ t('admin.inspectChannel') }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
