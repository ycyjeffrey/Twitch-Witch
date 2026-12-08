<script setup>
import { computed } from 'vue'
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

const props = defineProps({
  type: { type: String, required: true },
  subBadge: { type: String, default: null },
})

const meta = computed(() => {
  if (props.subBadge === 'Original Message') {
    return { label: t('components.eventBadge.originalMessage'), cls: 'bg-sky-500/15 text-sky-400 border-sky-500/30' }
  }
  if (props.subBadge === 'Reply') {
    return { label: t('components.eventBadge.reply'), cls: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30' }
  }
  switch (props.type) {
    case 'follow':
      return { label: t('components.eventBadge.follow'), cls: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30' }
    case 'unfollow':
      return { label: t('components.eventBadge.unfollow'), cls: 'bg-rose-500/15 text-rose-400 border-rose-500/30' }
    case 'sub':
      return { label: t('components.eventBadge.sub'), cls: 'bg-purple-500/15 text-purple-300 border-purple-500/30' }
    case 'sub_end':
      return { label: t('components.eventBadge.subEnd'), cls: 'bg-zinc-600/20 text-zinc-300 border-zinc-500/30' }
    case 'cheer':
      return { label: t('components.eventBadge.cheer'), cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' }
    case 'gifting_sub':
      return { label: t('components.eventBadge.giftingSub'), cls: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/30' }
    case 'message':
      return { label: t('components.eventBadge.message'), cls: 'bg-sky-500/15 text-sky-300 border-sky-500/30' }
    default:
      return { label: props.type, cls: 'bg-zinc-700/40 text-zinc-300 border-zinc-600' }
  }
})
</script>

<template>
  <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold border" :class="meta.cls">
    {{ meta.label }}
  </span>
</template>
