<script setup>
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

defineProps({
  title: { type: String, required: true },
  value: { type: [Number, String], required: true },
  changePct: { type: Number, default: null },
  subtitle: { type: String, default: '' },
})

function formatVal(val) {
  if (typeof val === 'number') return val.toLocaleString()
  return val
}
</script>

<template>
  <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-xl p-5 flex flex-col justify-between min-h-[126px]">
    <div class="text-sm text-zinc-400 font-medium">{{ title }}</div>
    <div class="text-3xl font-bold tracking-tight text-white my-2">
      {{ formatVal(value) }}
    </div>
    <div v-if="changePct !== null && changePct !== undefined" class="text-xs font-medium" :class="changePct >= 0 ? 'text-emerald-400' : 'text-rose-400'">
      {{ changePct >= 0 ? `+${changePct.toFixed(1)}%` : `${changePct.toFixed(1)}%` }} {{ t('components.statCard.vsPreviousPeriod') }}
    </div>
    <div v-else-if="subtitle" class="text-xs text-zinc-500">
      {{ subtitle }}
    </div>
  </div>
</template>
