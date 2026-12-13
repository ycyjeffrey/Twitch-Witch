<script setup>
import { ref, watch, computed, onMounted, onBeforeUnmount } from 'vue'
import { X, Loader2 } from 'lucide-vue-next'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

const props = defineProps({
  id: { type: String, default: '' },
  label: { type: String, default: '' },
  modelValue: { type: String, default: '' },
  selectedUser: { type: Object, default: null },
  scope: {
    type: String,
    default: 'broadcaster',
    validator: (v) => ['broadcaster', 'chatter', 'initiator'].includes(v),
  },
  broadcasterId: { type: String, default: '' },
  placeholder: { type: String, default: '' },
})

const effectivePlaceholder = computed(() => props.placeholder || t('components.userLookup.defaultPlaceholder'))

const emit = defineEmits(['update:modelValue', 'update:selectedUser'])

const rootEl = ref(null)
const queryText = ref('')
const suggestions = ref([])
const open = ref(false)
const loading = ref(false)
const activeIndex = ref(-1)
const hasSearched = ref(false)

let debounceTimer = null
let requestSeq = 0

const CJK_RE = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]/

function formatUserLabel(user) {
  if (!user) return ''
  return user.user_login && user.user_login.toLowerCase() !== (user.user_name || '').toLowerCase()
    ? `${user.user_name} (@${user.user_login})`
    : (user.user_name || user.user_login || '')
}

function userInitial(user) {
  const name = user?.user_name || user?.user_login || '?'
  return name.slice(0, 1).toUpperCase()
}

function meetsMinLength(text) {
  const trimmed = text.trim()
  if (!trimmed) return false
  return CJK_RE.test(trimmed) ? trimmed.length >= 1 : trimmed.length >= 2
}

const isSelected = computed(() => Boolean(props.modelValue))

watch(
  () => [props.modelValue, props.selectedUser],
  ([id, user]) => {
    if (!id) {
      if (props.selectedUser) {
        emit('update:selectedUser', null)
      }
      return
    }
    if (user && user.user_id === id) {
      queryText.value = formatUserLabel(user)
    }
  },
  { immediate: true },
)

watch(
  () => [props.scope, props.broadcasterId],
  () => {
    suggestions.value = []
    open.value = false
    hasSearched.value = false
    activeIndex.value = -1
  },
)

async function fetchSuggestions(text) {
  const trimmed = text.trim()
  const seq = ++requestSeq
  if (!meetsMinLength(trimmed)) {
    suggestions.value = []
    loading.value = false
    hasSearched.value = false
    open.value = false
    activeIndex.value = -1
    return
  }

  loading.value = true
  try {
    const res = await api.searchUsers({
      q: trimmed,
      scope: props.scope,
      broadcaster_id: props.broadcasterId || undefined,
      limit: 8,
    })
    if (seq !== requestSeq) return
    suggestions.value = res.users || []
    hasSearched.value = true
    open.value = true
    activeIndex.value = suggestions.value.length > 0 ? 0 : -1
  } catch {
    if (seq !== requestSeq) return
    suggestions.value = []
    hasSearched.value = true
    open.value = false
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function onInput(event) {
  const next = event.target.value
  queryText.value = next

  if (props.modelValue) {
    emit('update:modelValue', '')
    emit('update:selectedUser', null)
  }

  clearTimeout(debounceTimer)
  if (!meetsMinLength(next)) {
    requestSeq++
    suggestions.value = []
    open.value = false
    loading.value = false
    hasSearched.value = false
    activeIndex.value = -1
    return
  }

  debounceTimer = setTimeout(() => {
    fetchSuggestions(next)
  }, 250)
}

function selectUser(user) {
  clearTimeout(debounceTimer)
  requestSeq++
  queryText.value = formatUserLabel(user)
  suggestions.value = []
  open.value = false
  loading.value = false
  hasSearched.value = false
  activeIndex.value = -1
  emit('update:modelValue', user.user_id)
  emit('update:selectedUser', user)
}

function clearSelection() {
  clearTimeout(debounceTimer)
  requestSeq++
  queryText.value = ''
  suggestions.value = []
  open.value = false
  loading.value = false
  hasSearched.value = false
  activeIndex.value = -1
  emit('update:modelValue', '')
  emit('update:selectedUser', null)
}

function onFocus() {
  if (!props.modelValue && suggestions.value.length > 0) {
    open.value = true
  }
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    open.value = false
    return
  }
  if (!open.value || suggestions.value.length === 0) {
    return
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value + 1) % suggestions.value.length
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value - 1 + suggestions.value.length) % suggestions.value.length
  } else if (event.key === 'Enter') {
    if (activeIndex.value >= 0 && activeIndex.value < suggestions.value.length) {
      event.preventDefault()
      selectUser(suggestions.value[activeIndex.value])
    } else {
      const lowered = queryText.value.trim().toLowerCase()
      const exact = suggestions.value.find(
        (u) => u.user_login?.toLowerCase() === lowered || u.user_name?.toLowerCase() === lowered,
      )
      if (exact) {
        event.preventDefault()
        selectUser(exact)
      }
    }
  }
}

function handleClickOutside(event) {
  if (rootEl.value && !rootEl.value.contains(event.target)) {
    open.value = false
  }
}

onMounted(() => document.addEventListener('mousedown', handleClickOutside))
onBeforeUnmount(() => {
  clearTimeout(debounceTimer)
  document.removeEventListener('mousedown', handleClickOutside)
})
</script>

<template>
  <div ref="rootEl" class="relative">
    <label v-if="label" :for="id || undefined" class="block text-xs text-zinc-400 mb-1.5">{{ label }}</label>
    <div class="relative flex items-center">
      <div
        v-if="isSelected && selectedUser"
        class="absolute left-2.5 flex items-center pointer-events-none"
      >
        <img
          v-if="selectedUser.profile_image_url"
          :src="selectedUser.profile_image_url"
          :alt="selectedUser.user_name"
          class="w-5 h-5 rounded-full object-cover ring-1 ring-purple-500/40"
        />
        <span
          v-else
          class="w-5 h-5 rounded-full bg-[#9146FF]/30 text-purple-200 text-[10px] font-bold flex items-center justify-center ring-1 ring-purple-500/40"
        >
          {{ userInitial(selectedUser) }}
        </span>
      </div>

      <input
        :id="id || undefined"
        :value="queryText"
        type="text"
        autocomplete="off"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="open"
        :placeholder="effectivePlaceholder"
        class="w-full bg-[#13131A] border rounded-xl py-2.5 pr-9 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-[#9146FF] transition"
        :class="[
          isSelected && selectedUser ? 'pl-9 border-[#9146FF]/60' : 'pl-3 border-zinc-700/80',
        ]"
        @input="onInput"
        @focus="onFocus"
        @keydown="onKeydown"
      />

      <Loader2
        v-if="loading"
        class="w-4 h-4 text-zinc-400 animate-spin absolute right-3 pointer-events-none"
      />
      <button
        v-else-if="queryText || isSelected"
        type="button"
        :aria-label="t('components.userLookup.clearSelectionAria')"
        :title="t('components.userLookup.clearTitle')"
        class="absolute right-2 p-1 rounded-md text-zinc-400 hover:text-white hover:bg-zinc-800 transition cursor-pointer"
        @click="clearSelection"
      >
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <div
      v-if="open && (suggestions.length > 0 || hasSearched)"
      role="listbox"
      class="absolute z-40 mt-1.5 w-full rounded-xl bg-[#181822] border border-zinc-700/90 shadow-2xl overflow-hidden"
    >
      <ul v-if="suggestions.length > 0" class="max-h-64 overflow-y-auto py-1">
        <li
          v-for="(user, idx) in suggestions"
          :key="user.user_id"
          role="option"
          :aria-selected="idx === activeIndex"
          class="flex items-center gap-2.5 px-3 py-2 cursor-pointer transition text-sm"
          :class="idx === activeIndex ? 'bg-[#9146FF]/25 text-white' : 'text-zinc-200 hover:bg-zinc-800/80'"
          @mousedown.prevent="selectUser(user)"
          @mouseenter="activeIndex = idx"
        >
          <img
            v-if="user.profile_image_url"
            :src="user.profile_image_url"
            :alt="user.user_name"
            class="w-7 h-7 rounded-full object-cover shrink-0 ring-1 ring-zinc-700"
          />
          <span
            v-else
            class="w-7 h-7 rounded-full bg-[#9146FF]/25 text-purple-200 text-xs font-bold flex items-center justify-center shrink-0 ring-1 ring-purple-500/30"
          >
            {{ userInitial(user) }}
          </span>
          <div class="min-w-0 flex-1">
            <div class="font-medium truncate">{{ user.user_name }}</div>
            <div class="text-xs text-zinc-400 truncate">@{{ user.user_login }}</div>
          </div>
        </li>
      </ul>
      <div v-else class="px-3 py-2.5 text-xs text-zinc-400">
        {{ t('components.userLookup.noMatches') }}
      </div>
    </div>
  </div>
</template>
