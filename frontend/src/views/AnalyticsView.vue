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
import { Flame, Trophy, Sparkles, Database } from 'lucide-vue-next'
import { api } from '../api'
import { useSession } from '../composables/useSession'
import StatCard from '../components/StatCard.vue'
import FollowerChangesDrawer from '../components/FollowerChangesDrawer.vue'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Filler, Tooltip, Legend)

const { state, usePageDraft } = useSession()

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
  nosql_behavior: { trending_searches: [], hot_threads: [] },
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
  const nb = interRes.nosql_behavior || interRes.behavior_insights || {}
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
    nosql_behavior: {
      trending_searches: (interRes.trending_searches || nb.trending_searches || nb.top_searched_keywords || []).map((s) => ({
        keyword: s.keyword,
        search_count: s.search_count ?? s.count ?? 0,
      })),
      hot_threads: (interRes.hot_threads || nb.hot_threads || nb.most_viewed_threads || []).map((th) => ({
        ...th,
        author_name: th.author_name || th.author || 'chatter',
      })),
    },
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

async function loadAll() {
  await Promise.all([loadOverview(), loadInteractions()])
}

watch(() => [state.broadcasterId, state.refreshTick], loadAll)
watch(period, loadOverview)
watch(selectedStreamId, loadStreamTimeline)
onMounted(loadAll)

const followerChartData = computed(() => ({
  labels: overview.value.daily_follows.map((d) => d.label),
  datasets: [
    {
      label: 'Recorded follow events',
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
      label: 'Recorded Bits (quantity)',
      data: overview.value.daily_bits.map((d) => d.bits),
      backgroundColor: '#F59E0B',
      borderRadius: 8,
    },
  ],
}))

const tagChartData = computed(() => ({
  labels: interactions.value.tag_effectiveness.map((t) => t.tag_name),
  datasets: [
    {
      label: 'Messages / Hour',
      data: interactions.value.tag_effectiveness.map((t) => t.msgs_per_hour),
      backgroundColor: '#9146FF',
      borderRadius: 8,
    },
  ],
}))

const timelineChartData = computed(() => ({
  labels: timeline.value.buckets.map((b) => b.minute_label),
  datasets: [
    {
      label: 'Messages',
      data: timeline.value.buckets.map((b) => b.messages),
      borderColor: '#9146FF',
      backgroundColor: 'rgba(145, 70, 255, 0.18)',
      borderWidth: 3,
      tension: 0.35,
      fill: true,
    },
    {
      label: 'Subs + Follows (x20 scale)',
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
        <h1 class="text-3xl font-bold text-white">Analytics</h1>
        <p class="text-sm text-zinc-400 mt-1">Channel growth metrics & deep stream interaction analytics</p>
      </div>

      <div class="flex items-center gap-3">
        <div class="flex rounded-xl bg-[#1C1C24] p-1 border border-zinc-800">
          <button
            type="button"
            class="px-4 py-1.5 rounded-lg text-xs font-semibold transition"
            :class="subTab === 'overview' ? 'bg-[#9146FF] text-white' : 'text-zinc-400 hover:text-white'"
            @click="subTab = 'overview'"
          >
            Channel Overview
          </button>
          <button
            type="button"
            class="px-4 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5"
            :class="subTab === 'interactions' ? 'bg-[#9146FF] text-white' : 'text-zinc-400 hover:text-white'"
            @click="subTab = 'interactions'"
          >
            <Sparkles class="w-3.5 h-3.5" /> Interaction Lab
          </button>
        </div>

        <select
          v-if="subTab === 'overview'"
          v-model="period"
          class="bg-[#1C1C24] border border-zinc-700/80 rounded-xl px-3.5 py-2 text-sm text-zinc-100 focus:outline-none focus:border-[#9146FF]"
        >
          <option value="7d">Last 7 Days</option>
          <option value="15d">Half a month</option>
          <option value="30d">A month</option>
        </select>
      </div>
    </div>

    <!-- TAB 1: Channel Overview (Figma Pages 16-18) -->
    <div v-if="subTab === 'overview'" class="space-y-6">
      <p class="text-sm text-zinc-400">
        Recorded events in the selected UTC period, not current follower/subscriber membership.
        Membership totals and monetary revenue are unavailable. Missing quantities are shown as N/A.
      </p>
      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-xl p-5 flex flex-col justify-between min-h-[126px]">
          <div class="flex items-center justify-between">
            <span class="text-sm text-zinc-400 font-medium">Recorded Follow Events</span>
            <button
              type="button"
              class="text-xs font-semibold text-[#A970FF] hover:underline"
              @click="openFollowerDrawer"
            >
              View Changes
            </button>
          </div>
          <div class="text-3xl font-bold tracking-tight text-white my-2">
            {{ overview.metrics.followers.value.toLocaleString() }}
          </div>
          <div class="text-xs font-medium" :class="overview.metrics.followers.change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'">
            {{ overview.metrics.followers.change_pct >= 0 ? '+' : '' }}{{ overview.metrics.followers.change_pct.toFixed(1) }}% vs previous period
          </div>
        </div>

        <StatCard
          title="Recorded Subscription Events"
          :value="overview.metrics.total_subscriptions.value"
          :change-pct="overview.metrics.total_subscriptions.change_pct"
        />
        <StatCard
          title="Recorded Bits (Quantity)"
          :value="overview.metrics.total_bits.value ?? 'N/A'"
          :change-pct="overview.metrics.total_bits.change_pct"
        />
        <StatCard
          title="Avg Messages / Day"
          :value="overview.metrics.avg_messages_per_day.value"
          :change-pct="overview.metrics.avg_messages_per_day.change_pct"
        />
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-4">Daily Recorded Follow Events</h2>
          <div class="h-64">
            <Line :data="followerChartData" :options="baseChartOpts" />
          </div>
        </div>

        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-4">Daily Recorded Bits</h2>
          <div class="h-64">
            <Bar :data="bitsChartData" :options="baseChartOpts" />
          </div>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div class="bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-4">
          <h2 class="text-lg font-bold text-white">Recorded Subscription Events by Tier</h2>
          <p v-if="totalTierSubs === 0" class="text-sm text-zinc-400">No subscription events recorded in this period.</p>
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
          <h2 class="text-lg font-bold text-white mb-4">Recorded Gift Subscription Stats</h2>
          <div class="grid grid-cols-3 gap-4">
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">Gifted Subscriptions (Quantity)</div>
              <div class="text-2xl font-bold text-fuchsia-300">{{ overview.gift_stats.total_gifted?.toLocaleString() ?? 'N/A' }}</div>
            </div>
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">Top Identified Gifter</div>
              <div class="text-xl font-bold text-white truncate">{{ overview.gift_stats.top_gifter ?? 'N/A' }}</div>
            </div>
            <div class="bg-[#252530] rounded-xl p-4">
              <div class="text-xs text-zinc-400 mb-1">Subscriptions / Gift Event</div>
              <div class="text-2xl font-bold text-purple-300">{{ overview.gift_stats.avg_gift_batch ?? 'N/A' }}</div>
            </div>
          </div>
          <p class="text-xs text-zinc-400 mt-3">Top gifter excludes anonymous or unidentified senders; N/A when none can be ranked. Average batch is N/A when no gift events are recorded.</p>
        </div>
      </div>
    </div>

    <!-- TAB 2: Channel Interaction Lab (TA Feedback Extension + MongoDB Hybrid Analytics) -->
    <div v-else class="space-y-6">
      <!-- 1. Stream Tag Effectiveness -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div class="lg:col-span-5 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white mb-1">Tag Interaction Velocity</h2>
          <p class="text-xs text-zinc-400 mb-4">Average chat messages per hour by custom stream tag</p>
          <div class="h-60">
            <Bar :data="tagChartData" :options="baseChartOpts" />
          </div>
        </div>

        <div class="lg:col-span-7 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 overflow-x-auto">
          <h2 class="text-lg font-bold text-white mb-1">Tag & Category Performance Matrix</h2>
          <p class="text-xs text-zinc-400 mb-4">Multi-table join across stream + stream_tag + tag + event</p>
          <table class="w-full text-left text-sm">
            <thead>
              <tr class="text-xs text-zinc-400 border-b border-zinc-800">
                <th class="pb-2.5">Tag</th>
                <th class="pb-2.5">Streams</th>
                <th class="pb-2.5">Msgs / Hr</th>
                <th class="pb-2.5">Total Bits</th>
                <th class="pb-2.5">Subs Gained</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-zinc-800/60">
              <tr v-for="t in interactions.tag_effectiveness" :key="t.tag_name" class="text-zinc-200">
                <td class="py-3 font-semibold text-[#A970FF]">#{{ t.tag_name }}</td>
                <td class="py-3">{{ t.stream_count }}</td>
                <td class="py-3 font-mono">{{ t.msgs_per_hour.toLocaleString() }}</td>
                <td class="py-3 text-amber-300 font-mono">{{ t.bits_total.toLocaleString() }}</td>
                <td class="py-3 text-emerald-400 font-mono">+{{ t.subs_gained }}</td>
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
              <Flame class="w-5 h-5 text-amber-400" /> Stream Interaction Highlight Timeline
            </h2>
            <p class="text-xs text-zinc-400">15-minute time-bucketed chat & monetization spikes</p>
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
              <strong>{{ b.minute_label }}</strong> · {{ b.highlight_note }} ({{ b.cheers_bits }} bits)
            </div>
          </template>
        </div>
      </div>

      <!-- 3. Top Engaged Viewers + 4. MongoDB Behavior Insights -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div class="lg:col-span-7 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6">
          <h2 class="text-lg font-bold text-white flex items-center gap-2 mb-4">
            <Trophy class="w-5 h-5 text-amber-400" /> Top Engaged Viewers Leaderboard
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
                    {{ v.messages }} msgs · {{ v.replies_sent }} replies · {{ v.bits_cheered }} bits · {{ v.gifted_subs }} gifts
                  </div>
                </div>
              </div>
              <div class="text-right">
                <div class="text-lg font-bold text-emerald-400">{{ v.interaction_score }}</div>
                <div class="text-[10px] uppercase tracking-wider text-zinc-500">Score</div>
              </div>
            </div>
          </div>
        </div>

        <div class="lg:col-span-5 bg-[#1C1C24] border border-zinc-800/80 rounded-2xl p-6 space-y-5">
          <div>
            <h2 class="text-lg font-bold text-white flex items-center gap-2">
              <Database class="w-4 h-4 text-emerald-400" /> NoSQL Recall Behavior (MongoDB)
            </h2>
            <p class="text-xs text-zinc-400 mt-0.5">Aggregated from search_logs & thread_view_logs</p>
          </div>

          <div>
            <h3 class="text-xs uppercase tracking-wider text-zinc-400 mb-2">Trending Search Keywords</h3>
            <div class="flex flex-wrap gap-2">
              <span
                v-for="s in interactions.nosql_behavior.trending_searches"
                :key="s.keyword"
                class="px-3 py-1.5 rounded-xl bg-[#252530] border border-zinc-700/70 text-xs text-zinc-100"
              >
                "{{ s.keyword }}" <strong class="text-[#A970FF] ml-1">{{ s.search_count }}</strong>
              </span>
            </div>
          </div>

          <div>
            <h3 class="text-xs uppercase tracking-wider text-zinc-400 mb-2">Most Viewed Conversation Threads</h3>
            <div class="space-y-2">
              <div
                v-for="th in interactions.nosql_behavior.hot_threads"
                :key="th.root_event_id"
                class="p-3 rounded-xl bg-[#252530] border border-zinc-800 flex items-center justify-between gap-2"
              >
                <div class="min-w-0">
                  <div class="text-xs font-semibold text-[#A970FF]">{{ th.author_name }}</div>
                  <p class="text-xs text-zinc-200 truncate">{{ th.preview }}</p>
                </div>
                <span class="text-xs font-bold text-emerald-400 shrink-0">{{ th.view_count }} views</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <FollowerChangesDrawer :open="drawerOpen" :changes="followerChanges" @close="drawerOpen = false" />
  </div>
</template>
