<script setup>
import { X, UserPlus, UserMinus } from 'lucide-vue-next'
import { useI18n } from '../composables/useI18n'

const { t } = useI18n()

defineProps({
  open: { type: Boolean, default: false },
  changes: {
    type: Object,
    default: () => ({
      new_count: 0,
      lost_count: 0,
      net_change: 0,
      new_followers: [],
      lost_followers: [],
    }),
  },
})

const emit = defineEmits(['close'])
</script>

<template>
  <div v-if="open" class="fixed inset-0 z-50 bg-black/60 flex justify-end" @click.self="emit('close')">
    <div class="w-full max-w-2xl bg-[#17171F] border-l border-zinc-800 h-full flex flex-col shadow-2xl">
      <div class="px-7 py-5 border-b border-zinc-800 flex items-center justify-between">
        <h3 class="text-xl font-bold text-white">{{ t('components.followerDrawer.title') }}</h3>
        <button
          type="button"
          :aria-label="t('common.close')"
          class="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 transition cursor-pointer"
          @click="emit('close')"
        >
          <X class="w-5 h-5" />
        </button>
      </div>

      <div class="p-7 overflow-y-auto space-y-6 flex-1">
        <!-- Summary Cards (Matches Figma Page 18) -->
        <div class="grid grid-cols-3 gap-4">
          <div class="bg-[#21212B] rounded-xl p-4 border border-zinc-800">
            <div class="text-xs text-zinc-400 mb-1">{{ t('components.followerDrawer.newLabel') }}</div>
            <div class="text-2xl font-bold text-emerald-400">{{ changes.new_count }}</div>
          </div>
          <div class="bg-[#21212B] rounded-xl p-4 border border-zinc-800">
            <div class="text-xs text-zinc-400 mb-1">{{ t('components.followerDrawer.lostLabel') }}</div>
            <div class="text-2xl font-bold text-rose-400">{{ changes.lost_count }}</div>
          </div>
          <div class="bg-[#21212B] rounded-xl p-4 border border-zinc-800">
            <div class="text-xs text-zinc-400 mb-1">{{ t('components.followerDrawer.netLabel') }}</div>
            <div class="text-2xl font-bold" :class="changes.net_change >= 0 ? 'text-emerald-400' : 'text-rose-400'">
              {{ changes.net_change >= 0 ? `+${changes.net_change}` : changes.net_change }}
            </div>
          </div>
        </div>

        <!-- Two-Column Follower Diff Lists -->
        <div class="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2 border-t border-zinc-800">
          <div>
            <div class="flex items-center gap-2 text-white font-semibold mb-3">
              <UserPlus class="w-4 h-4 text-emerald-400" />
              <span>{{ t('components.followerDrawer.newFollowersTitle', { count: changes.new_count }) }}</span>
            </div>
            <div class="bg-[#20202A] rounded-xl p-3 space-y-2 min-h-[260px] border border-zinc-800/80">
              <div
                v-for="u in changes.new_followers"
                :key="u.user_id + u.occurred_at"
                class="flex items-center justify-between px-3 py-2 rounded-lg bg-[#16161D]"
              >
                <span class="text-sm text-zinc-100 font-medium">{{ u.user_name }}</span>
                <span class="px-2 py-0.5 rounded-full text-[11px] bg-emerald-500/15 text-emerald-400 font-semibold">{{ t('components.followerDrawer.badgeNew') }}</span>
              </div>
            </div>
          </div>

          <div>
            <div class="flex items-center gap-2 text-white font-semibold mb-3">
              <UserMinus class="w-4 h-4 text-rose-400" />
              <span>{{ t('components.followerDrawer.lostFollowersTitle', { count: changes.lost_count }) }}</span>
            </div>
            <div class="bg-[#20202A] rounded-xl p-3 space-y-2 min-h-[260px] border border-zinc-800/80">
              <div
                v-for="u in changes.lost_followers"
                :key="u.user_id + u.occurred_at"
                class="flex items-center justify-between px-3 py-2 rounded-lg bg-[#16161D]"
              >
                <span class="text-sm text-zinc-100 font-medium">{{ u.user_name }}</span>
                <span class="px-2 py-0.5 rounded-full text-[11px] bg-rose-500/15 text-rose-400 font-semibold">{{ t('components.followerDrawer.badgeLost') }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
