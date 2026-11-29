<script setup>
import { X, Bookmark } from 'lucide-vue-next'
import EventBadge from './EventBadge.vue'

defineProps({
  open: { type: Boolean, default: false },
  thread: { type: Object, default: () => ({ nodes: [] }) },
  showBookmark: { type: Boolean, default: true },
})

const emit = defineEmits(['close', 'toggle-collect'])

function formatTime(iso) {
  if (!iso) return ''
  return iso.replace('T', ' ').slice(0, 16)
}
</script>

<template>
  <div
    v-if="open"
    class="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4"
    @click.self="emit('close')"
  >
    <div class="w-full max-w-xl bg-[#1C1C24] border border-zinc-700/80 rounded-2xl shadow-2xl overflow-hidden">
      <div class="px-6 py-4 border-b border-zinc-800 flex items-center justify-between">
        <div>
          <h3 class="text-lg font-bold text-white">Message Thread</h3>
          <p class="text-xs text-zinc-400">Recursive conversation context (WITH RECURSIVE)</p>
        </div>
        <button
          type="button"
          class="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 transition"
          @click="emit('close')"
        >
          <X class="w-5 h-5" />
        </button>
      </div>

      <div class="p-6 max-h-[70vh] overflow-y-auto space-y-3">
        <div v-if="!thread.nodes || thread.nodes.length === 0" class="text-sm text-zinc-400 text-center py-6">
          No thread messages found.
        </div>

        <div
          v-for="node in thread.nodes"
          :key="node.event_id"
          class="rounded-xl p-4 border transition"
          :class="
            node.event_id === thread.focal_event_id
              ? 'bg-[#282238] border-[#9146FF]/60'
              : 'bg-[#252530] border-zinc-800'
          "
          :style="{ marginLeft: `${Math.min(node.depth || 0, 5) * 24}px` }"
        >
          <div class="flex items-center justify-between gap-2 mb-1.5">
            <div class="flex items-center gap-2">
              <span class="font-semibold text-sm text-[#A970FF]">{{ node.user_name }}</span>
              <EventBadge type="message" :sub-badge="node.depth === 0 ? 'Original Message' : 'Reply'" />
            </div>
            <div class="flex items-center gap-2 text-xs text-zinc-400">
              <span>{{ formatTime(node.occurred_at) }}</span>
              <button
                v-if="showBookmark"
                type="button"
                class="p-1 rounded hover:bg-zinc-700/60 transition"
                :class="node.is_collected ? 'text-[#A970FF]' : 'text-zinc-400'"
                title="Toggle bookmark"
                @click="emit('toggle-collect', node)"
              >
                <Bookmark class="w-4 h-4" :fill="node.is_collected ? 'currentColor' : 'none'" />
              </button>
            </div>
          </div>
          <p class="text-sm text-zinc-100 leading-relaxed">{{ node.message }}</p>
          <div class="mt-2 text-xs text-zinc-500">Channel: {{ node.broadcaster_name }}</div>
        </div>
      </div>
    </div>
  </div>
</template>
