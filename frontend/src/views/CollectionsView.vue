<script setup>
import { ref, watch, onMounted, toRefs } from 'vue'
import { BookmarkMinus } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useCollectionActions } from '../composables/useCollectionActions'
import EventBadge from '../components/EventBadge.vue'
import ThreadModal from '../components/ThreadModal.vue'

const { state, notify, usePageDraft } = useSession()

const { activeTab, sortBy } = toRefs(usePageDraft('collections', { activeTab: 'all', sortBy: 'collected_at' }).value)
const data = ref({ total: 0, items: [] })
const threadOpen = ref(false)
const activeThread = ref({ nodes: [] })

const { toggleCollect: changeCollection } = useCollectionActions({
  getUserId: () => state.viewerUserId,
  getItems: () => data.value.items,
  getNodes: () => activeThread.value.nodes || [],
  notify,
})

const tabs = [
  { id: 'all', label: 'All Items' },
  { id: 'message', label: 'Messages' },
  { id: 'follow', label: 'Follow' },
  { id: 'sub', label: 'Subscription' },
  { id: 'cheer', label: 'Bits Cheer' },
  { id: 'gifting_sub', label: 'Gift Subs' },
]

async function load() {
  data.value = await api.getCollections({
    user_id: state.viewerUserId,
    event_type: activeTab.value,
    sort: sortBy.value,
  })
}

async function uncollect(item) {
  await toggleCollect(item, false)
}

async function toggleCollect(item, collected = !item.is_collected) {
  if (!await changeCollection(item, collected)) return

  data.value.items = data.value.items.filter((saved) => saved.is_collected)
  data.value.total = data.value.items.length
  try {
    await load()
  } catch (err) {
    notify(`Collections changed, but refresh failed: ${err.message || 'Please try again'}`, 'error')
  }
}

async function openThread(eventId) {
  activeThread.value = await api.getMessageThread(eventId, { viewer_user_id: state.viewerUserId })
  threadOpen.value = true
}

watch(() => [state.viewerUserId, state.refreshTick, activeTab.value, sortBy.value], load)
onMounted(load)

function formatTime(iso) {
  return iso ? iso.replace('T', ' ').slice(0, 16) : ''
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-white">Collections</h1>
      <p class="text-sm text-zinc-400 mt-1">Manage your saved messages and events ({{ state.viewerUserId.replace('u_', '') }})</p>
    </div>

    <!-- Filter Tabs + Sort Dropdown (Figma Page 14, fixed 'Gift Subs' typo) -->
    <div class="flex flex-wrap items-end justify-between gap-4">
      <div class="flex flex-wrap gap-2">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="px-4 py-2 rounded-xl text-xs font-semibold transition"
          :class="
            activeTab === t.id
              ? 'bg-[#9146FF] text-white shadow-lg shadow-purple-600/20'
              : 'bg-[#1C1C24] text-zinc-400 hover:text-white border border-zinc-800'
          "
          @click="activeTab = t.id"
        >
          {{ t.label }}
        </button>
      </div>

      <div>
        <label class="block text-xs text-zinc-400 mb-1">Sort</label>
        <select
          v-model="sortBy"
          class="bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-4 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
        >
          <option value="collected_at">Saved Time</option>
          <option value="occurred_at">Event Time</option>
          <option value="broadcaster">Broadcaster</option>
        </select>
      </div>
    </div>

    <!-- Saved Items List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex items-center justify-between">
        <h2 class="text-lg font-bold text-white">Saved Items</h2>
        <span class="text-sm text-zinc-400">{{ data.total }} saved items</span>
      </div>

      <div v-if="data.items.length === 0" class="text-sm text-zinc-400 py-8 text-center">
        No saved items in this category yet. Bookmark messages or events to collect them!
      </div>

      <div class="space-y-3">
        <div
          v-for="item in data.items"
          :key="item.event_id"
          class="p-4 rounded-xl bg-[#252530] border border-zinc-800/80 flex items-start justify-between gap-4"
        >
          <div class="space-y-1.5">
            <div class="flex items-center gap-2">
              <span class="font-semibold text-sm text-[#A970FF]">{{ item.user_name }}</span>
              <EventBadge :type="item.event_type" :sub-badge="item.sub_badge" />
            </div>
            <p class="text-sm text-zinc-100">{{ item.summary }}</p>
            <div class="text-xs text-zinc-500">
              Channel: {{ item.broadcaster_name }} · {{ formatTime(item.occurred_at) }}
            </div>
          </div>

          <div class="flex flex-col items-end justify-between gap-3 shrink-0">
            <button
              type="button"
              class="p-1.5 rounded-lg text-zinc-400 hover:text-rose-400 hover:bg-zinc-700/50 transition"
              title="Remove from Collections"
              @click="uncollect(item)"
            >
              <BookmarkMinus class="w-4 h-4" />
            </button>
            <button
              v-if="item.event_type === 'message'"
              type="button"
              class="text-xs font-semibold text-[#A970FF] hover:underline"
              @click="openThread(item.event_id)"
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
