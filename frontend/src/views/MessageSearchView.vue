<script setup>
import { ref, watch, onMounted } from 'vue'
import { Search, Bookmark, RefreshCw } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useCollectionActions } from '../composables/useCollectionActions'
import { useSearchPagination } from '../composables/useSearchPagination'
import SearchPagination from '../components/SearchPagination.vue'
import DateFilterInput from '../components/DateFilterInput.vue'
import ThreadModal from '../components/ThreadModal.vue'

const { state, broadcasters, viewers, activeBroadcaster, activeViewer, notify, usePageDraft } = useSession()

const filters = usePageDraft('messages', {
  keyword: '',
  broadcaster_id: '',
  chatter_id: '',
  start_date: '',
  end_date: '',
})

const {
  data: results, page, pageSize, loading, error, runSearch: search, changePage, retry,
} = useSearchPagination(api.searchMessages, () => ({ total: 0, items: [] }), notify)
const threadOpen = ref(false)
const activeThread = ref({ nodes: [] })

const { toggleCollect: rawToggleCollect } = useCollectionActions({
  getUserId: () => state.viewerUserId,
  getItems: () => results.value.items,
  getNodes: () => activeThread.value.nodes || [],
  notify,
})

function toggleCollect(item) {
  if (!state.authenticated) {
    notify('Please login with Twitch to collect messages.', 'info')
    return
  }
  return rawToggleCollect(item)
}

function runSearch() {
  const isBroadcaster = state.role === 'broadcaster'
  return search({
    ...filters.value,
    broadcaster_id: isBroadcaster ? state.broadcasterId : filters.value.broadcaster_id,
    viewer_user_id: state.authenticated
      ? (isBroadcaster ? state.broadcasterId : state.viewerUserId)
      : undefined,
  })
}

async function openThread(eventId) {
  const actorUserId = state.authenticated
    ? (state.role === 'broadcaster' ? state.broadcasterId : state.viewerUserId)
    : undefined
  activeThread.value = await api.getMessageThread(eventId, {
    viewer_user_id: actorUserId,
  })
  threadOpen.value = true
}

watch(() => [state.role, state.viewerUserId, state.broadcasterId, state.refreshTick], runSearch)
onMounted(() => {
  if (state.messageSearchKeyword) {
    filters.value.keyword = state.messageSearchKeyword
    state.messageSearchKeyword = ''
  }
  if (state.messageSearchBroadcasterId !== '') {
    filters.value.broadcaster_id = state.messageSearchBroadcasterId
    state.messageSearchBroadcasterId = ''
  }
  runSearch()
})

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
    <div>
      <h1 class="text-3xl font-bold text-white">Message Search</h1>
      <p class="text-sm text-zinc-400 mt-1">
        {{
          state.role === 'broadcaster'
            ? `Search chat messages and conversation threads in ${activeBroadcaster?.user_name || state.broadcasterId}'s channel`
            : state.authenticated
              ? `Search historical Twitch chat messages across channels as ${activeViewer?.user_name || state.authUser?.user_name || state.viewerUserId}`
              : 'Search historical Twitch chat messages across all public channels'
        }}
      </p>
    </div>

    <!-- Filter Panel (Figma Page 11) -->
    <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="runSearch">
      <div>
        <label class="block text-xs text-zinc-400 mb-1.5">Search Messages</label>
        <div class="relative">
          <Search class="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            v-model="filters.keyword"
            type="text"
            placeholder="Enter keywords to search messages (e.g. play, clutch, GG)..."
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
          />
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3 items-end">
        <div v-if="state.role === 'broadcaster'">
          <label class="block text-xs text-zinc-400 mb-1.5">Active Channel</label>
          <div class="w-full bg-[#13131A]/70 border border-zinc-800 rounded-xl px-3 py-2.5 text-sm font-medium text-purple-300 truncate">
            {{ activeBroadcaster?.user_name || state.broadcasterId }}
          </div>
        </div>

        <div v-else>
          <label for="message-filter-broadcaster" class="block text-xs text-zinc-400 mb-1.5">Broadcaster</label>
          <select
            id="message-filter-broadcaster"
            v-model="filters.broadcaster_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Broadcasters</option>
            <option v-for="bc in broadcasters" :key="bc.user_id" :value="bc.user_id">{{ bc.user_name }}</option>
          </select>
        </div>

        <div>
          <label for="message-filter-chatter" class="block text-xs text-zinc-400 mb-1.5">Chatter</label>
          <select
            id="message-filter-chatter"
            v-model="filters.chatter_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Chatters</option>
            <option v-for="u in viewers" :key="u.user_id" :value="u.user_id">{{ u.user_name }}</option>
          </select>
        </div>

        <DateFilterInput
          id="message-start-date"
          v-model="filters.start_date"
          label="Start Date"
        />

        <DateFilterInput
          id="message-end-date"
          v-model="filters.end_date"
          label="End Date"
        />

        <button
          type="submit"
          class="w-full py-2.5 px-5 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition shadow-lg shadow-purple-600/20 cursor-pointer"
        >
          Search
        </button>
      </div>
    </form>

    <!-- Results List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex items-center justify-between">
        <h2 class="text-lg font-bold text-white">Search Results</h2>
        <div class="flex items-center gap-3">
          <span v-if="!loading && !error" class="text-sm text-zinc-400">{{ results.total }} results</span>
          <button
            type="button"
            :disabled="loading"
            aria-label="Refresh message search results"
            title="Refresh results"
            class="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed transition"
            @click="runSearch"
          >
            <RefreshCw class="w-4 h-4" :class="{ 'animate-spin': loading }" />
          </button>
        </div>
      </div>

      <SearchPagination
        :total="results.total"
        :count="results.items.length"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="error"
        @change-page="changePage"
        @retry="retry"
      />

      <div class="space-y-3">
        <div
          v-for="msg in results.items"
          :key="msg.event_id"
          class="p-4 rounded-xl bg-[#252530] border border-zinc-800/80 flex items-start justify-between gap-4"
        >
          <div class="space-y-1.5">
            <div class="flex items-center gap-2">
              <span class="font-semibold text-sm" :style="{ color: msg.color || '#A970FF' }">
                {{ msg.user_name }}
              </span>
              <span v-if="msg.reply_to_event_id" class="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400">
                Reply
              </span>
            </div>
            <p class="text-sm text-zinc-100">{{ msg.message }}</p>
            <div class="text-xs text-zinc-500">Channel: {{ msg.broadcaster_name }}</div>
          </div>

          <div class="flex flex-col items-end justify-between gap-3 shrink-0">
            <div class="flex items-center gap-2 text-xs text-zinc-400">
              <span>{{ formatTime(msg.occurred_at) }}</span>
              <button
                v-if="state.authenticated && state.role === 'viewer'"
                type="button"
                class="p-1.5 rounded-lg hover:bg-zinc-700/60 transition"
                :class="msg.is_collected ? 'text-[#A970FF]' : 'text-zinc-400'"
                title="Save to Collections"
                @click="toggleCollect(msg)"
              >
                <Bookmark class="w-4 h-4" :fill="msg.is_collected ? 'currentColor' : 'none'" />
              </button>
            </div>
            <button
              type="button"
              class="text-xs font-semibold text-[#A970FF] hover:underline"
              @click="openThread(msg.event_id)"
            >
              View Thread
            </button>
          </div>
        </div>
      </div>
    </div>

    <ThreadModal
      :open="threadOpen"
      :thread="activeThread"
      :show-bookmark="state.authenticated && state.role === 'viewer'"
      @close="threadOpen = false"
      @toggle-collect="toggleCollect"
    />
  </div>
</template>
