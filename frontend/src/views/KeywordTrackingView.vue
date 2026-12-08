<script setup>
import { ref, watch, onMounted, toRefs } from 'vue'
import { Plus, Trash2, Pause, Play, ExternalLink } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { formatUtc8Date } from '../utils/time'
import UserLookupInput from '../components/UserLookupInput.vue'

const { state, navigate, notify, usePageDraft } = useSession()
const { t } = useI18n()

const { newKeyword, scopeBroadcasterId, selectedBroadcaster } = toRefs(usePageDraft('keywords', {
  newKeyword: '',
  scopeBroadcasterId: '',
  selectedBroadcaster: null,
}).value)
const data = ref({ summary: { tracked_keywords: 0 }, items: [] })

async function load() {
  const res = await api.getKeywords({ user_id: state.viewerUserId })
  data.value = {
    summary: res.summary || { tracked_keywords: (res.items || []).length },
    items: (res.items || []).map((k) => ({
      ...k,
      match_count: k.match_count ?? k.total_matches ?? 0,
    })),
  }
}

async function addKeyword() {
  const kw = newKeyword.value.trim()
  if (!kw) return
  try {
    await api.createKeyword({
      user_id: state.viewerUserId,
      broadcaster_id: scopeBroadcasterId.value || null,
      keyword: kw,
    })
    newKeyword.value = ''
    notify(t('keywords.toastTracking', { keyword: kw }), 'success')
    await load()
  } catch (err) {
    notify(err.message || t('keywords.toastAddFailed'), 'error')
  }
}

async function toggleStatus(item) {
  const next = item.status === 'active' ? 'paused' : 'active'
  await api.updateKeyword(item.keyword_id, { user_id: state.viewerUserId, status: next })
  notify(
    t('keywords.toastStatusChanged', {
      keyword: item.keyword,
      status: next === 'active' ? t('keywords.toastStatusActive') : t('keywords.toastStatusPaused'),
    }),
    'info',
  )
  await load()
}

async function removeKw(item) {
  await api.deleteKeyword(item.keyword_id, { user_id: state.viewerUserId })
  notify(t('keywords.toastRemoved', { keyword: item.keyword }), 'info')
  await load()
}

function jumpToMessages(item) {
  state.messageSearchKeyword = item.keyword
  state.messageSearchBroadcasterId = item.broadcaster_id || ''
  navigate('messages')
}

watch(() => [state.viewerUserId, state.refreshTick], load)
onMounted(load)

function formatDate(iso) {
  return formatUtc8Date(iso, t('common.unknown'))
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-white">{{ t('keywords.title') }}</h1>
      <p class="text-sm text-zinc-400 mt-1">{{ t('keywords.subtitle', { user: state.viewerUserId.replace('u_', '') }) }}</p>
    </div>

    <!-- Add Keyword Form (Figma Page 15) -->
    <form class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4" @submit.prevent="addKeyword">
      <h2 class="text-lg font-bold text-white">{{ t('keywords.addSectionTitle') }}</h2>
      <div class="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
        <div class="md:col-span-6">
          <label class="block text-xs text-zinc-400 mb-1.5">{{ t('keywords.keywordLabel') }}</label>
          <input
            v-model="newKeyword"
            type="text"
            :placeholder="t('keywords.keywordPlaceholder')"
            class="w-full bg-[#13131A] border border-zinc-700/80 rounded-xl px-4 py-2.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
          />
        </div>

        <div class="md:col-span-4">
          <UserLookupInput
            id="keyword-scope-broadcaster"
            v-model="scopeBroadcasterId"
            v-model:selected-user="selectedBroadcaster"
            :label="t('keywords.scopeLabel')"
            scope="broadcaster"
            :placeholder="t('keywords.scopePlaceholder')"
          />
        </div>

        <div class="md:col-span-2">
          <button
            type="submit"
            class="w-full py-2.5 px-4 rounded-xl bg-[#9146FF] hover:bg-[#772CE8] font-semibold text-sm text-white transition flex items-center justify-center gap-1.5"
          >
            <Plus class="w-4 h-4" /> {{ t('common.add') }}
          </button>
        </div>
      </div>
    </form>

    <!-- Tracked Keywords List -->
    <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
      <div class="flex items-center justify-between">
        <h2 class="text-lg font-bold text-white">{{ t('keywords.listTitle') }}</h2>
        <span class="text-sm text-zinc-400">{{ t('keywords.keywordsCount', { count: data.items.length }) }}</span>
      </div>

      <div v-if="data.items.length === 0" class="text-sm text-zinc-400 py-8 text-center">
        {{ t('keywords.empty') }}
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div
          v-for="kw in data.items"
          :key="kw.keyword_id"
          class="p-5 rounded-xl bg-[#252530] border border-zinc-800/80 flex flex-col justify-between gap-4"
        >
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex items-center gap-2">
                <span class="text-lg font-bold text-white">#{{ kw.keyword }}</span>
                <span
                  class="px-2 py-0.5 rounded-full text-[11px] font-semibold border"
                  :class="
                    kw.status === 'active'
                      ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                      : 'bg-zinc-600/20 text-zinc-300 border-zinc-500/30'
                  "
                >
                  {{ kw.status === 'active' ? t('keywords.statusActive') : t('keywords.statusPaused') }}
                </span>
              </div>
              <p class="text-xs text-zinc-400 mt-1">
                {{ t('keywords.scopePrefix') }} <strong class="text-zinc-200">{{ kw.broadcaster_id ? kw.broadcaster_name : t('keywords.allBroadcasters') }}</strong> · {{ t('keywords.addedOn', { date: formatDate(kw.created_at) }) }}
              </p>
            </div>

            <div class="text-right">
              <div class="text-2xl font-bold text-[#A970FF]">{{ kw.match_count }}</div>
              <div class="text-[11px] text-zinc-400">{{ t('keywords.matchedMsgs') }}</div>
            </div>
          </div>

          <div class="flex items-center justify-between pt-3 border-t border-zinc-800">
            <button
              type="button"
              class="text-xs font-semibold text-[#A970FF] hover:underline flex items-center gap-1"
              @click="jumpToMessages(kw)"
            >
              {{ t('keywords.viewMatches') }} <ExternalLink class="w-3.5 h-3.5" />
            </button>

            <div class="flex items-center gap-2">
              <button
                type="button"
                class="px-2.5 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200 flex items-center gap-1 transition"
                @click="toggleStatus(kw)"
              >
                <Pause v-if="kw.status === 'active'" class="w-3.5 h-3.5" />
                <Play v-else class="w-3.5 h-3.5" />
                {{ kw.status === 'active' ? t('keywords.pause') : t('keywords.resume') }}
              </button>
              <button
                type="button"
                class="p-1.5 rounded-lg text-zinc-400 hover:text-rose-400 hover:bg-zinc-800 transition"
                :title="t('keywords.deleteTitle')"
                @click="removeKw(kw)"
              >
                <Trash2 class="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
