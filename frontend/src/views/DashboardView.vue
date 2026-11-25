<script setup>
import { ref, watch, onMounted, computed, toRefs } from 'vue'
import { Line } from 'vue-chartjs'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Filler,
  Tooltip,
} from 'chart.js'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import StatCard from '../components/StatCard.vue'
import EventBadge from '../components/EventBadge.vue'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Filler, Tooltip)

const { state, navigate, usePageDraft } = useSession()
const { period } = toRefs(usePageDraft('dashboard', { period: '7d' }).value)
const data = ref({
  metrics: {
    total_events: { value: 0, change_pct: 0 },
    messages: { value: 0, change_pct: 0 },
    followers: { value: 0, change_pct: 0 },
    total_subscriptions: { value: 0, change_pct: 0 },
  },
  event_activity: [],
  recent_events: [],
})

async function load() {
  data.value = await api.getDashboard({
    broadcaster_id: state.broadcasterId,
    period: period.value,
  })
}

watch(() => [state.broadcasterId, state.refreshTick, period.value], load)
onMounted(load)

const chartData = computed(() => ({
  labels: data.value.event_activity.map((d) => d.label),
  datasets: [
    {
      label: 'Events',
      data: data.value.event_activity.map((d) => d.count),
      borderColor: '#9146FF',
      backgroundColor: 'rgba(145, 70, 255, 0.16)',
      borderWidth: 3,
      pointBackgroundColor: '#A970FF',
      pointRadius: 4,
      tension: 0.35,
      fill: true,
    },
  ],
}))

const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { display: false },
  },
  scales: {
    x: {
      grid: { display: false },
      ticks: { color: '#A1A1AA' },
    },
    y: {
      grid: { color: 'rgba(63, 63, 70, 0.4)' },
      ticks: { color: '#A1A1AA' },
    },
  },
}

function relativeTime(iso) {
  if (!iso) return ''
  return iso.replace('T', ' ').slice(5, 16)
}
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-white">Dashboard</h1>
        <p class="text-sm text-zinc-400 mt-1">Overview of your Twitch channel activity</p>
      </div>
      <select
        v-model="period"
        class="bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-4 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
      >
        <option value="7d">Last 7 Days</option>
        <option value="15d">Half a month</option>
        <option value="30d">A month</option>
      </select>
    </div>

    <!-- 4 KPI Stat Cards (Figma Page 10) -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      <StatCard title="Total Events" :value="data.metrics.total_events.value" :change-pct="data.metrics.total_events.change_pct" />
      <StatCard title="Messages" :value="data.metrics.messages.value" :change-pct="data.metrics.messages.change_pct" />
      <StatCard title="Followers" :value="data.metrics.followers.value" :change-pct="data.metrics.followers.change_pct" />
      <StatCard title="Total Subscriptions" :value="data.metrics.total_subscriptions.value" :change-pct="data.metrics.total_subscriptions.change_pct" />
    </div>

    <!-- Activity Chart & Recent Events -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div class="lg:col-span-2 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
        <div class="flex items-center justify-between mb-4">
          <h2 class="text-lg font-bold text-white">Event Activity</h2>
          <span class="text-xs text-zinc-400">Events per day</span>
        </div>
        <div class="h-72">
          <Line :data="chartData" :options="chartOptions" />
        </div>
      </div>

      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 flex flex-col">
        <div class="flex items-center justify-between mb-4">
          <h2 class="text-lg font-bold text-white">Recent Events</h2>
          <button
            type="button"
            class="text-xs font-semibold text-[#A970FF] hover:underline"
            @click="navigate('events')"
          >
            View All
          </button>
        </div>

        <div class="space-y-3 flex-1 overflow-y-auto">
          <div
            v-for="ev in data.recent_events"
            :key="ev.event_id"
            class="p-3 rounded-xl bg-[#252530] border border-zinc-800/70 flex items-start justify-between gap-2"
          >
            <div class="min-w-0">
              <div class="flex items-center gap-2 mb-1">
                <span class="text-sm font-semibold text-white truncate">{{ ev.user_name }}</span>
                <EventBadge :type="ev.event_type" />
              </div>
              <p class="text-xs text-zinc-300 truncate">{{ ev.summary }}</p>
            </div>
            <span class="text-[11px] text-zinc-500 whitespace-nowrap">{{ relativeTime(ev.occurred_at) }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
