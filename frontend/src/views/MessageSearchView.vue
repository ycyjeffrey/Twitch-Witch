<script setup>
import { ref, watch, onMounted } from 'vue'
import { Search, Bookmark } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useSearchPagination } from '../composables/useSearchPagination'
import SearchPagination from '../components/SearchPagination.vue'
import ThreadModal from '../components/ThreadModal.vue'

const { state, broadcasters, viewers, notify } = useSession()

const filters = ref({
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

function runSearch() {
  return search({
    ...filters.value,
    viewer_user_id: state.viewerUserId,
  })
}

async function openThread(eventId) {
  activeThread.value = await api.getMessageThread(eventId, {
    viewer_user_id: state.viewerUserId,
  })
  threadOpen.value = true
}

async function toggleCollect(item) {
  if (item.is_collected) {
    await api.removeCollection(item.event_id, { user_id: state.viewerUserId })
    item.is_collected = false
    notify('Removed message from Collections', 'info')
  } else {
    await api.addCollection({ user_id: state.viewerUserId, event_id: item.event_id })
    item.is_collected = true
    notify('Saved message to Collections!', 'success')
  }
}

watch(() => [state.role, state.viewerUserId, state.broadcasterId, state.refreshTick], runSearch, { flush: 'sync' })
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
  return iso ? iso.replace('T', ' ').slice(0, 16) : ''
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-white">Message Search</h1>
      <p class="text-sm text-zinc-400 mt-1">Search historical Twitch chat messages and view conversation threads</p>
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

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
        <div>
          <label class="block text-xs text-zinc-400 mb-1.5">Broadcaster</label>
          <select
            v-model="filters.broadcaster_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Broadcasters</option>
            <option v-for="bc in broadcasters" :key="bc.user_id" :value="bc.user_id">{{ bc.user_name }}</option>
          </select>
        </div>

        <div>
          <label class="block text-xs text-zinc-400 mb-1.5">Chatter</label>
          <select
            v-model="filters.chatter_id"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Chatters</option>
            <option v-for="u in viewers" :key="u.user_id" :value="u.user_id">{{ u.user_name }}</option>
          </select>
        </div>

        <div>
          <label class="block text-xs text-zinc-400 mb-1.5">Start Date</label>
          <input
            v-model="filters.start_date"
            type="date"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          />
        </div>

        <div>
          <label class="block text-xs text-zinc-400 mb-1.5">End Date</label>
          <input
            v-model="filters.end_date"
            type="date"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          />
        </div>

        <button
          type="submit"
          class="w-full py-2.5 px-5 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition shadow-lg shadow-purple-600/20"
        >
          Search
        </button>
      </div>
    </form>

    <!-- Results List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex items-center justify-between">
        <h2 class="text-lg font-bold text-white">Search Results</h2>
        <span v-if="!loading && !error" class="text-sm text-zinc-400">{{ results.total }} results</span>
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
      @close="threadOpen = false"
      @toggle-collect="toggleCollect"
    />
  </div>
</template>
