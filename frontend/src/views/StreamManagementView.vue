<script setup>
import { ref, computed, watch, onMounted, toRefs } from 'vue'
import { Tag, X, Trash2, Filter, Pencil, AlertTriangle, RefreshCw } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { formatUtc8DateTime as formatTime } from '../utils/time'

const { state, isAdminInspectingOther, notify, usePageDraft } = useSession()
const { t } = useI18n()

const streams = ref([])
const tags = ref([])

const { tagForm, filterTagId } = toRefs(usePageDraft('streams', {
  tagForm: { tag_name: '', description: '' },
  filterTagId: '',
}).value)
const selectedTagByStream = ref({})
const editingTag = ref(null)
const editForm = ref({ tag_name: '', description: '' })
const editSaving = ref(false)
const editConflict = ref(false)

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
    notify(t('streams.toastTagCreated'), 'success')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

function startEditTag(tg) {
  editingTag.value = {
    tag_id: tg.tag_id,
    original_name: tg.tag_name,
    expected_updated_at: tg.updated_at,
  }
  editForm.value = {
    tag_name: tg.tag_name || '',
    description: tg.description || '',
  }
  editConflict.value = false
}

function cancelEditTag() {
  editingTag.value = null
  editConflict.value = false
}

async function reloadLatestForEdit() {
  await load()
  if (!editingTag.value) return
  const fresh = tags.value.find((tg) => String(tg.tag_id) === String(editingTag.value.tag_id))
  if (!fresh) {
    cancelEditTag()
    notify(t('streams.toastTagMissingOnReload'), 'info')
    return
  }
  startEditTag(fresh)
}

async function saveEditTag() {
  if (!editingTag.value || !editForm.value.tag_name.trim() || editSaving.value) return
  editSaving.value = true
  try {
    await api.updateTag(editingTag.value.tag_id, {
      broadcaster_id: state.broadcasterId,
      tag_name: editForm.value.tag_name.trim(),
      description: editForm.value.description.trim(),
      expected_updated_at: editingTag.value.expected_updated_at,
    })
    notify(t('streams.toastTagUpdated'), 'success')
    cancelEditTag()
    await load()
  } catch (err) {
    if (err?.status === 409 && /modified|reload/i.test(err.message || '')) {
      editConflict.value = true
      notify(t('streams.toastTagConflict'), 'error')
      await load()
    } else {
      notify(err.message, 'error')
    }
  } finally {
    editSaving.value = false
  }
}

async function removeTagDef(tag) {
  try {
    await api.deleteTag(tag.tag_id, { broadcaster_id: state.broadcasterId })
    if (editingTag.value && String(editingTag.value.tag_id) === String(tag.tag_id)) {
      cancelEditTag()
    }
    const wasFiltered = String(filterTagId.value) === String(tag.tag_id)
    if (wasFiltered) {
      filterTagId.value = ''
    }
    notify(t('streams.toastTagDeleted', { name: tag.tag_name }), 'info')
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
    notify(t('streams.toastTagAttached'), 'success')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

async function detachTag(st, tagId) {
  try {
    await api.removeStreamTag(st.stream_id, tagId, { broadcaster_id: state.broadcasterId })
    notify(t('streams.toastTagDetached'), 'info')
    await load()
  } catch (err) {
    notify(err.message, 'error')
  }
}

watch(() => state.broadcasterId, () => {
  filterTagId.value = ''
  selectedTagByStream.value = {}
  cancelEditTag()
}, { flush: 'sync' })
watch(() => [state.broadcasterId, filterTagId.value, state.refreshTick], load)
onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h1 class="text-3xl font-bold text-white">{{ t('streams.title') }}</h1>
        <p class="text-sm text-zinc-400 mt-1">
          {{ t('streams.subtitle') }}
        </p>
      </div>
    </div>

    <!-- Custom Channel Tags -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-bold text-white flex items-center gap-2">
          <Tag class="w-4 h-4 text-[#A970FF]" /> {{ t('streams.customTagsTitle') }}
        </h2>
        <span
          v-if="isAdminInspectingOther"
          class="text-xs px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-200 font-medium"
        >
          {{ t('streams.readOnlyAdminBadge') }}
        </span>
      </div>
      <form
        v-if="!isAdminInspectingOther"
        class="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end"
        @submit.prevent="createTag"
      >
        <div class="sm:col-span-4">
          <label class="block text-xs text-zinc-400 mb-1">{{ t('streams.tagNameLabel') }}</label>
          <input
            v-model="tagForm.tag_name"
            type="text"
            :placeholder="t('streams.tagNamePlaceholder')"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
          />
        </div>
        <div class="sm:col-span-5">
          <label class="block text-xs text-zinc-400 mb-1">{{ t('streams.descriptionLabel') }}</label>
          <input
            v-model="tagForm.description"
            type="text"
            :placeholder="t('streams.descriptionPlaceholder')"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
          />
        </div>
        <div class="sm:col-span-3">
          <button
            type="submit"
            class="w-full py-2 px-3 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] text-sm font-semibold text-white transition cursor-pointer"
          >
            {{ t('streams.addTagBtn') }}
          </button>
        </div>
      </form>

      <div class="flex flex-wrap gap-2 pt-1">
        <div
          v-for="tg in tags"
          :key="tg.tag_id"
          class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs transition"
          :class="
            String(filterTagId) === String(tg.tag_id)
              ? 'bg-[#9146FF]/20 border-[#9146FF] text-white'
              : editingTag && String(editingTag.tag_id) === String(tg.tag_id)
                ? 'bg-amber-500/15 border-amber-500/60 text-white'
                : 'bg-[#252530] border-zinc-700 text-zinc-200'
          "
        >
          <button
            type="button"
            class="font-semibold text-[#A970FF] hover:text-white transition cursor-pointer"
            :title="t('streams.filterByTagTitle', { name: tg.tag_name })"
            @click="toggleTagFilter(tg.tag_id)"
          >
            #{{ tg.tag_name }}
          </button>
          <button
            v-if="!isAdminInspectingOther"
            type="button"
            class="text-zinc-400 hover:text-amber-300 cursor-pointer"
            :title="t('streams.editTagTitle')"
            @click="startEditTag(tg)"
          >
            <Pencil class="w-3 h-3" />
          </button>
          <button
            v-if="!isAdminInspectingOther"
            type="button"
            class="text-zinc-400 hover:text-rose-400 cursor-pointer"
            :title="t('streams.deleteTagTitle')"
            @click="removeTagDef(tg)"
          >
            <Trash2 class="w-3 h-3" />
          </button>
        </div>
        <span v-if="!tags.length" class="text-xs text-zinc-500">
          {{ isAdminInspectingOther ? t('streams.noTagsAdmin') : t('streams.noTagsSelf') }}
        </span>
      </div>

      <!-- Inline Tag Editor (Optimistic Locking / 409 Conflict Demo) -->
      <form
        v-if="editingTag && !isAdminInspectingOther"
        class="mt-3 p-4 rounded-xl bg-[#13131A] border border-zinc-700/80 space-y-3"
        @submit.prevent="saveEditTag"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-bold text-white">
              {{ t('streams.editTagHeading', { name: editingTag.original_name }) }}
            </h3>
            <p v-if="editingTag.expected_updated_at" class="text-[11px] font-mono text-zinc-400 mt-0.5">
              {{ t('streams.tagUpdatedAtHint', { time: formatTime(editingTag.expected_updated_at) }) }}
            </p>
          </div>
          <button
            type="button"
            class="text-zinc-400 hover:text-white cursor-pointer"
            :title="t('common.close')"
            @click="cancelEditTag"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div
          v-if="editConflict"
          class="p-3 rounded-xl bg-rose-500/15 border border-rose-500/40 text-xs text-rose-200 flex flex-wrap items-center justify-between gap-3"
        >
          <div class="flex items-start gap-2 min-w-0">
            <AlertTriangle class="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <div class="space-y-0.5">
              <div class="font-semibold text-rose-100">{{ t('streams.tagConflictTitle') }}</div>
              <p class="text-rose-200/90">{{ t('streams.tagConflictDesc') }}</p>
            </div>
          </div>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-xs font-semibold text-white transition cursor-pointer shrink-0"
            @click="reloadLatestForEdit"
          >
            <RefreshCw class="w-3.5 h-3.5" /> {{ t('streams.reloadLatestTagBtn') }}
          </button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end">
          <div class="sm:col-span-4">
            <label class="block text-xs text-zinc-400 mb-1">{{ t('streams.tagNameLabel') }}</label>
            <input
              v-model="editForm.tag_name"
              type="text"
              required
              :placeholder="t('streams.tagNamePlaceholder')"
              class="w-full bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>
          <div class="sm:col-span-5">
            <label class="block text-xs text-zinc-400 mb-1">{{ t('streams.descriptionLabel') }}</label>
            <input
              v-model="editForm.description"
              type="text"
              :placeholder="t('streams.descriptionPlaceholder')"
              class="w-full bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>
          <div class="sm:col-span-3 flex items-center gap-2">
            <button
              type="submit"
              :disabled="editSaving || !editForm.tag_name.trim()"
              class="flex-1 py-2 px-3 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] disabled:opacity-50 text-sm font-semibold text-white transition cursor-pointer"
            >
              {{ editSaving ? t('streams.savingBtn') : t('streams.saveChangesBtn') }}
            </button>
            <button
              type="button"
              class="py-2 px-3 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-sm font-medium text-zinc-200 transition cursor-pointer"
              @click="cancelEditTag"
            >
              {{ t('common.cancel') }}
            </button>
          </div>
        </div>
      </form>
    </div>

    <!-- Stream Sessions List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <h2 class="text-lg font-bold text-white">{{ t('streams.sessionsTitle') }}</h2>
          <span class="text-sm text-zinc-400">{{ t('streams.sessionsCount', { count: streams.length }) }}</span>
        </div>

        <!-- Direct Tag Filter Bar (B11) -->
        <div class="flex flex-wrap items-center gap-2">
          <label for="stream-filter-tag" class="inline-flex items-center gap-1.5 text-xs text-zinc-400">
            <Filter class="w-3.5 h-3.5 text-[#A970FF]" />
            {{ t('streams.filterByTagLabel') }}
          </label>
          <select
            id="stream-filter-tag"
            v-model="filterTagId"
            class="bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option value="">{{ t('streams.allTagsOption') }}</option>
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
            {{ t('common.clear') }}
          </button>
        </div>
      </div>

      <div
        v-if="activeFilterTag"
        class="flex items-center justify-between gap-2 px-3.5 py-2 rounded-xl bg-[#9146FF]/10 border border-[#9146FF]/30 text-xs text-purple-200"
      >
        <span>
          {{ t('streams.filteringBanner') }} <strong class="text-white">#{{ activeFilterTag.tag_name }}</strong>
          <span v-if="activeFilterTag.description" class="text-zinc-400"> — {{ activeFilterTag.description }}</span>
        </span>
        <button type="button" class="text-[#A970FF] hover:text-white font-semibold cursor-pointer" @click="filterTagId = ''">
          {{ t('streams.showAll') }}
        </button>
      </div>

      <div v-if="!streams.length" class="py-8 text-center text-sm text-zinc-400 space-y-2">
        <p v-if="activeFilterTag">{{ t('streams.emptyFiltered') }} <strong class="text-zinc-200">#{{ activeFilterTag.tag_name }}</strong>.</p>
        <p v-else>{{ t('streams.emptyAll') }}</p>
        <button
          v-if="filterTagId"
          type="button"
          class="px-3.5 py-1.5 rounded-xl bg-[#9146FF]/20 hover:bg-[#9146FF]/30 text-xs font-semibold text-purple-200 transition cursor-pointer"
          @click="filterTagId = ''"
        >
          {{ t('streams.resetTagFilter') }}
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
                {{ t('streams.liveBadge') }}
              </span>
              <span v-else class="px-2 py-0.5 rounded-md bg-zinc-700 text-zinc-300 text-[11px] font-semibold">
                {{ t('streams.vodBadge') }}
              </span>
              <h3 class="text-base font-bold text-white">{{ st.title }}</h3>
              <span class="text-xs px-2.5 py-0.5 rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30">
                {{ st.stream_category || st.game_name }}
              </span>
            </div>

            <div class="text-xs text-zinc-400">
              {{ t('streams.startedLabel') }} {{ formatTime(st.started_at) }}
              <span v-if="st.ended_at"> · {{ t('streams.endedLabel') }} {{ formatTime(st.ended_at) }}</span>
              · <strong class="text-zinc-200">{{ st.message_count ?? 0 }}</strong> {{ t('streams.statMsgs') }} ·
              <strong class="text-zinc-200">{{ st.new_follows ?? 0 }}</strong> {{ t('streams.statFollows') }} ·
              <strong class="text-zinc-200">{{ st.new_subs ?? 0 }}</strong> {{ t('streams.statSubs') }} ·
              <strong class="text-amber-300">{{ (st.cheer_bits ?? 0).toLocaleString() }}</strong> {{ t('streams.statBits') }}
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
                  :title="t('streams.filterByTagTitle', { name: tg.tag_name })"
                  @click="toggleTagFilter(tg.tag_id)"
                >
                  #{{ tg.tag_name }}
                </button>
                <button
                  v-if="!isAdminInspectingOther"
                  type="button"
                  class="hover:text-rose-400 cursor-pointer"
                  @click="detachTag(st, tg.tag_id)"
                >
                  <X class="w-3 h-3" />
                </button>
              </span>

              <div v-if="!isAdminInspectingOther" class="inline-flex items-center gap-1.5">
                <select
                  v-model="selectedTagByStream[st.stream_id]"
                  class="bg-[#13131A] border border-zinc-700 rounded-lg px-2.5 py-1 text-xs text-zinc-200 focus:outline-none focus:border-[#9146FF]"
                >
                  <option value="">{{ t('streams.attachTagPlaceholder') }}</option>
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
                  {{ t('common.save') }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
