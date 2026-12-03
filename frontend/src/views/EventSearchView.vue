<script setup>
import { ref, watch, onMounted } from 'vue'
import { Search, Bookmark, RefreshCw } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useSearchPagination } from '../composables/useSearchPagination'
import SearchPagination from '../components/SearchPagination.vue'
import DateFilterInput from '../components/DateFilterInput.vue'
import EventBadge from '../components/EventBadge.vue'

const { state, broadcasters, activeBroadcaster, activeViewer, notify, usePageDraft } = useSession()

const filters = usePageDraft('events', {
  query: '',
  broadcaster_id: '',
  user_id: '',
  event_type: '',
  start_date: '',
  end_date: '',
})

const initiatorUsers = ref([])
let initiatorRequestId = 0

async function loadInitiators() {
  const requestId = ++initiatorRequestId
  const broadcasterId = state.broadcasterId
  if (state.role !== 'broadcaster' || !broadcasterId) {
    initiatorUsers.value = []
    filters.value.user_id = ''
    return
  }

  try {
    const response = await api.getEventInitiators({ broadcaster_id: broadcasterId })
    if (requestId !== initiatorRequestId) return
    initiatorUsers.value = response.users || []
    if (!initiatorUsers.value.some((user) => user.user_id === filters.value.user_id)) {
      filters.value.user_id = ''
    }
  } catch (err) {
    if (requestId !== initiatorRequestId) return
    initiatorUsers.value = []
    filters.value.user_id = ''
    notify(err?.message || 'Failed to load event initiators.', 'error')
  }
}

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

function runSearch() {
  if (state.role === 'broadcaster' && filters.value.user_id === state.broadcasterId) {
    filters.value.user_id = ''
  }
  const isBroadcaster = state.role === 'broadcaster'
  return search({
    role: state.role,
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
    notify('Please login with Twitch to collect events.', 'info')
    return
  }
  if (ev.is_collected) {
    await api.removeCollection(ev.event_id, { user_id: state.viewerUserId })
    ev.is_collected = false
    notify('Removed event from Collections', 'info')
  } else {
    await api.addCollection({ user_id: state.viewerUserId, event_id: ev.event_id })
    ev.is_collected = true
    notify('Saved event to Collections!', 'success')
  }
}

watch(() => [state.role, state.viewerUserId, state.broadcasterId, state.refreshTick], runSearch)
watch(() => [state.role, state.broadcasterId], loadInitiators, { immediate: true })
onMounted(runSearch)

function formatTime(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date).map(({ type, value }) => [type, value]))
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute} UTC+8`
}
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h1 class="text-3xl font-bold text-white">Event Search</h1>
        <p class="text-sm text-zinc-400 mt-1">
          {{
            state.role === 'broadcaster'
              ? `Search and analyze events occurring in ${activeBroadcaster?.user_name || state.authUser?.user_name || state.broadcasterId}'s channel`
              : `Viewing events initiated by ${activeViewer?.user_name || state.authUser?.user_name || state.viewerUserId}`
          }}
        </p>
      </div>
    </div>

    <!-- Filter Form (Figma Page 13, delete button intentionally removed per TA feedback) -->
    <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="runSearch">
      <div>
        <label class="block text-xs text-zinc-400 mb-1.5">Search Events</label>
        <div class="relative">
          <Search class="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            v-model="filters.query"
            type="text"
            placeholder="Search events by username or note..."
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
          />
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3 items-end">
        <div v-if="state.role === 'broadcaster'">
          <label for="event-filter-initiator" class="block text-xs text-zinc-400 mb-1.5">Event Initiator</label>
          <select
            id="event-filter-initiator"
            v-model="filters.user_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Initiators</option>
            <option v-for="u in initiatorUsers" :key="u.user_id" :value="u.user_id">{{ u.user_name }}</option>
          </select>
        </div>

        <div v-else>
          <label for="event-filter-broadcaster" class="block text-xs text-zinc-400 mb-1.5">Broadcaster</label>
          <select
            id="event-filter-broadcaster"
            v-model="filters.broadcaster_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Broadcasters</option>
            <option v-for="bc in broadcasters" :key="bc.user_id" :value="bc.user_id">{{ bc.user_name }}</option>
          </select>
        </div>

        <div>
          <label for="event-filter-type" class="block text-xs text-zinc-400 mb-1.5">Event Type</label>
          <select
            id="event-filter-type"
            v-model="filters.event_type"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Events</option>
            <option value="follow">Follow</option>
            <option value="unfollow">Unfollow</option>
            <option value="sub">Subscription</option>
            <option value="sub_end">Subscription End</option>
            <option value="gifting_sub">Gift Subscription</option>
            <option value="cheer">Bits Cheer</option>
          </select>
        </div>

        <DateFilterInput
          id="event-start-date"
          v-model="filters.start_date"
          label="Start Date"
        />

        <DateFilterInput
          id="event-end-date"
          v-model="filters.end_date"
          label="End Date"
        />

        <button
          type="submit"
          class="w-full py-2.5 px-5 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition cursor-pointer"
        >
          Search
        </button>
      </div>
    </form>

    <!-- Results + Aggregated Statistics Panel -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div class="lg:col-span-5 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold text-white">Event Results</h2>
          <div class="flex items-center gap-3">
            <span v-if="!loading && !error" class="text-sm text-zinc-400">{{ data.total }} results</span>
            <button
              type="button"
              :disabled="loading"
              aria-label="Refresh event search results"
              title="Refresh results"
              class="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed transition"
              @click="runSearch"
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
              <div class="text-xs text-zinc-500">Channel: {{ ev.broadcaster_name }}</div>
            </div>

            <div class="flex flex-col items-end justify-between gap-2 shrink-0">
              <span class="text-xs text-zinc-400">{{ formatTime(ev.occurred_at) }}</span>
              <button
                v-if="state.authenticated && state.role === 'viewer'"
                type="button"
                class="p-1.5 rounded-lg hover:bg-zinc-700/60 transition"
                :class="ev.is_collected ? 'text-[#A970FF]' : 'text-zinc-400'"
                title="Save to Collections"
                @click="toggleCollect(ev)"
              >
                <Bookmark class="w-4 h-4" :fill="ev.is_collected ? 'currentColor' : 'none'" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Right Statistics Summary (Figma Page 13) -->
      <div v-if="!loading && !error" class="lg:col-span-7 space-y-4">
        <h2 class="text-lg font-bold text-white px-1">Statistic</h2>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">Follow Length (Days)</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.follow_days.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">Subscription Months (Est.)</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.sub_months_est.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-5">
            <div class="text-xs text-zinc-400 mb-2">Total Subscriptions</div>
            <div class="text-3xl font-bold text-white">{{ data.statistics.total_subscriptions.toLocaleString() }}</div>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
            <div class="text-xs text-zinc-400 mb-2">Total Bits</div>
            <div class="text-3xl font-bold text-amber-300">{{ data.statistics.total_bits.toLocaleString() }}</div>
          </div>
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
            <div class="text-xs text-zinc-400 mb-2">Total Gifted Subs</div>
            <div class="text-3xl font-bold text-fuchsia-300">{{ data.statistics.total_gifted_subs.toLocaleString() }}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
