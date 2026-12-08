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
import { useI18n } from '../composables/useI18n'
import { formatUtc8Short as relativeTime } from '../utils/time'
import StatCard from '../components/StatCard.vue'
import EventBadge from '../components/EventBadge.vue'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Filler, Tooltip)

const { state, navigate, usePageDraft } = useSession()
const { t } = useI18n()
const { period, eventType } = toRefs(usePageDraft('dashboard', { period: '7d', eventType: 'follow' }).value)

const eventTypeOptions = computed(() => [
  { value: 'follow', label: t('dashboard.eventTypes.follow'), color: '#34D399', fill: 'rgba(52, 211, 153, 0.16)' },
  { value: 'sub', label: t('dashboard.eventTypes.sub'), color: '#9146FF', fill: 'rgba(145, 70, 255, 0.16)' },
  { value: 'gifting_sub', label: t('dashboard.eventTypes.gifting_sub'), color: '#E879F9', fill: 'rgba(232, 121, 249, 0.16)' },
  { value: 'cheer', label: t('dashboard.eventTypes.cheer'), color: '#FBBF24', fill: 'rgba(251, 191, 36, 0.16)' },
  { value: 'message', label: t('dashboard.eventTypes.message'), color: '#38BDF8', fill: 'rgba(56, 189, 248, 0.16)' },
  { value: 'sub_end', label: t('dashboard.eventTypes.sub_end'), color: '#FB7185', fill: 'rgba(251, 113, 133, 0.16)' },
  { value: 'unfollow', label: t('dashboard.eventTypes.unfollow'), color: '#F87171', fill: 'rgba(248, 113, 113, 0.16)' },
])

const selectedEventOption = computed(
  () => eventTypeOptions.value.find((o) => o.value === eventType.value) || eventTypeOptions.value[0],
)

const data = ref({
  metrics: {
    total_events: { value: 0, change_pct: 0 },
    messages: { value: 0, change_pct: 0 },
    followers: { value: 0, change_pct: 0 },
    total_subscriptions: { value: 0, change_pct: 0 },
  },
  event_activity: [],
  event_activity_by_type: {},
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

const activeSeries = computed(
  () => data.value.event_activity_by_type?.[eventType.value] || [],
)

const chartData = computed(() => ({
  labels: activeSeries.value.map((d) => d.label),
  datasets: [
    {
      label: selectedEventOption.value.label,
      data: activeSeries.value.map((d) => d.count),
      borderColor: selectedEventOption.value.color,
      backgroundColor: selectedEventOption.value.fill,
      borderWidth: 3,
      pointBackgroundColor: selectedEventOption.value.color,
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
      beginAtZero: true,
      grid: { color: 'rgba(63, 63, 70, 0.4)' },
      ticks: { color: '#A1A1AA', precision: 0 },
    },
  },
}
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-white">{{ t('dashboard.title') }}</h1>
        <p class="text-sm text-zinc-400 mt-1">{{ t('dashboard.subtitle') }}</p>
      </div>
      <select
        v-model="period"
        class="bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-4 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
      >
        <option value="7d">{{ t('common.periods.7d') }}</option>
        <option value="15d">{{ t('common.periods.15d') }}</option>
        <option value="30d">{{ t('common.periods.30d') }}</option>
      </select>
    </div>

    <!-- 4 KPI Stat Cards (Figma Page 10) -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      <StatCard :title="t('dashboard.kpiTotalEvents')" :value="data.metrics.total_events.value" :change-pct="data.metrics.total_events.change_pct" />
      <StatCard :title="t('dashboard.kpiMessages')" :value="data.metrics.messages.value" :change-pct="data.metrics.messages.change_pct" />
      <StatCard :title="t('dashboard.kpiFollowers')" :value="data.metrics.followers.value" :change-pct="data.metrics.followers.change_pct" />
      <StatCard :title="t('dashboard.kpiTotalSubscriptions')" :value="data.metrics.total_subscriptions.value" :change-pct="data.metrics.total_subscriptions.change_pct" />
    </div>

    <!-- Activity Chart & Recent Events -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div class="lg:col-span-2 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
        <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 class="text-lg font-bold text-white">{{ t('dashboard.eventActivityTitle') }}</h2>
            <span class="text-xs text-zinc-400">{{ t('dashboard.perDay', { label: selectedEventOption.label }) }}</span>
          </div>
          <select
            v-model="eventType"
            :aria-label="t('dashboard.eventTypeAria')"
            class="bg-[#13131A] border border-zinc-700/80 rounded-xl px-3 py-1.5 text-xs text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option v-for="opt in eventTypeOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
        </div>
        <div class="h-72">
          <Line :data="chartData" :options="chartOptions" />
        </div>
      </div>

      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 flex flex-col">
        <div class="flex items-center justify-between mb-4">
          <h2 class="text-lg font-bold text-white">{{ t('dashboard.recentEventsTitle') }}</h2>
          <button
            type="button"
            class="text-xs font-semibold text-[#A970FF] hover:underline"
            @click="navigate('events')"
          >
            {{ t('dashboard.viewAll') }}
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
