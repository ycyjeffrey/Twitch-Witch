<script setup>
import { ref, watch, onMounted } from 'vue'
import { Search, Bookmark, RefreshCw } from 'lucide-vue-next'
import { api } from '../api'
import { formatUtc8DateTime as formatTime } from '../utils/time'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { useSearchPagination } from '../composables/useSearchPagination'
import SearchPagination from '../components/SearchPagination.vue'
import DateFilterInput from '../components/DateFilterInput.vue'
import EventBadge from '../components/EventBadge.vue'
import UserLookupInput from '../components/UserLookupInput.vue'

const { state, activeBroadcaster, activeViewer, notify, usePageDraft } = useSession()
const { t } = useI18n()

const filters = usePageDraft('events', {
  query: '',
  broadcaster_id: '',
  selected_broadcaster: null,
  user_id: '',
  selected_initiator: null,
  event_type: '',
  start_date: '',
  end_date: '',
})

const resultsSectionEl = ref(null)

const {
  data, page, pageSize, loading, error, runSearch: search, changePage, retry,
} = useSearchPagination(api.searchEvents, () => ({
  total: 0,
  items: [],
  statistics: {
    follow_days: 0,
    sub_months_est: 0,
    total_subscriptions: 0,
    total_bits: 0,
    total_gifted_subs: 0,
  },
}), notify)

function changePageFromBottom(nextPage) {
  changePage(nextPage)
  resultsSectionEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const VALID_EVENT_TYPES = new Set(['', 'follow', 'sub', 'sub_end', 'gifting_sub', 'cheer'])

function runSearch() {
  const isBroadcaster = state.role === 'broadcaster' || state.role === 'admin'
  if (isBroadcaster && filters.value.user_id === state.broadcasterId) {
    filters.value.user_id = ''
  }
  if (!VALID_EVENT_TYPES.has(filters.value.event_type)) {
    filters.value.event_type = ''
  }
  return search({
    role: isBroadcaster ? 'broadcaster' : 'viewer',
    viewer_user_id: isBroadcaster ? undefined : (state.viewerUserId || undefined),
    broadcaster_id: isBroadcaster ? (state.broadcasterId || undefined) : (filters.value.broadcaster_id || undefined),
    user_id: isBroadcaster ? (filters.value.user_id || undefined) : undefined,
    event_type: filters.value.event_type,
    query: filters.value.query,
    start_date: filters.value.start_date,
    end_date: filters.value.end_date,
  })
}

async function toggleCollect(ev) {
  if (!state.authenticated) {
    notify(t('events.toastLoginToCollect'), 'info')
    return
  }
  if (ev.is_collected) {
    await api.removeCollection(ev.event_id, { user_id: state.viewerUserId })
    ev.is_collected = false
    notify(t('events.toastRemovedCollection'), 'info')
  } else {
    await api.addCollection({ user_id: state.viewerUserId, event_id: ev.event_id })
    ev.is_collected = true
    notify(t('events.toastSavedCollection'), 'success')
  }
}

async function refreshResults() {
  await runSearch()
}

watch(() => [state.role, state.viewerUserId, state.broadcasterId, state.refreshTick], runSearch)
watch(() => [state.role, state.broadcasterId], () => {
  if (state.role !== 'broadcaster' && state.role !== 'admin') {
    filters.value.user_id = ''
    filters.value.selected_initiator = null
  }
})
onMounted(runSearch)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h1 class="text-3xl font-bold text-white">{{ t('events.title') }}</h1>
        <p class="text-sm text-zinc-400 mt-1">
          {{
            (state.role === 'broadcaster' || state.role === 'admin')
              ? t('events.subtitleBroadcaster', { name: activeBroadcaster?.user_name || state.authUser?.user_name || state.broadcasterId })
              : t('events.subtitleViewer', { name: activeViewer?.user_name || state.authUser?.user_name || state.viewerUserId })
          }}
        </p>
      </div>
    </div>

    <!-- Filter Form (Figma Page 13, delete button intentionally removed per TA feedback) -->
    <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="runSearch">
      <div>
        <label class="block text-xs text-zinc-400 mb-1.5">{{ t('events.searchLabel') }}</label>
        <div class="relative">
          <Search class="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            v-model="filters.query"
            type="text"
            :placeholder="t('events.searchPlaceholder')"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
          />
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3 items-end">
        <UserLookupInput
          v-if="state.role === 'broadcaster' || state.role === 'admin'"
          id="event-filter-initiator"
          v-model="filters.user_id"
          v-model:selected-user="filters.selected_initiator"
          :label="t('events.initiatorLabel')"
          scope="initiator"
          :broadcaster-id="state.broadcasterId"
          :placeholder="t('events.initiatorPlaceholder')"
        />

        <UserLookupInput
          v-else
          id="event-filter-broadcaster"
          v-model="filters.broadcaster_id"
          v-model:selected-user="filters.selected_broadcaster"
          :label="t('events.broadcasterLabel')"
          scope="broadcaster"
          :placeholder="t('events.broadcasterPlaceholder')"
        />

        <div>
          <label for="event-filter-type" class="block text-xs text-zinc-400 mb-1.5">{{ t('events.eventTypeLabel') }}</label>
          <select
            id="event-filter-type"
            v-model="filters.event_type"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">{{ t('events.types.all') }}</option>
            <option value="follow">{{ t('events.types.follow') }}</option>
            <option value="sub">{{ t('events.types.sub') }}</option>
            <option value="sub_end">{{ t('events.types.sub_end') }}</option>
            <option value="gifting_sub">{{ t('events.types.gifting_sub') }}</option>
            <option value="cheer">{{ t('events.types.cheer') }}</option>
          </select>
        </div>

        <DateFilterInput
          id="event-start-date"
          v-model="filters.start_date"
          :label="t('common.startDate')"
        />

        <DateFilterInput
          id="event-end-date"
          v-model="filters.end_date"
          :label="t('common.endDate')"
        />

        <button
          type="submit"
          class="w-full py-2.5 px-5 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition cursor-pointer"
        >
          {{ t('common.search') }}
        </button>
      </div>
    </form>

    <!-- Results + Aggregated Statistics Panel -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div ref="resultsSectionEl" class="lg:col-span-5 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold text-white">{{ t('events.resultsTitle') }}</h2>
          <div class="flex items-center gap-3">
            <span v-if="!loading && !error" class="text-sm text-zinc-400">{{ t('common.resultsCount', { count: data.total }) }}</span>
            <button
              type="button"
              :disabled="loading"
              :aria-label="t('events.refreshAria')"
              :title="t('common.refreshResults')"
              class="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed transition"
              @click="refreshResults"
            >
              <RefreshCw class="w-4 h-4" :class="{ 'animate-spin': loading }" />
            </button>
          </div>
        </div>

        <SearchPagination
          :total="data.total"
          :count="data.items.length"
          :page="page"
          :page-size="pageSize"
          :loading="loading"
          :error="error"
          @change-page="changePage"
          @retry="retry"
        />

        <div class="space-y-3">
          <div
            v-for="ev in data.items"
            :key="ev.event_id"
            class="p-4 rounded-xl bg-[#252530] border border-zinc-800/80 flex items-start justify-between gap-3"
          >
            <div class="space-y-1.5">
              <div class="flex items-center gap-2">
                <span class="font-semibold text-sm text-[#A970FF]">{{ ev.user_name }}</span>
                <EventBadge :type="ev.event_type" />
              </div>
              <p class="text-sm text-zinc-100">{{ ev.summary }}</p>
              <div class="text-xs text-zinc-500">{{ t('common.channelPrefix', { name: ev.broadcaster_name }) }}</div>
            </div>

            <div class="flex flex-col items-end justify-between gap-2 shrink-0">
              <span class="text-xs text-zinc-400">{{ formatTime(ev.occurred_at) }}</span>
              <button
                v-if="state.authenticated && state.role === 'viewer'"
                type="button"
                class="p-1.5 rounded-lg hover:bg-zinc-700/60 transition"
                :class="ev.is_collected ? 'text-[#A970FF]' : 'text-zinc-400'"
                :title="t('common.saveToCollections')"
                @click="toggleCollect(ev)"
              >
                <Bookmark class="w-4 h-4" :fill="ev.is_collected ? 'currentColor' : 'none'" />
              </button>
            </div>
          </div>
        </div>

        <SearchPagination
          position="bottom"
          :total="data.total"
          :count="data.items.length"
          :page="page"
          :page-size="pageSize"
          :loading="loading"
          :error="error"
          @change-page="changePageFromBottom"
          @retry="retry"
        />
      </div>

      <!-- Right Statistics Summary (Figma Page 13) -->
      <div v-if="!loading && !error" class="lg:col-span-7 space-y-4">
        <h2 class="text-lg font-bold text-white px-1">{{ t('events.statsTitle') }}</h2>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">{{ t('events.followLengthDays') }}</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.follow_days.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">{{ t('events.subMonthsEst') }}</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.sub_months_est.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">{{ t('events.totalSubscriptions') }}</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.total_subscriptions.toLocaleString() }}</div>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
            <div class="text-xs text-zinc-400 mb-2">{{ t('events.totalBits') }}</div>
            <div class="text-3xl font-bold text-amber-300">{{ data.statistics.total_bits.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
            <div class="text-xs text-zinc-400 mb-2">{{ t('events.totalGiftedSubs') }}</div>
            <div class="text-3xl font-bold text-fuchsia-300">{{ data.statistics.total_gifted_subs.toLocaleString() }}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
