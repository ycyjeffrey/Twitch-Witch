<script setup>
import { ref, computed, watch, onMounted, toRefs } from 'vue'
import { Radio, Tag, Plus, X, Trash2, StopCircle, Filter } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'

const { state, notify, usePageDraft } = useSession()

const streams = ref([])
const tags = ref([])

const { streamForm, tagForm, filterTagId } = toRefs(usePageDraft('streams', {
  streamForm: { title: '', game_name: 'Valorant' },
  tagForm: { tag_name: '', description: '' },
  filterTagId: '',
}).value)
const selectedTagByStream = ref({})

const activeFilterTag = computed(() =>
  tags.value.find((t) => String(t.tag_id) === String(filterTagId.value)) || null,
)

async function load() {
  try {
    const tagRes = await api.getTags({ broadcaster_id: state.broadcasterId })
    tags.value = tagRes.items || []
    if (filterTagId.value && !tags.value.some((t) => String(t.tag_id) === String(filterTagId.value))) {
      filterTagId.value = ''
    }
    const stRes = await api.getStreams({
      broadcaster_id: state.broadcasterId,
      tag_id: filterTagId.value || undefined,
    })
    streams.value = stRes.items || []
  } catch (err) {
    notify(err.message, 'error')
  }
}

function toggleTagFilter(tagId) {
  const normalized = String(tagId)
  filterTagId.value = String(filterTagId.value) === normalized ? '' : normalized
}

async function startStream() {
  if (!streamForm.value.title.trim()) return
  try {
    await api.createStream({
      broadcaster_id: state.broadcasterId,
      title: streamForm.value.title.trim(),
      game_name: streamForm.value.game_name.trim() || 'Just Chatting',
    })
    streamForm.value.title = ''
    notify('Started new stream session!', 'success')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function endStream(st) {
  try {
    await api.updateStream(st.stream_id, { ended_at: new Date().toISOString() })
    notify(`Ended stream "${st.title}"`, 'info')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function createTag() {
  if (!tagForm.value.tag_name.trim()) return
  try {
    await api.createTag({
      broadcaster_id: state.broadcasterId,
      tag_name: tagForm.value.tag_name.trim(),
      description: tagForm.value.description.trim(),
    })
    tagForm.value.tag_name = ''
    tagForm.value.description = ''
    notify('Created custom channel tag!', 'success')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function removeTagDef(tag) {
  try {
    await api.deleteTag(tag.tag_id, { broadcaster_id: state.broadcasterId })
    const wasFiltered = String(filterTagId.value) === String(tag.tag_id)
    if (wasFiltered) {
      filterTagId.value = ''
    }
    notify(`Deleted tag "${tag.tag_name}"`, 'info')
    if (!wasFiltered) {
      await load()
    }
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function attachTag(st) {
  const tagId = selectedTagByStream.value[st.stream_id]
  if (!tagId) return
  try {
    await api.addStreamTag(st.stream_id, { broadcaster_id: state.broadcasterId, tag_id: tagId })
    selectedTagByStream.value[st.stream_id] = ''
    notify('Attached tag to stream!', 'success')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function detachTag(st, tagId) {
  try {
    await api.removeStreamTag(st.stream_id, tagId, { broadcaster_id: state.broadcasterId })
    notify('Removed tag from stream', 'info')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

watch(() => state.broadcasterId, () => {
  filterTagId.value = ''
  selectedTagByStream.value = {}
}, { flush: 'sync' })
watch(() => [state.broadcasterId, filterTagId.value, state.refreshTick], load)
onMounted(load)

function formatTime(iso) {
  return iso ? iso.replace('T', ' ').slice(0, 16) : ''
}
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h1 class="text-3xl font-bold text-white">Stream Management</h1>
        <p class="text-sm text-zinc-400 mt-1">Manage stream sessions and custom channel tags (tag + stream_tag M:N)</p>
      </div>
      <span
        v-if="state.role !== 'broadcaster'"
        class="px-3 py-1 rounded-full text-xs bg-amber-500/15 text-amber-300 border border-amber-500/30"
      >
        Switch to Broadcaster in sidebar for full channel context
      </span>
    </div>

    <!-- Top Management Forms -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="startStream">
        <h2 class="text-lg font-bold text-white flex items-center gap-2">
          <Radio class="w-4 h-4 text-rose-400" /> Start Stream Session
        </h2>
        <div class="space-y-3">
          <div>
            <label class="block text-xs text-zinc-400 mb-1">Stream Title</label>
            <input
              v-model="streamForm.title"
              type="text"
              placeholder="e.g. Finals Scrims w/ Squad!"
              class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3.5 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>
          <div class="flex gap-3 items-end">
            <div class="flex-1">
              <label class="block text-xs text-zinc-400 mb-1">Category / Game</label>
              <input
                v-model="streamForm.game_name"
                type="text"
                class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3.5 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
              />
            </div>
            <button
              type="submit"
              class="px-5 py-2 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] text-sm font-semibold text-white transition flex items-center gap-1.5"
            >
              <Plus class="w-4 h-4" /> Create
            </button>
          </div>
        </div>
      </form>

      <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="createTag">
        <h2 class="text-lg font-bold text-white flex items-center gap-2">
          <Tag class="w-4 h-4 text-[#A970FF]" /> Custom Channel Tags
        </h2>
        <div class="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end">
          <div class="sm:col-span-4">
            <label class="block text-xs text-zinc-400 mb-1">Tag Name</label>
            <input
              v-model="tagForm.tag_name"
              type="text"
              placeholder="e.g. Tournament"
              class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>
          <div class="sm:col-span-5">
            <label class="block text-xs text-zinc-400 mb-1">Description</label>
            <input
              v-model="tagForm.description"
              type="text"
              placeholder="Optional description"
              class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>
          <div class="sm:col-span-3">
            <button
              type="submit"
              class="w-full py-2 px-3 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] text-sm font-semibold text-white transition"
            >
              + Add Tag
            </button>
          </div>
        </div>

        <div class="flex flex-wrap gap-2 pt-1">
          <div
            v-for="tg in tags"
            :key="tg.tag_id"
            class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs transition"
            :class="
              String(filterTagId) === String(tg.tag_id)
                ? 'bg-[#9146FF]/20 border-[#9146FF] text-white'
                : 'bg-[#252530] border-zinc-700 text-zinc-200'
            "
          >
            <button
              type="button"
              class="font-semibold text-[#A970FF] hover:text-white transition cursor-pointer"
              :title="`Filter stream sessions by #${tg.tag_name}`"
              @click="toggleTagFilter(tg.tag_id)"
            >
              #{{ tg.tag_name }}
            </button>
            <button
              type="button"
              class="text-zinc-400 hover:text-rose-400 cursor-pointer"
              title="Delete tag"
              @click="removeTagDef(tg)"
            >
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
          <span v-if="!tags.length" class="text-xs text-zinc-500">No custom tags yet — create one above to categorize streams.</span>
        </div>
      </form>
    </div>

    <!-- Stream Sessions List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <h2 class="text-lg font-bold text-white">Channel Stream Sessions</h2>
          <span class="text-sm text-zinc-400">({{ streams.length }} sessions)</span>
        </div>

        <!-- Direct Tag Filter Bar (B11) -->
        <div class="flex flex-wrap items-center gap-2">
          <label for="stream-filter-tag" class="inline-flex items-center gap-1.5 text-xs text-zinc-400">
            <Filter class="w-3.5 h-3.5 text-[#A970FF]" />
            Filter by Tag
          </label>
          <select
            id="stream-filter-tag"
            v-model="filterTagId"
            class="bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">All Tags</option>
            <option v-for="tg in tags" :key="tg.tag_id" :value="String(tg.tag_id)">
              #{{ tg.tag_name }}
            </option>
          </select>
          <button
            v-if="filterTagId"
            type="button"
            class="px-2.5 py-1.5 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200 transition cursor-pointer"
            @click="filterTagId = ''"
          >
            Clear
          </button>
        </div>
      </div>

      <div
        v-if="activeFilterTag"
        class="flex items-center justify-between gap-2 px-3.5 py-2 rounded-xl bg-[#9146FF]/10 border border-[#9146FF]/30 text-xs text-purple-200"
      >
        <span>
          Showing stream sessions tagged with <strong class="text-white">#{{ activeFilterTag.tag_name }}</strong>
          <span v-if="activeFilterTag.description" class="text-zinc-400"> — {{ activeFilterTag.description }}</span>
        </span>
        <button type="button" class="text-[#A970FF] hover:text-white font-semibold cursor-pointer" @click="filterTagId = ''">
          Show all
        </button>
      </div>

      <div v-if="!streams.length" class="py-8 text-center text-sm text-zinc-400 space-y-2">
        <p v-if="activeFilterTag">No stream sessions match tag <strong class="text-zinc-200">#{{ activeFilterTag.tag_name }}</strong>.</p>
        <p v-else>No stream sessions recorded for this channel yet.</p>
        <button
          v-if="filterTagId"
          type="button"
          class="px-3.5 py-1.5 rounded-xl bg-[#9146FF]/20 hover:bg-[#9146FF]/30 text-xs font-semibold text-purple-200 transition cursor-pointer"
          @click="filterTagId = ''"
        >
          Reset Tag Filter
        </button>
      </div>

      <div v-else class="space-y-3">
        <div
          v-for="st in streams"
          :key="st.stream_id"
          class="p-5 rounded-xl bg-[#252530] border border-zinc-800/80 flex flex-col lg:flex-row lg:items-center justify-between gap-4"
        >
          <div class="space-y-2">
            <div class="flex flex-wrap items-center gap-2">
              <span
                v-if="!st.ended_at"
                class="px-2 py-0.5 rounded-md bg-rose-500 text-white text-[11px] font-bold uppercase tracking-wide animate-pulse"
              >
                LIVE
              </span>
              <span v-else class="px-2 py-0.5 rounded-md bg-zinc-700 text-zinc-300 text-[11px] font-semibold">
                VOD
              </span>
              <h3 class="text-base font-bold text-white">{{ st.title }}</h3>
              <span class="text-xs px-2.5 py-0.5 rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30">
                {{ st.stream_category || st.game_name }}
              </span>
            </div>

            <div class="text-xs text-zinc-400">
              Started: {{ formatTime(st.started_at) }}
              <span v-if="st.ended_at"> · Ended: {{ formatTime(st.ended_at) }}</span>
              · <strong class="text-zinc-200">{{ st.message_count ?? 0 }}</strong> msgs ·
              <strong class="text-zinc-200">{{ st.new_follows ?? 0 }}</strong> follows ·
              <strong class="text-zinc-200">{{ st.new_subs ?? 0 }}</strong> subs ·
              <strong class="text-amber-300">{{ (st.cheer_bits ?? 0).toLocaleString() }}</strong> bits
            </div>

            <!-- Attached Tags -->
            <div class="flex flex-wrap items-center gap-2 pt-1">
              <span
                v-for="tg in st.tags"
                :key="tg.tag_id"
                class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border text-xs transition"
                :class="
                  String(filterTagId) === String(tg.tag_id)
                    ? 'bg-[#9146FF]/25 border-[#9146FF] text-white'
                    : 'bg-[#181820] border-purple-500/30 text-purple-200'
                "
              >
                <button
                  type="button"
                  class="hover:text-white cursor-pointer"
                  :title="`Filter sessions by #${tg.tag_name}`"
                  @click="toggleTagFilter(tg.tag_id)"
                >
                  #{{ tg.tag_name }}
                </button>
                <button type="button" class="hover:text-rose-400 cursor-pointer" @click="detachTag(st, tg.tag_id)">
                  <X class="w-3 h-3" />
                </button>
              </span>

              <div class="inline-flex items-center gap-1.5">
                <select
                  v-model="selectedTagByStream[st.stream_id]"
                  class="bg-[#13131A] border border-zinc-700 rounded-lg px-2.5 py-1 text-xs text-zinc-200 focus:outline-none focus:border-[#9146FF]"
                >
                  <option value="">+ Attach Tag...</option>
                  <option
                    v-for="tg in tags.filter((cand) => !st.tags.some((existing) => existing.tag_id === cand.tag_id))"
                    :key="tg.tag_id"
                    :value="tg.tag_id"
                  >
                    {{ tg.tag_name }}
                  </option>
                </select>
                <button
                  v-if="selectedTagByStream[st.stream_id]"
                  type="button"
                  class="px-2.5 py-1 rounded-lg bg-[#9146FF] text-xs font-semibold text-white"
                  @click="attachTag(st)"
                >
                  Save
                </button>
              </div>
            </div>
          </div>

          <div v-if="!st.ended_at" class="shrink-0">
            <button
              type="button"
              class="px-3.5 py-2 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-xs font-semibold text-rose-300 flex items-center gap-1.5 transition"
              @click="endStream(st)"
            >
              <StopCircle class="w-4 h-4" /> End Stream
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
