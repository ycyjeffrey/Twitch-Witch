<script setup>
import { computed } from 'vue'
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

const props = defineProps({
  total: { type: Number, required: true },
  count: { type: Number, required: true },
  page: { type: Number, required: true },
  pageSize: { type: Number, required: true },
  loading: Boolean,
  error: { type: String, default: '' },
  position: {
    type: String,
    default: 'top',
    validator: (v) => ['top', 'bottom'].includes(v),
  },
})
defineEmits(['change-page', 'retry'])

const pageCount = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
const rangeStart = computed(() => props.count ? (props.page - 1) * props.pageSize + 1 : 0)
const rangeEnd = computed(() => props.count ? Math.min(props.total, rangeStart.value + props.count - 1) : 0)
</script>

<template>
  <template v-if="position === 'bottom'">
    <nav
      v-if="!loading && !error && count > 0"
      :aria-label="t('components.pagination.ariaBottom')"
      class="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-zinc-800/80 text-sm text-zinc-400"
    >
      <span>
        {{ t('components.pagination.summary', { from: rangeStart, to: rangeEnd, total, page, pageCount }) }}<template v-if="page > pageCount">{{ t('components.pagination.outOfRange') }}</template>
      </span>
      <div class="flex gap-2">
        <button
          type="button"
          :disabled="page <= 1"
          class="px-3 py-2 rounded-lg border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
          @click="$emit('change-page', Math.min(page - 1, pageCount))"
        >{{ t('components.pagination.previous') }}</button>
        <button
          type="button"
          :disabled="page >= pageCount || count === 0"
          class="px-3 py-2 rounded-lg border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
          @click="$emit('change-page', page + 1)"
        >{{ t('components.pagination.next') }}</button>
      </div>
    </nav>
  </template>
  <template v-else>
    <div v-if="loading" role="status" class="text-sm text-zinc-400 py-4">{{ t('components.pagination.searching') }}</div>
    <div v-else-if="error" role="alert" class="text-sm text-red-400 py-4">
      {{ error }}
      <button type="button" class="ml-2 underline cursor-pointer" @click="$emit('retry')">{{ t('common.retry') }}</button>
    </div>
    <div v-else class="space-y-3">
      <p v-if="count === 0" role="status" class="text-sm text-zinc-400 py-4 text-center">
        {{ total === 0 && page === 1 ? t('components.pagination.emptyNoMatches') : t('components.pagination.emptyPage') }}
      </p>
      <nav :aria-label="t('components.pagination.ariaTop')" class="flex flex-wrap items-center justify-between gap-3 text-sm text-zinc-400">
        <span>
          {{ t('components.pagination.summary', { from: rangeStart, to: rangeEnd, total, page, pageCount }) }}<template v-if="page > pageCount">{{ t('components.pagination.outOfRange') }}</template>
        </span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1"
            class="px-3 py-2 rounded-lg border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
            @click="$emit('change-page', Math.min(page - 1, pageCount))"
          >{{ t('components.pagination.previous') }}</button>
          <button
            type="button"
            :disabled="page >= pageCount || count === 0"
            class="px-3 py-2 rounded-lg border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
            @click="$emit('change-page', page + 1)"
          >{{ t('components.pagination.next') }}</button>
        </div>
      </nav>
    </div>
  </template>
</template>
