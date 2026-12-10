<script setup>
import { ref, watch, onMounted, computed, toRefs } from 'vue'
import { Line, Bar } from 'vue-chartjs'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Filler,
  Tooltip,
  Legend,
} from 'chart.js'
import { Flame, Trophy, Sparkles, Search, MessageSquareText, Database } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import StatCard from '../components/StatCard.vue'
import FollowerChangesDrawer from '../components/FollowerChangesDrawer.vue'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Filler, Tooltip, Legend)

const { state, usePageDraft } = useSession()
const { t } = useI18n()

const { subTab, period } = toRefs(usePageDraft('analytics', { subTab: 'overview', period: '7d' }).value)
const drawerOpen = ref(false)
const followerChanges = ref({ new_count: 0, lost_count: 0, net_change: 0, new_followers: [], lost_followers: [] })

const overview = ref({
  metrics: {
    followers: { value: 0, change_pct: 0 },
    total_subscriptions: { value: 0, change_pct: 0 },
    total_bits: { value: 0, change_pct: 0 },
    avg_messages_per_day: { value: 0, change_pct: 0 },
  },
  daily_follows: [],
  daily_bits: [],
  subscription_distribution: [],
  gift_stats: { total_gifted: 0, top_gifter: null, avg_gift_batch: null },
})

const interactions = ref({
  tag_effectiveness: [],
  top_viewers: [],
})

const behaviorInsights = ref({
  trending_searches: [],
  hot_threads: [],
  mongo_available: true,
})

const streams = ref([])
const selectedStreamId = ref('')
const timeline = ref({ stream_id: '', title: '', buckets: [] })

async function loadOverview() {
  const res = await api.getAnalyticsOverview({
    broadcaster_id: state.broadcasterId,
    period: period.value,
  })
  overview.value = res
}

async function openFollowerDrawer() {
  followerChanges.value = await api.getFollowerChanges({
    broadcaster_id: state.broadcasterId,
    period: period.value,
  })
  drawerOpen.value = true
}

async function loadInteractions() {
  const [interRes, streamRes] = await Promise.all([
    api.getAnalyticsInteractions({ broadcaster_id: state.broadcasterId }),
    api.getStreams({ broadcaster_id: state.broadcasterId }),
  ])
  interactions.value = {
    tag_effectiveness: (interRes.tag_effectiveness || interRes.tag_comparison || []).map((t) => ({
      ...t,
      msgs_per_hour: t.msgs_per_hour ?? t.avg_messages_per_hour ?? 0,
      bits_total: t.bits_total ?? t.avg_bits ?? 0,
      subs_gained: t.subs_gained ?? t.avg_new_subs ?? 0,
    })),
    top_viewers: (interRes.top_viewers || interRes.top_interactors || []).map((v, idx) => ({
      ...v,
      rank: v.rank ?? idx + 1,
      replies_sent: v.replies_sent ?? v.replies_sparked ?? 0,
      bits_cheered: v.bits_cheered ?? v.total_bits ?? 0,
    })),
  }
  streams.value = streamRes.items || []
  if (streams.value.length > 0) {
    const exists = streams.value.some((s) => s.stream_id === selectedStreamId.value)
    if (!exists) selectedStreamId.value = streams.value[0].stream_id
    await loadStreamTimeline()
  } else {
    timeline.value = { stream_id: '', title: '', buckets: [] }
  }
}

async function loadStreamTimeline() {
  if (!selectedStreamId.value) return
  const res = await api.getStreamTimeline(selectedStreamId.value)
  timeline.value = {
    ...res,
    buckets: (res.buckets || []).map((b) => ({
      ...b,
      minute_label: b.minute_label || b.bucket_label || '',
      cheers_bits: b.cheers_bits ?? b.cheer_bits ?? 0,
      subs_and_follows: b.subs_and_follows ?? b.subs_and_gifts ?? 0,
      highlight_note: b.highlight_note ?? (b.is_highlight ? b.note : null),
    })),
  }
}

async function loadBehaviorInsights() {
  try {
    const res = await api.getBehaviorInsights({ broadcaster_id: state.broadcasterId })
    const rawSearches = res?.trending_searches || res?.top_searched_keywords || []
    const rawThreads = res?.hot_threads || res?.most_viewed_threads || []
    behaviorInsights.value = {
      trending_searches: rawSearches.map((item) => ({
        keyword: item.keyword ?? item.query ?? '',
        count: item.count ?? item.search_count ?? 0,
      })),
      hot_threads: rawThreads.map((item) => ({
        root_event_id: item.root_event_id ?? item.parent_message_id ?? item.event_id,
        message: item.message ?? item.preview ?? '',
        author: item.author ?? null,
        view_count: item.view_count ?? item.views ?? 0,
        unique_viewers: item.unique_viewers ?? null,
      })),
      mongo_available: res?.mongo_available !== false,
    }
  } catch {
    behaviorInsights.value = {
      trending_searches: [],
      hot_threads: [],
      mongo_available: false,
    }
  }
}

async function loadAll() {
  await Promise.all([loadOverview(), loadInteractions(), loadBehaviorInsights()])
}

watch(() => [state.broadcasterId, state.refreshTick], loadAll)
watch(period, loadOverview)
watch(selectedStreamId, loadStreamTimeline)
onMounted(loadAll)

const followerChartData = computed(() => ({
  labels: overview.value.daily_follows.map((d) => d.label),
  datasets: [
    {
      label: t('analytics.dailyFollowsDataset'),
      data: overview.value.daily_follows.map((d) => d.count),
      borderColor: '#10B981',
      backgroundColor: 'rgba(16, 185, 129, 0.14)',
      borderWidth: 3,
      tension: 0.35,
      fill: true,
    },
  ],
}))

const bitsChartData = computed(() => ({
  labels: overview.value.daily_bits.map((d) => d.label),
  datasets: [
    {
      label: t('analytics.dailyBitsDataset'),
      data: overview.value.daily_bits.map((d) => d.bits),
      backgroundColor: '#F59E0B',
      borderRadius: 8,
    },
  ],
}))

const tagChartData = computed(() => ({
  labels: interactions.value.tag_effectiveness.map((row) => row.tag_name),
  datasets: [
    {
      label: t('analytics.tagVelocityDataset'),
      data: interactions.value.tag_effectiveness.map((row) => row.msgs_per_hour),
      backgroundColor: '#9146FF',
      borderRadius: 8,
    },
  ],
}))

const timelineChartData = computed(() => ({
  labels: timeline.value.buckets.map((b) => b.minute_label),
  datasets: [
    {
      label: t('analytics.timelineDatasetMessages'),
      data: timeline.value.buckets.map((b) => b.messages),
      borderColor: '#9146FF',
      backgroundColor: 'rgba(145, 70, 255, 0.18)',
      borderWidth: 3,
      tension: 0.35,
      fill: true,
    },
    {
      label: t('analytics.timelineDatasetSubsFollows'),
      data: timeline.value.buckets.map((b) => b.subs_and_follows * 20),
      borderColor: '#10B981',
      borderWidth: 2,
      tension: 0.35,
    },
  ],
}))

const baseChartOpts = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { labels: { color: '#D4D4D8' } } },
  scales: {
    x: { grid: { display: false }, ticks: { color: '#A1A1AA' } },
    y: { grid: { color: 'rgba(63, 63, 70, 0.4)' }, ticks: { color: '#A1A1AA' } },
  },
}

const totalTierSubs = computed(() =>
  overview.value.subscription_distribution.reduce((acc, s) => acc + s.count, 0)
)
const tierPercent = (count) => totalTierSubs.value ? Math.round(count * 100 / totalTierSubs.value) : 0
</script>

<template>
  <div class="space-y-6">
    <!-- Header & Sub-tab Switcher -->
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-white">{{ t('analytics.title') }}</h1>
        <p class="text-sm text-zinc-400 mt-1">{{ t('analytics.subtitle') }}</p>
      </div>

      <div class="flex items-center gap-3">
        <div class="flex rounded-xl bg-[#1C1C24] p-1 border border-zinc-800">
          <button
            type="button"
            class="px-4 py-1.5 rounded-lg text-xs font-semibold transition"
            :class="subTab === 'overview' ? 'bg-[#9146FF] text-white' : 'text-zinc-400 hover:text-white'"
            @click="subTab = 'overview'"
          >
            {{ t('analytics.tabOverview') }}
          </button>
          <button
            type="button"
            class="px-4 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5"
            :class="subTab === 'interactions' ? 'bg-[#9146FF] text-white' : 'text-zinc-400 hover:text-white'"
            @click="subTab = 'interactions'"
          >
            <Sparkles class="w-3.5 h-3.5" /> {{ t('analytics.tabInteractions') }}
          </button>
        </div>

        <select
          v-if="subTab === 'overview'"
          v-model="period"
          class="bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-3.5 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
        >
          <option value="7d">{{ t('common.periods.7d') }}</option>
          <option value="15d">{{ t('common.periods.15d') }}</option>
          <option value="30d">{{ t('common.periods.30d') }}</option>
        </select>
      </div>
    </div>

    <!-- TAB 1: Channel Overview (Figma Pages 16-18) -->
    <div v-if="subTab === 'overview'" class="space-y-6">
      <p class="text-sm text-zinc-400">
        {{ t('analytics.disclaimer') }}
      </p>
      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-xl p-5 flex flex-col justify-between min-h-[126px]">
          <div class="flex items-center justify-between">
            <span class="text-sm text-zinc-400 font-medium">{{ t('analytics.kpiFollowEvents') }}</span>
            <button
              type="button"
              class="text-xs font-semibold text-[#A970FF] hover:underline"
              @click="openFollowerDrawer"
            >
              {{ t('analytics.viewChanges') }}
            </button>
          </div>
          <div class="text-3xl font-bold tracking-tight text-white my-2">
            {{ overview.metrics.followers.value.toLocaleString() }}
          </div>
          <div class="text-xs font-medium" :class="overview.metrics.followers.change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'">
            {{ overview.metrics.followers.change_pct >= 0 ? '+' : '' }}{{ overview.metrics.followers.change_pct.toFixed(1) }}% {{ t('components.statCard.vsPreviousPeriod') }}
          </div>
        </div>

        <StatCard
          :title="t('analytics.kpiSubEvents')"
          :value="overview.metrics.total_subscriptions.value"
          :change-pct="overview.metrics.total_subscriptions.change_pct"
        />
        <StatCard
          :title="t('analytics.kpiBitsQuantity')"
          :value="overview.metrics.total_bits.value ?? t('common.na')"
          :change-pct="overview.metrics.total_bits.change_pct"
        />
        <StatCard
          :title="t('analytics.kpiAvgMessages')"
          :value="overview.metrics.avg_messages_per_day.value"
          :change-pct="overview.metrics.avg_messages_per_day.change_pct"
        />
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-4">{{ t('analytics.dailyFollowsTitle') }}</h2>
          <div class="h-64">
            <Line :data="followerChartData" :options="baseChartOpts" />
          </div>
        </div>

        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-4">{{ t('analytics.dailyBitsTitle') }}</h2>
          <div class="h-64">
            <Bar :data="bitsChartData" :options="baseChartOpts" />
          </div>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
          <h2 class="text-lg font-bold text-white">{{ t('analytics.subByTierTitle') }}</h2>
          <p v-if="totalTierSubs === 0" class="text-sm text-zinc-400">{{ t('analytics.noSubEvents') }}</p>
          <div v-for="tier in overview.subscription_distribution" :key="tier.tier" class="space-y-1.5">
            <div class="flex justify-between text-xs text-zinc-300">
              <span class="font-semibold">{{ tier.tier }}</span>
              <span>{{ tier.count.toLocaleString() }} ({{ tierPercent(tier.count) }}%)</span>
            </div>
            <div class="w-full h-2.5 bg-zinc-800 rounded-full overflow-hidden">
              <div
                class="h-full bg-[#9146FF] rounded-full"
                :style="{ width: `${tierPercent(tier.count)}%` }"
              />
            </div>
          </div>
        </div>

        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 flex flex-col justify-between">
          <h2 class="text-lg font-bold text-white mb-4">{{ t('analytics.giftStatsTitle') }}</h2>
          <div class="grid grid-cols-3 gap-4">
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">{{ t('analytics.giftedSubsQuantity') }}</div>
              <div class="text-2xl font-bold text-fuchsia-300">{{ overview.gift_stats.total_gifted?.toLocaleString() ?? t('common.na') }}</div>
            </div>
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">{{ t('analytics.topIdentifiedGifter') }}</div>
              <div class="text-xl font-bold text-white truncate">{{ overview.gift_stats.top_gifter ?? t('common.na') }}</div>
            </div>
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">{{ t('analytics.subsPerGiftEvent') }}</div>
              <div class="text-2xl font-bold text-purple-300">{{ overview.gift_stats.avg_gift_batch ?? t('common.na') }}</div>
            </div>
          </div>
          <p class="text-xs text-zinc-400 mt-3">{{ t('analytics.giftStatsNote') }}</p>
        </div>
      </div>
    </div>

    <!-- TAB 2: Channel Interaction Lab (TA Feedback Extension + MongoDB Hybrid Analytics) -->
    <div v-else class="space-y-6">
      <!-- 1. Stream Tag Effectiveness -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div class="lg:col-span-5 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-1">{{ t('analytics.tagVelocityTitle') }}</h2>
          <p class="text-xs text-zinc-400 mb-4">{{ t('analytics.tagVelocitySubtitle') }}</p>
          <div class="h-60">
            <Bar :data="tagChartData" :options="baseChartOpts" />
          </div>
        </div>

        <div class="lg:col-span-7 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 overflow-x-auto">
          <h2 class="text-lg font-bold text-white mb-1">{{ t('analytics.tagMatrixTitle') }}</h2>
          <p class="text-xs text-zinc-400 mb-4">{{ t('analytics.tagMatrixSubtitle') }}</p>
          <table class="w-full text-left text-sm">
            <thead>
              <tr class="text-xs text-zinc-400 border-b border-zinc-800">
                <th class="pb-2.5">{{ t('analytics.colTag') }}</th>
                <th class="pb-2.5">{{ t('analytics.colStreams') }}</th>
                <th class="pb-2.5">{{ t('analytics.colMsgsPerHr') }}</th>
                <th class="pb-2.5">{{ t('analytics.colTotalBits') }}</th>
                <th class="pb-2.5">{{ t('analytics.colSubsGained') }}</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-zinc-800/60">
              <tr v-for="row in interactions.tag_effectiveness" :key="row.tag_name" class="text-zinc-200">
                <td class="py-3 font-semibold text-[#A970FF]">#{{ row.tag_name }}</td>
                <td class="py-3">{{ row.stream_count }}</td>
                <td class="py-3 font-mono">{{ row.msgs_per_hour.toLocaleString() }}</td>
                <td class="py-3 text-amber-300 font-mono">{{ row.bits_total.toLocaleString() }}</td>
                <td class="py-3 text-emerald-400 font-mono">+{{ row.subs_gained }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- 2. Single-Stream Highlight Timeline -->
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-lg font-bold text-white flex items-center gap-2">
              <Flame class="w-5 h-5 text-amber-400" /> {{ t('analytics.timelineTitle') }}
            </h2>
            <p class="text-xs text-zinc-400">{{ t('analytics.timelineSubtitle') }}</p>
          </div>
          <select
            v-model="selectedStreamId"
            class="bg-[#13131A] border border-zinc-700/80 rounded-xl px-4 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
          >
            <option v-for="st in streams" :key="st.stream_id" :value="st.stream_id">
              {{ st.title }} ({{ st.game_name }})
            </option>
          </select>
        </div>

        <div class="h-64">
          <Line :data="timelineChartData" :options="baseChartOpts" />
        </div>

        <div class="flex flex-wrap gap-2 pt-2">
          <template v-for="b in timeline.buckets" :key="b.minute_label">
            <div
              v-if="b.highlight_note"
              class="px-3 py-1.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-xs text-amber-200"
            >
              <strong>{{ b.minute_label }}</strong> · {{ b.highlight_note }} ({{ b.cheers_bits }} {{ t('analytics.bitsUnit') }})
            </div>
          </template>
        </div>
      </div>

      <!-- 3. Top Engaged Viewers -->
      <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
        <h2 class="text-lg font-bold text-white flex items-center gap-2 mb-4">
          <Trophy class="w-5 h-5 text-amber-400" /> {{ t('analytics.leaderboardTitle') }}
        </h2>
        <div class="space-y-2.5">
          <div
            v-for="v in interactions.top_viewers"
            :key="v.user_id"
            class="p-3.5 rounded-xl bg-[#252530] border border-zinc-800 flex items-center justify-between gap-4"
          >
            <div class="flex items-center gap-3">
              <span class="w-7 h-7 rounded-full bg-[#9146FF]/25 text-[#A970FF] font-bold text-xs flex items-center justify-center">
                #{{ v.rank }}
              </span>
              <div>
                <div class="font-semibold text-sm text-white">{{ v.user_name }}</div>
                <div class="text-xs text-zinc-400">
                  {{ t('analytics.viewerStatsLine', { messages: v.messages, replies: v.replies_sent, bits: v.bits_cheered, gifts: v.gifted_subs }) }}
                </div>
              </div>
            </div>
            <div class="text-right">
              <div class="text-lg font-bold text-emerald-400">{{ v.interaction_score }}</div>
              <div class="text-[10px] uppercase tracking-wider text-zinc-500">{{ t('analytics.scoreLabel') }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- 4. NoSQL Behavior Insights (MongoDB search_logs + thread_view_logs) -->
      <div class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="text-lg font-bold text-white flex items-center gap-2">
              <Database class="w-5 h-5 text-[#A970FF]" /> {{ t('analytics.behaviorInsightsTitle') }}
            </h2>
            <p class="text-xs text-zinc-400 mt-0.5">{{ t('analytics.behaviorInsightsSubtitle') }}</p>
          </div>
        </div>

        <div
          v-if="!behaviorInsights.mongo_available"
          class="px-4 py-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200"
        >
          {{ t('analytics.mongoUnavailableNotice') }}
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <!-- Trending Searches -->
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-base font-bold text-white flex items-center gap-2">
                <Search class="w-4 h-4 text-[#A970FF]" /> {{ t('analytics.trendingSearchesTitle') }}
              </h3>
              <span class="text-[11px] font-mono px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                {{ t('analytics.trendingSearchesSource') }}
              </span>
            </div>

            <div v-if="!behaviorInsights.trending_searches.length" class="py-6 text-center text-sm text-zinc-400">
              {{ t('analytics.trendingSearchesEmpty') }}
            </div>

            <div v-else class="space-y-2.5">
              <div
                v-for="(item, idx) in behaviorInsights.trending_searches"
                :key="`${item.keyword}-${idx}`"
                class="p-3 rounded-xl bg-[#252530] border border-zinc-800 flex items-center justify-between gap-3"
              >
                <div class="flex items-center gap-3 min-w-0">
                  <span class="w-6 h-6 rounded-full bg-[#9146FF]/20 text-[#A970FF] font-bold text-xs flex items-center justify-center shrink-0">
                    #{{ idx + 1 }}
                  </span>
                  <span class="text-sm font-semibold text-white truncate">{{ item.keyword }}</span>
                </div>
                <span class="text-xs font-mono px-2.5 py-1 rounded-full bg-[#181820] border border-zinc-700 text-purple-200 shrink-0">
                  {{ t('analytics.searchCountUnit', { count: item.count.toLocaleString() }) }}
                </span>
              </div>
            </div>
          </div>

          <!-- Hot Threads -->
          <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-base font-bold text-white flex items-center gap-2">
                <MessageSquareText class="w-4 h-4 text-amber-400" /> {{ t('analytics.hotThreadsTitle') }}
              </h3>
              <span class="text-[11px] font-mono px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                {{ t('analytics.hotThreadsSource') }}
              </span>
            </div>

            <div v-if="!behaviorInsights.hot_threads.length" class="py-6 text-center text-sm text-zinc-400">
              {{ t('analytics.hotThreadsEmpty') }}
            </div>

            <div v-else class="space-y-2.5">
              <div
                v-for="(thread, idx) in behaviorInsights.hot_threads"
                :key="`${thread.root_event_id}-${idx}`"
                class="p-3.5 rounded-xl bg-[#252530] border border-zinc-800 flex items-start justify-between gap-3"
              >
                <div class="min-w-0 space-y-1">
                  <div class="flex flex-wrap items-center gap-2 text-xs">
                    <span class="font-mono font-semibold text-[#A970FF]">
                      {{ t('analytics.threadIdLabel', { id: thread.root_event_id }) }}
                    </span>
                    <span v-if="thread.author" class="text-zinc-400">@{{ thread.author }}</span>
                  </div>
                  <p class="text-sm text-zinc-200 line-clamp-2 break-words">
                    {{ thread.message || t('analytics.threadNoPreview') }}
                  </p>
                </div>
                <div class="text-right shrink-0 space-y-1">
                  <div class="text-xs font-mono px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-200">
                    {{ t('analytics.threadViewsUnit', { count: thread.view_count.toLocaleString() }) }}
                  </div>
                  <div v-if="thread.unique_viewers !== null" class="text-[11px] text-zinc-400">
                    {{ t('analytics.threadUniqueViewers', { count: thread.unique_viewers.toLocaleString() }) }}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <FollowerChangesDrawer :open="drawerOpen" :changes="followerChanges" @close="drawerOpen = false" />
  </div>
</template>
