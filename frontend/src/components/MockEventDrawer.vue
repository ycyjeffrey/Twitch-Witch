<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  X,
  Zap,
  Send,
  MessageSquare,
  UserPlus,
  Star,
  Gift,
  Sparkles,
  Radio,
  Clock,
  Trash2,
  Loader2,
} from 'lucide-vue-next'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { api } from '../api'

const {
  state,
  broadcasters,
  viewers,
  closeMockDrawer,
  triggerRefresh,
  notify,
} = useSession()

const { t } = useI18n()

const EVENT_TYPES = [
  'channel.chat.message',
  'channel.follow',
  'channel.subscribe',
  'channel.subscription.end',
  'channel.subscription.gift',
  'channel.cheer',
  'stream.online',
  'stream.offline',
]

const INTERACTIVE_TYPES = new Set([
  'channel.chat.message',
  'channel.follow',
  'channel.subscribe',
  'channel.subscription.end',
  'channel.subscription.gift',
  'channel.cheer',
])

const TIER_OPTIONS = [
  { value: '1000', labelKey: 'mockDrawer.tier1' },
  { value: '2000', labelKey: 'mockDrawer.tier2' },
  { value: '3000', labelKey: 'mockDrawer.tier3' },
]

function resolveDefaultBroadcaster() {
  return state.broadcasterId || broadcasters.value[0]?.user_id || 'u_shroud'
}

function resolveDefaultViewer() {
  const nonBroadcaster = viewers.value.find((u) => !u.is_broadcaster)
  return nonBroadcaster?.user_id || viewers.value[0]?.user_id || state.authUser?.user_id || 'u_viewer1'
}

const form = reactive({
  broadcaster_id: resolveDefaultBroadcaster(),
  subscription_type: 'channel.chat.message',
  user_id: resolveDefaultViewer(),
  message: 'PogChamp! Amazing play!',
  color: '#9146FF',
  reply_to_event_id: '',
  tier: '1000',
  is_gift: false,
  total: 5,
  is_anonymous: false,
  bits: 500,
  title: 'Ranked Grind & Viewer Games',
  game_name: 'VALORANT',
})

const emitting = ref(false)
const recentLogs = ref([])
let logSeq = 0

const broadcasterOptions = computed(() => {
  if (broadcasters.value.length > 0) return broadcasters.value
  return [{ user_id: form.broadcaster_id || 'u_shroud', user_name: form.broadcaster_id || 'u_shroud', user_login: form.broadcaster_id || 'u_shroud' }]
})

const viewerOptions = computed(() => {
  if (viewers.value.length > 0) return viewers.value
  const fallbackId = form.user_id || 'u_viewer1'
  return [{ user_id: fallbackId, user_name: fallbackId, user_login: fallbackId }]
})

const isInteractiveEvent = computed(() => INTERACTIVE_TYPES.has(form.subscription_type))
const supportsAnonymous = computed(
  () => form.subscription_type === 'channel.subscription.gift' || form.subscription_type === 'channel.cheer',
)
const actorDisabled = computed(() => supportsAnonymous.value && form.is_anonymous)

watch(
  () => state.broadcasterId,
  (nextId) => {
    if (nextId) {
      form.broadcaster_id = nextId
    }
  },
)

watch(
  broadcasters,
  (list) => {
    if (list.length === 0) return
    const exists = list.some((b) => b.user_id === form.broadcaster_id)
    if (!exists) {
      form.broadcaster_id = resolveDefaultBroadcaster()
    }
  },
  { immediate: true },
)

watch(
  viewers,
  (list) => {
    if (list.length === 0) return
    const exists = list.some((v) => v.user_id === form.user_id)
    if (!exists) {
      form.user_id = resolveDefaultViewer()
    }
  },
  { immediate: true },
)

function handleClose() {
  if (typeof closeMockDrawer === 'function') {
    closeMockDrawer()
  } else {
    state.mockDrawerOpen = false
  }
}

function handleKeydown(event) {
  if (event.key === 'Escape' && state.mockDrawerOpen) {
    handleClose()
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
})

function formatBroadcasterName(broadcasterId) {
  const match = broadcasters.value.find((b) => b.user_id === broadcasterId)
  return match?.user_name || match?.user_login || broadcasterId
}

function formatTime(date) {
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
}

function buildPayload() {
  const payload = {
    broadcaster_id: form.broadcaster_id,
    subscription_type: form.subscription_type,
  }

  switch (form.subscription_type) {
    case 'channel.chat.message': {
      payload.user_id = form.user_id
      payload.message = form.message.trim() || 'PogChamp! Amazing play!'
      payload.color = /^#[0-9a-fA-F]{6}$/.test(form.color) ? form.color : '#9146FF'
      const replyId = String(form.reply_to_event_id ?? '').trim()
      if (replyId) {
        payload.reply_to_event_id = replyId
      }
      break
    }
    case 'channel.follow': {
      payload.user_id = form.user_id
      break
    }
    case 'channel.subscribe': {
      payload.user_id = form.user_id
      payload.tier = form.tier
      payload.is_gift = Boolean(form.is_gift)
      break
    }
    case 'channel.subscription.end': {
      payload.user_id = form.user_id
      payload.tier = form.tier
      break
    }
    case 'channel.subscription.gift': {
      payload.is_anonymous = Boolean(form.is_anonymous)
      payload.user_id = payload.is_anonymous ? null : form.user_id
      payload.tier = form.tier
      const parsedTotal = Number.parseInt(form.total, 10)
      payload.total = Number.isFinite(parsedTotal) ? Math.min(100, Math.max(1, parsedTotal)) : 1
      break
    }
    case 'channel.cheer': {
      payload.is_anonymous = Boolean(form.is_anonymous)
      payload.user_id = payload.is_anonymous ? null : form.user_id
      const parsedBits = Number.parseInt(form.bits, 10)
      payload.bits = Number.isFinite(parsedBits) ? Math.max(1, parsedBits) : 100
      payload.message = form.message.trim()
      break
    }
    case 'stream.online': {
      payload.title = form.title.trim() || 'Live Mock Stream'
      payload.game_name = form.game_name.trim() || 'Just Chatting'
      break
    }
    case 'stream.offline':
      break
  }

  return payload
}

async function emitEvent() {
  if (emitting.value) return
  if (!form.broadcaster_id) {
    notify(t('mockDrawer.toast.missingBroadcaster'), 'error')
    return
  }

  emitting.value = true
  const payload = buildPayload()
  try {
    const res = await api.emitMockEvent(payload)
    triggerRefresh()

    const typeLabel = t(`mockDrawer.shortTypes.${payload.subscription_type}`)
    const broadcasterName = formatBroadcasterName(payload.broadcaster_id)

    if (res?.duplicate) {
      notify(t('mockDrawer.toast.emitDuplicate', { type: typeLabel }), 'info')
    } else {
      notify(
        t('mockDrawer.toast.emitSuccess', { type: typeLabel, broadcaster: broadcasterName }),
        'success',
      )
    }

    recentLogs.value = [
      {
        id: ++logSeq,
        time: formatTime(new Date()),
        subscription_type: payload.subscription_type,
        broadcasterName,
        event_id: res?.event_id ?? null,
        stream_id: res?.stream_id ?? null,
        duplicate: Boolean(res?.duplicate),
        status: res?.status || 'ok',
      },
      ...recentLogs.value,
    ].slice(0, 10)
  } catch (err) {
    notify(err?.message || t('mockDrawer.toast.emitFailed'), 'error')
  } finally {
    emitting.value = false
  }
}

const presets = [
  {
    id: 'chat',
    labelKey: 'mockDrawer.presets.chat',
    icon: MessageSquare,
    accent: 'hover:border-purple-500/60 hover:bg-purple-500/10 text-purple-200',
    apply: () => {
      form.subscription_type = 'channel.chat.message'
      form.message = 'PogChamp! Amazing play!'
      form.color = '#9146FF'
      form.reply_to_event_id = ''
    },
  },
  {
    id: 'follow',
    labelKey: 'mockDrawer.presets.follow',
    icon: UserPlus,
    accent: 'hover:border-emerald-500/60 hover:bg-emerald-500/10 text-emerald-200',
    apply: () => {
      form.subscription_type = 'channel.follow'
    },
  },
  {
    id: 'subTier1',
    labelKey: 'mockDrawer.presets.subTier1',
    icon: Star,
    accent: 'hover:border-indigo-500/60 hover:bg-indigo-500/10 text-indigo-200',
    apply: () => {
      form.subscription_type = 'channel.subscribe'
      form.tier = '1000'
      form.is_gift = false
    },
  },
  {
    id: 'gift5',
    labelKey: 'mockDrawer.presets.gift5',
    icon: Gift,
    accent: 'hover:border-pink-500/60 hover:bg-pink-500/10 text-pink-200',
    apply: () => {
      form.subscription_type = 'channel.subscription.gift'
      form.tier = '1000'
      form.total = 5
      form.is_anonymous = false
    },
  },
  {
    id: 'cheer500',
    labelKey: 'mockDrawer.presets.cheer500',
    icon: Sparkles,
    accent: 'hover:border-amber-500/60 hover:bg-amber-500/10 text-amber-200',
    apply: () => {
      form.subscription_type = 'channel.cheer'
      form.bits = 500
      form.message = 'Cheer500 PogChamp!'
      form.is_anonymous = false
    },
  },
  {
    id: 'goLive',
    labelKey: 'mockDrawer.presets.goLive',
    icon: Radio,
    accent: 'hover:border-rose-500/60 hover:bg-rose-500/10 text-rose-200',
    apply: () => {
      form.subscription_type = 'stream.online'
      form.title = 'Live Mock Stream'
      form.game_name = 'VALORANT'
    },
  },
]

async function handlePresetClick(preset) {
  if (emitting.value) return
  preset.apply()
  await emitEvent()
}

function badgeClassForType(type) {
  switch (type) {
    case 'channel.chat.message':
      return 'bg-purple-500/15 text-purple-300 border-purple-500/30'
    case 'channel.follow':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
    case 'channel.subscribe':
      return 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30'
    case 'channel.subscription.end':
      return 'bg-zinc-700/40 text-zinc-300 border-zinc-600/40'
    case 'channel.subscription.gift':
      return 'bg-pink-500/15 text-pink-300 border-pink-500/30'
    case 'channel.cheer':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30'
    case 'stream.online':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/30'
    case 'stream.offline':
      return 'bg-zinc-800 text-zinc-400 border-zinc-700'
    default:
      return 'bg-zinc-800 text-zinc-300 border-zinc-700'
  }
}
</script>

<template>
  <div
    v-if="state.mockDrawerOpen"
    class="fixed inset-0 z-50 bg-black/60 backdrop-blur-[1px]"
    @click.self="handleClose"
  >
    <aside
      role="dialog"
      aria-modal="true"
      :aria-label="t('mockDrawer.title')"
      class="fixed inset-y-0 right-0 z-50 w-full max-w-md bg-[#13131A] border-l border-zinc-800 shadow-2xl flex flex-col"
    >
      <!-- Header -->
      <div class="px-5 py-4 border-b border-zinc-800 flex items-start justify-between gap-3 shrink-0">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <div class="w-7 h-7 rounded-lg bg-amber-500/15 border border-amber-500/30 flex items-center justify-center shrink-0">
              <Zap class="w-4 h-4 text-amber-400" />
            </div>
            <h2 class="text-base font-bold text-white truncate">{{ t('mockDrawer.title') }}</h2>
            <span class="px-2 py-0.5 rounded-full text-[10px] font-bold tracking-wider uppercase bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
              {{ t('mockDrawer.badge') }}
            </span>
          </div>
          <p class="mt-1.5 text-xs text-zinc-400 leading-relaxed">
            {{ t('mockDrawer.subtitle') }}
          </p>
        </div>
        <button
          type="button"
          :aria-label="t('common.close')"
          class="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 transition cursor-pointer shrink-0"
          @click="handleClose"
        >
          <X class="w-4 h-4" />
        </button>
      </div>

      <!-- Scrollable Body -->
      <div class="flex-1 overflow-y-auto p-5 space-y-5">
        <!-- Quick Presets -->
        <section class="space-y-2.5">
          <div class="text-[11px] uppercase tracking-wider font-semibold text-zinc-400">
            {{ t('mockDrawer.quickPresetsTitle') }}
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              v-for="preset in presets"
              :key="preset.id"
              type="button"
              :disabled="emitting"
              class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#1B1B24] border border-zinc-800 text-xs font-medium transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              :class="preset.accent"
              @click="handlePresetClick(preset)"
            >
              <component :is="preset.icon" class="w-3.5 h-3.5 shrink-0" />
              <span>{{ t(preset.labelKey) }}</span>
            </button>
          </div>
        </section>

        <!-- Custom Event Form -->
        <form class="p-4 rounded-xl bg-[#1B1B24] border border-zinc-800/90 space-y-3.5" @submit.prevent="emitEvent">
          <div class="text-[11px] uppercase tracking-wider font-semibold text-zinc-400">
            {{ t('mockDrawer.customFormTitle') }}
          </div>

          <!-- Broadcaster -->
          <div class="space-y-1">
            <label for="mock-broadcaster" class="block text-xs font-medium text-zinc-300">
              {{ t('mockDrawer.broadcasterLabel') }}
            </label>
            <select
              id="mock-broadcaster"
              v-model="form.broadcaster_id"
              class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            >
              <option v-for="b in broadcasterOptions" :key="b.user_id" :value="b.user_id">
                {{ b.user_name || b.user_login }} (@{{ b.user_login || b.user_id }})
              </option>
            </select>
          </div>

          <!-- Event Type -->
          <div class="space-y-1">
            <label for="mock-event-type" class="block text-xs font-medium text-zinc-300">
              {{ t('mockDrawer.eventTypeLabel') }}
            </label>
            <select
              id="mock-event-type"
              v-model="form.subscription_type"
              class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            >
              <option v-for="type in EVENT_TYPES" :key="type" :value="type">
                {{ t(`mockDrawer.eventTypes.${type}`) }}
              </option>
            </select>
          </div>

          <!-- Anonymous Checkbox (Gift / Cheer) -->
          <div v-if="supportsAnonymous" class="space-y-1">
            <label class="inline-flex items-center gap-2 text-xs text-zinc-200 cursor-pointer select-none">
              <input
                v-model="form.is_anonymous"
                type="checkbox"
                class="w-3.5 h-3.5 rounded border-zinc-600 bg-[#111116] accent-[#9146FF] cursor-pointer"
              />
              <span>{{ t('mockDrawer.anonymousLabel') }}</span>
            </label>
            <p v-if="form.is_anonymous" class="text-[11px] text-zinc-500">
              {{ t('mockDrawer.anonymousHint') }}
            </p>
          </div>

          <!-- Actor / Viewer -->
          <div v-if="isInteractiveEvent && !actorDisabled" class="space-y-1">
            <label for="mock-actor" class="block text-xs font-medium text-zinc-300">
              {{ t('mockDrawer.actorLabel') }}
            </label>
            <select
              id="mock-actor"
              v-model="form.user_id"
              class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            >
              <option v-for="u in viewerOptions" :key="u.user_id" :value="u.user_id">
                {{ u.user_name || u.user_login }} (@{{ u.user_login || u.user_id }})
              </option>
            </select>
          </div>

          <!-- Chat Message Fields -->
          <template v-if="form.subscription_type === 'channel.chat.message'">
            <div class="space-y-1">
              <label for="mock-chat-msg" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.messageLabel') }}
              </label>
              <input
                id="mock-chat-msg"
                v-model="form.message"
                type="text"
                :placeholder="t('mockDrawer.messagePlaceholder')"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
              />
            </div>

            <div class="grid grid-cols-2 gap-3">
              <div class="space-y-1">
                <label for="mock-chat-color" class="block text-xs font-medium text-zinc-300">
                  {{ t('mockDrawer.colorLabel') }}
                </label>
                <div class="flex items-center gap-2">
                  <input
                    id="mock-chat-color"
                    v-model="form.color"
                    type="color"
                    class="w-9 h-9 rounded-lg bg-[#111116] border border-zinc-700/80 p-0.5 cursor-pointer shrink-0"
                  />
                  <input
                    v-model="form.color"
                    type="text"
                    maxlength="7"
                    class="w-full px-2.5 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-xs font-mono text-zinc-200 focus:outline-none focus:border-[#9146FF]"
                  />
                </div>
              </div>

              <div class="space-y-1">
                <label for="mock-reply-id" class="block text-xs font-medium text-zinc-300">
                  {{ t('mockDrawer.replyToLabel') }}
                </label>
                <input
                  id="mock-reply-id"
                  v-model="form.reply_to_event_id"
                  type="text"
                  :placeholder="t('mockDrawer.replyToPlaceholder')"
                  class="w-full px-2.5 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
                />
              </div>
            </div>
          </template>

          <!-- Subscribe / Sub End / Gift Tier -->
          <template
            v-if="
              form.subscription_type === 'channel.subscribe' ||
              form.subscription_type === 'channel.subscription.end' ||
              form.subscription_type === 'channel.subscription.gift'
            "
          >
            <div class="space-y-1">
              <label for="mock-tier" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.tierLabel') }}
              </label>
              <select
                id="mock-tier"
                v-model="form.tier"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
              >
                <option v-for="opt in TIER_OPTIONS" :key="opt.value" :value="opt.value">
                  {{ t(opt.labelKey) }}
                </option>
              </select>
            </div>
          </template>

          <!-- Subscribe is_gift -->
          <div v-if="form.subscription_type === 'channel.subscribe'">
            <label class="inline-flex items-center gap-2 text-xs text-zinc-200 cursor-pointer select-none">
              <input
                v-model="form.is_gift"
                type="checkbox"
                class="w-3.5 h-3.5 rounded border-zinc-600 bg-[#111116] accent-[#9146FF] cursor-pointer"
              />
              <span>{{ t('mockDrawer.isGiftLabel') }}</span>
            </label>
          </div>

          <!-- Gift Total -->
          <div v-if="form.subscription_type === 'channel.subscription.gift'" class="space-y-1">
            <label for="mock-gift-total" class="block text-xs font-medium text-zinc-300">
              {{ t('mockDrawer.giftTotalLabel') }}
            </label>
            <input
              id="mock-gift-total"
              v-model.number="form.total"
              type="number"
              min="1"
              max="100"
              class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
            />
          </div>

          <!-- Cheer Fields -->
          <template v-if="form.subscription_type === 'channel.cheer'">
            <div class="space-y-1">
              <label for="mock-bits" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.bitsLabel') }}
              </label>
              <input
                id="mock-bits"
                v-model.number="form.bits"
                type="number"
                min="1"
                step="1"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white focus:outline-none focus:border-[#9146FF]"
              />
            </div>

            <div class="space-y-1">
              <label for="mock-cheer-msg" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.messageLabel') }}
              </label>
              <input
                id="mock-cheer-msg"
                v-model="form.message"
                type="text"
                :placeholder="t('mockDrawer.cheerMessagePlaceholder')"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
              />
            </div>
          </template>

          <!-- Stream Online Fields -->
          <template v-if="form.subscription_type === 'stream.online'">
            <div class="space-y-1">
              <label for="mock-stream-title" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.streamTitleLabel') }}
              </label>
              <input
                id="mock-stream-title"
                v-model="form.title"
                type="text"
                :placeholder="t('mockDrawer.streamTitlePlaceholder')"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
              />
            </div>

            <div class="space-y-1">
              <label for="mock-game-name" class="block text-xs font-medium text-zinc-300">
                {{ t('mockDrawer.gameNameLabel') }}
              </label>
              <input
                id="mock-game-name"
                v-model="form.game_name"
                type="text"
                :placeholder="t('mockDrawer.gameNamePlaceholder')"
                class="w-full px-3 py-2 rounded-lg bg-[#111116] border border-zinc-700/80 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-[#9146FF]"
              />
            </div>
          </template>

          <!-- Stream Offline Hint -->
          <p
            v-if="form.subscription_type === 'stream.offline'"
            class="text-xs text-zinc-400 bg-[#111116] border border-zinc-800 rounded-lg px-3 py-2"
          >
            {{ t('mockDrawer.offlineHint') }}
          </p>

          <!-- Submit -->
          <button
            type="submit"
            :disabled="emitting"
            class="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-[#9146FF] hover:bg-[#772CE8] disabled:opacity-60 text-white text-sm font-semibold shadow-lg shadow-purple-600/20 transition cursor-pointer"
          >
            <Loader2 v-if="emitting" class="w-4 h-4 animate-spin" />
            <Send v-else class="w-4 h-4" />
            <span>{{ emitting ? t('mockDrawer.emittingBtn') : t('mockDrawer.emitBtn') }}</span>
          </button>
        </form>

        <!-- Recent Emitted Log -->
        <section class="space-y-2.5">
          <div class="flex items-center justify-between">
            <div class="flex items-center gap-2">
              <span class="text-[11px] uppercase tracking-wider font-semibold text-zinc-400">
                {{ t('mockDrawer.recentLogTitle') }}
              </span>
              <span class="text-[11px] text-zinc-500">
                {{ t('mockDrawer.recentLogCount', { count: recentLogs.length }) }}
              </span>
            </div>
            <button
              v-if="recentLogs.length > 0"
              type="button"
              class="inline-flex items-center gap-1 text-[11px] text-zinc-400 hover:text-zinc-200 transition cursor-pointer"
              @click="recentLogs = []"
            >
              <Trash2 class="w-3 h-3" />
              <span>{{ t('mockDrawer.clearLog') }}</span>
            </button>
          </div>

          <div
            v-if="recentLogs.length === 0"
            class="p-4 rounded-xl bg-[#1B1B24]/60 border border-dashed border-zinc-800 text-xs text-zinc-500 text-center"
          >
            {{ t('mockDrawer.recentLogEmpty') }}
          </div>

          <div v-else class="space-y-2">
            <div
              v-for="entry in recentLogs"
              :key="entry.id"
              class="p-2.5 rounded-lg bg-[#1B1B24] border border-zinc-800/80 flex items-center justify-between gap-2 text-xs"
            >
              <div class="min-w-0 space-y-1">
                <div class="flex items-center gap-1.5 flex-wrap">
                  <span
                    class="px-2 py-0.5 rounded-full text-[10px] font-semibold border"
                    :class="badgeClassForType(entry.subscription_type)"
                  >
                    {{ t(`mockDrawer.shortTypes.${entry.subscription_type}`) }}
                  </span>
                  <span class="text-zinc-200 font-medium truncate">{{ entry.broadcasterName }}</span>
                  <span
                    v-if="entry.duplicate"
                    class="px-1.5 py-0.5 rounded text-[10px] bg-amber-500/15 text-amber-300 border border-amber-500/30"
                  >
                    {{ t('mockDrawer.duplicateBadge') }}
                  </span>
                </div>
                <div class="flex items-center gap-2 text-[11px] text-zinc-500 font-mono">
                  <span v-if="entry.event_id">event#{{ entry.event_id }}</span>
                  <span v-if="entry.stream_id">stream#{{ entry.stream_id }}</span>
                </div>
              </div>
              <div class="flex items-center gap-1 text-[11px] text-zinc-500 font-mono shrink-0">
                <Clock class="w-3 h-3" />
                <span>{{ entry.time }}</span>
              </div>
            </div>
          </div>
        </section>
      </div>
    </aside>
  </div>
</template>
