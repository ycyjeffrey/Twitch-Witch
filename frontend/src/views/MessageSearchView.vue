<script setup>
import { ref, watch, onMounted } from 'vue'
import { Search, Bookmark, RefreshCw } from 'lucide-vue-next'
import { api } from '../api'
import { formatUtc8DateTime as formatTime } from '../utils/time'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { useCollectionActions } from '../composables/useCollectionActions'
import { useSearchPagination } from '../composables/useSearchPagination'
import SearchPagination from '../components/SearchPagination.vue'
import DateFilterInput from '../components/DateFilterInput.vue'
import ThreadModal from '../components/ThreadModal.vue'
import UserLookupInput from '../components/UserLookupInput.vue'

const { state, activeBroadcaster, activeViewer, notify, usePageDraft } = useSession()
const { t } = useI18n()

const filters = usePageDraft('messages', {
  keyword: '',
  broadcaster_id: '',
  selected_broadcaster: null,
  chatter_id: '',
  selected_chatter: null,
  start_date: '',
  end_date: '',
})

const resultsSectionEl = ref(null)

const {
  data: results, page, pageSize, loading, error, runSearch: search, changePage, retry,
} = useSearchPagination(api.searchMessages, () => ({ total: 0, items: [] }), notify)
const threadOpen = ref(false)
const activeThread = ref({ nodes: [] })

function changePageFromBottom(nextPage) {
  changePage(nextPage)
  resultsSectionEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const { toggleCollect: rawToggleCollect } = useCollectionActions({
  getUserId: () => state.viewerUserId,
  getItems: () => results.value.items,
  getNodes: () => activeThread.value.nodes || [],
  notify,
})

function toggleCollect(item) {
  if (!state.authenticated) {
    notify(t('messages.toastLoginToCollect'), 'info')
    return
  }
  return rawToggleCollect(item)
}

function runSearch() {
  const isBroadcaster = state.role === 'broadcaster' || state.role === 'admin'
  return search({
    keyword: filters.value.keyword,
    broadcaster_id: isBroadcaster ? state.broadcasterId : filters.value.broadcaster_id,
    chatter_id: filters.value.chatter_id,
    start_date: filters.value.start_date,
    end_date: filters.value.end_date,
    viewer_user_id: state.authenticated ? state.viewerUserId : undefined,
  })
}

async function openThread(eventId) {
  const actorUserId = state.authenticated ? state.viewerUserId : undefined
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
    filters.value.selected_broadcaster = state.users.find((u) => u.user_id === state.messageSearchBroadcasterId) || null
    state.messageSearchBroadcasterId = ''
  }
  runSearch()
})
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-white">{{ t('messages.title') }}</h1>
      <p class="text-sm text-zinc-400 mt-1">
        {{
          (state.role === 'broadcaster' || state.role === 'admin')
            ? t('messages.subtitleBroadcaster', { name: activeBroadcaster?.user_name || state.broadcasterId })
            : state.authenticated
              ? t('messages.subtitleViewer', { name: activeViewer?.user_name || state.authUser?.user_name || state.viewerUserId })
              : t('messages.subtitleGuest')
        }}
      </p>
    </div>

    <!-- Filter Panel (Figma Page 11) -->
    <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="runSearch">
      <div>
        <label class="block text-xs text-zinc-400 mb-1.5">{{ t('messages.searchLabel') }}</label>
        <div class="relative">
          <Search class="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            v-model="filters.keyword"
            type="text"
            :placeholder="t('messages.searchPlaceholder')"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
          />
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3 items-end">
        <div v-if="state.role === 'broadcaster' || state.role === 'admin'">
          <label class="block text-xs text-zinc-400 mb-1.5">{{ t('messages.activeChannel') }}</label>
          <div class="w-full bg-[#13131A]/70 border border-zinc-800 rounded-xl px-3 py-2.5 text-sm font-medium text-purple-300 truncate">
            {{ activeBroadcaster?.user_name || state.broadcasterId }}
          </div>
        </div>

        <UserLookupInput
          v-else
          id="message-filter-broadcaster"
          v-model="filters.broadcaster_id"
          v-model:selected-user="filters.selected_broadcaster"
          :label="t('messages.broadcasterLabel')"
          scope="broadcaster"
          :placeholder="t('messages.broadcasterPlaceholder')"
        />

        <UserLookupInput
          id="message-filter-chatter"
          v-model="filters.chatter_id"
          v-model:selected-user="filters.selected_chatter"
          :label="t('messages.chatterLabel')"
          scope="chatter"
          :broadcaster-id="(state.role === 'broadcaster' || state.role === 'admin') ? state.broadcasterId : filters.broadcaster_id"
          :placeholder="t('messages.chatterPlaceholder')"
        />

        <DateFilterInput
          id="message-start-date"
          v-model="filters.start_date"
          :label="t('common.startDate')"
        />

        <DateFilterInput
          id="message-end-date"
          v-model="filters.end_date"
          :label="t('common.endDate')"
        />

        <button
          type="submit"
          class="w-full py-2.5 px-5 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition shadow-lg shadow-purple-600/20 cursor-pointer"
        >
          {{ t('common.search') }}
        </button>
      </div>
    </form>

    <!-- Results List -->
    <div ref="resultsSectionEl" class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex items-center justify-between">
        <h2 class="text-lg font-bold text-white">{{ t('messages.resultsTitle') }}</h2>
        <div class="flex items-center gap-3">
          <span v-if="!loading && !error" class="text-sm text-zinc-400">{{ t('common.resultsCount', { count: results.total }) }}</span>
          <button
            type="button"
            :disabled="loading"
            :aria-label="t('messages.refreshAria')"
            :title="t('common.refreshResults')"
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
                {{ t('messages.replyBadge') }}
              </span>
            </div>
            <p class="text-sm text-zinc-100">{{ msg.message }}</p>
            <div class="text-xs text-zinc-500">{{ t('common.channelPrefix', { name: msg.broadcaster_name }) }}</div>
          </div>

          <div class="flex flex-col items-end justify-between gap-3 shrink-0">
            <div class="flex items-center gap-2 text-xs text-zinc-400">
              <span>{{ formatTime(msg.occurred_at) }}</span>
              <button
                v-if="state.authenticated && state.role === 'viewer'"
                type="button"
                class="p-1.5 rounded-lg hover:bg-zinc-700/60 transition"
                :class="msg.is_collected ? 'text-[#A970FF]' : 'text-zinc-400'"
                :title="t('common.saveToCollections')"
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
              {{ t('common.viewThread') }}
            </button>
          </div>
        </div>
      </div>

      <SearchPagination
        position="bottom"
        :total="results.total"
        :count="results.items.length"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="error"
        @change-page="changePageFromBottom"
        @retry="retry"
      />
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
