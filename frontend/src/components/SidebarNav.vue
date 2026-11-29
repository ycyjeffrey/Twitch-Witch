<script setup>
import { computed } from 'vue'
import { useSession } from '../composables/useSession'
import { api } from '../api'
import {
  LayoutDashboard,
  MessageSquare,
  Sparkles,
  Bookmark,
  Hash,
  BarChart3,
  Radio,
  Zap,
  RefreshCw,
} from 'lucide-vue-next'

const {
  state,
  broadcasters,
  viewers,
  isPageAllowed,
  setRole,
  navigate,
  notify,
  triggerRefresh,
} = useSession()

const navItems = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'messages', label: 'Message Search', icon: MessageSquare },
  { id: 'events', label: 'Event Search', icon: Sparkles },
  { id: 'collections', label: 'Collections', icon: Bookmark },
  { id: 'keywords', label: 'Keyword Tracking', icon: Hash },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'streams', label: 'Stream Management', icon: Radio },
]

const visibleNavItems = computed(() =>
  navItems.filter((item) => isPageAllowed(state.role, item.id)),
)

async function handleSimulate(eventType) {
  if (state.role !== 'broadcaster') return
  try {
    await api.simulateEvent({
      broadcaster_id: state.broadcasterId,
      event_type: eventType,
    })
    triggerRefresh()
    notify(`Simulated live ${eventType} event in ${state.broadcasterId.replace('u_', '')}!`, 'success')
  } catch (err) {
    notify(err.message || 'Simulation failed', 'error')
  }
}
</script>

<template>
  <aside class="w-64 shrink-0 bg-[#13131A] border-r border-zinc-800/80 flex flex-col justify-between min-h-screen select-none">
    <div>
      <!-- Brand Header -->
      <div class="px-6 pt-7 pb-5 flex items-center justify-between">
        <div class="flex items-center gap-2.5">
          <div class="w-8 h-8 rounded-lg bg-[#9146FF] flex items-center justify-center font-black text-white shadow-lg shadow-purple-600/25">
            W
          </div>
          <span class="text-xl font-bold tracking-tight text-white">Twitch Witch</span>
        </div>
      </div>

      <!-- Role & Active Identity Switcher -->
      <div class="mx-4 mb-5 p-3 rounded-xl bg-[#1B1B24] border border-zinc-800/80 space-y-2.5">
        <div class="flex rounded-lg bg-[#111116] p-1 text-xs font-medium">
          <button
            type="button"
            class="flex-1 py-1.5 rounded-md transition"
            :class="state.role === 'broadcaster' ? 'bg-[#9146FF] text-white shadow' : 'text-zinc-400 hover:text-zinc-200'"
            @click="setRole('broadcaster')"
          >
            Broadcaster
          </button>
          <button
            type="button"
            class="flex-1 py-1.5 rounded-md transition"
            :class="state.role === 'viewer' ? 'bg-[#9146FF] text-white shadow' : 'text-zinc-400 hover:text-zinc-200'"
            @click="setRole('viewer')"
          >
            Viewer (User)
          </button>
        </div>

        <div v-if="state.role === 'broadcaster'" class="space-y-1">
          <label class="text-[11px] uppercase tracking-wider text-zinc-400">Active Channel</label>
          <select
            v-model="state.broadcasterId"
            class="w-full bg-[#111116] border border-zinc-700/70 rounded-lg px-2.5 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option v-for="bc in broadcasters" :key="bc.user_id" :value="bc.user_id">
              {{ bc.user_name }}
            </option>
          </select>
        </div>

        <div v-else class="space-y-1">
          <label class="text-[11px] uppercase tracking-wider text-zinc-400">Logged-in User</label>
          <select
            v-model="state.viewerUserId"
            class="w-full bg-[#111116] border border-zinc-700/70 rounded-lg px-2.5 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option v-for="u in viewers" :key="u.user_id" :value="u.user_id">
              {{ u.user_name }}
            </option>
          </select>
        </div>
      </div>

      <!-- Primary Navigation (role-scoped per B12) -->
      <nav class="px-3 space-y-1">
        <button
          v-for="item in visibleNavItems"
          :key="item.id"
          type="button"
          class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition"
          :class="
            state.currentPage === item.id
              ? 'bg-[#2C2541] text-white border border-purple-500/30'
              : 'text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800/40'
          "
          @click="navigate(item.id)"
        >
          <component :is="item.icon" class="w-4 h-4 shrink-0" :class="state.currentPage === item.id ? 'text-[#A970FF]' : ''" />
          <span>{{ item.label }}</span>
        </button>
      </nav>
    </div>

    <!-- Live Simulator (Broadcaster-only) & Multi-Tab Sync -->
    <div class="p-4 border-t border-zinc-800/80 space-y-2">
      <div class="flex items-center justify-between text-[11px] text-zinc-400">
        <span v-if="state.role === 'broadcaster'" class="flex items-center gap-1.5">
          <Zap class="w-3.5 h-3.5 text-amber-400" />
          EventSub Simulator
        </span>
        <span v-else class="text-zinc-500">Multi-Tab Data Sync</span>
        <button
          type="button"
          title="Sync data from server"
          class="text-zinc-400 hover:text-white transition flex items-center gap-1"
          @click="triggerRefresh()"
        >
          <RefreshCw class="w-3 h-3" /> Sync
        </button>
      </div>
      <div v-if="state.role === 'broadcaster'" class="grid grid-cols-2 gap-1.5">
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200 transition"
          @click="handleSimulate('message')"
        >
          + Chat Msg
        </button>
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md bg-[#9146FF]/20 hover:bg-[#9146FF]/35 border border-[#9146FF]/40 text-xs text-purple-200 transition"
          @click="handleSimulate('cheer')"
        >
          + 300 Bits
        </button>
      </div>
    </div>
  </aside>
</template>
