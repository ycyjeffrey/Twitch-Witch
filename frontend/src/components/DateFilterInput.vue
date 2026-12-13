<script setup>
import { ref } from 'vue'
import { Calendar } from 'lucide-vue-next'
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

defineProps({
  id: {
    type: String,
    required: true,
  },
  label: {
    type: String,
    required: true,
  },
})

const model = defineModel({ type: String, default: '' })
const inputRef = ref(null)

function openPicker() {
  const el = inputRef.value
  if (!el) return
  el.focus()
  try {
    el.showPicker?.()
  } catch {
    // Fallback to focused native segment editing when showPicker() is unavailable
  }
}

function clearDate() {
  model.value = ''
}
</script>

<template>
  <div class="min-w-0">
    <div class="flex items-center justify-between gap-2 mb-1.5">
      <label :for="id" class="block text-xs text-zinc-400 cursor-pointer">{{ label }}</label>
      <div class="flex items-center gap-2">
        <button
          v-if="model"
          type="button"
          class="text-[11px] text-zinc-400 hover:text-white transition cursor-pointer"
          @click="clearDate"
        >
          {{ t('common.clear') }}
        </button>
        <button
          type="button"
          class="text-zinc-400 hover:text-[#A970FF] transition cursor-pointer"
          :title="t('components.dateFilter.pickTitle', { label: label.toLowerCase() })"
          :aria-label="t('components.dateFilter.openCalendarAria', { label: label.toLowerCase() })"
          @click="openPicker"
        >
          <Calendar class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
    <input
      :id="id"
      ref="inputRef"
      v-model="model"
      type="date"
      class="date-filter-input w-full min-w-[9.5rem] bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-2.5 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
    />
  </div>
</template>
