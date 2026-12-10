<script setup>
import { computed, ref, watch } from 'vue'
import { useSession } from '../composables/useSession'
import { useI18n } from '../composables/useI18n'
import { api } from '../api'
import {
  LayoutDashboard,
  MessageSquare,
  Sparkles,
  Bookmark,
  Hash,
  BarChart3,
  Radio,
  RefreshCw,
  LogOut,
  Shield,
  ShieldCheck,
  ShieldOff,
  Unlink,
  Globe,
  FlaskConical,
  Zap,
} from 'lucide-vue-next'

const {
  state,
  activeBroadcaster,
  isBroadcasterAuthorized,
  isAdmin,
  isPageAllowed,
  resolveRoleForAuth,
  setAuth,
  setRole,
  navigate,
  notify,
  triggerRefresh,
  toggleMockDrawer,
} = useSession()

const { isZh, toggleLocale, t } = useI18n()

const authBusy = ref(false)
const eventsubBusy = ref(false)
const avatarLoadError = ref(false)

watch(
  () => state.authUser?.profile_image_url,
  () => {
    avatarLoadError.value = false
  },
)

const navItems = [
  { id: 'admin', labelKey: 'nav.admin', icon: Shield },
  { id: 'dashboard', labelKey: 'nav.dashboard', icon: LayoutDashboard },
  { id: 'messages', labelKey: 'nav.messages', icon: MessageSquare },
  { id: 'events', labelKey: 'nav.events', icon: Sparkles },
  { id: 'collections', labelKey: 'nav.collections', icon: Bookmark },
  { id: 'keywords', labelKey: 'nav.keywords', icon: Hash },
  { id: 'analytics', labelKey: 'nav.analytics', icon: BarChart3 },
  { id: 'streams', labelKey: 'nav.streams', icon: Radio },
]

const effectiveRole = computed(() =>
  resolveRoleForAuth(state.role, state.authenticated, isBroadcasterAuthorized.value, isAdmin.value),
)

const visibleNavItems = computed(() =>
  navItems.filter((item) => {
    if (effectiveRole.value === 'admin' && item.id !== 'admin' && !state.broadcasterId) {
      return false
    }
    return isPageAllowed(
      effectiveRole.value,
      item.id,
      state.authenticated,
      isBroadcasterAuthorized.value,
      isAdmin.value,
    )
  }),
)

const userInitial = computed(() => {
  const label = state.authUser?.user_name || state.authUser?.user_login || 'T'
  return label.trim().charAt(0).toUpperCase() || 'T'
})

async function handleMockAdminLogin() {
  if (authBusy.value) return
  authBusy.value = true
  try {
    const authData = await api.loginMockAdmin()
    setAuth(authData, { switchToAdmin: true })
    const name = authData.user?.user_name || authData.user?.user_login || 'Admin'
    notify(t('sidebar.toast.mockAdminWelcome', { name }), 'success')
  } catch (err) {
    notify(err.message || t('sidebar.toast.loginFailed'), 'error')
  } finally {
    authBusy.value = false
  }
}

async function handleTwitchLogin() {
  if (authBusy.value) return
  if (api.mode === 'mock') {
    authBusy.value = true
    try {
      const authData = await api.loginMockTwitch()
      const isBc = Boolean(authData.user?.is_broadcaster)
      setAuth(authData, { switchToBroadcaster: isBc })
      const name = authData.user?.user_name || authData.user?.user_login || t('sidebar.twitchUser')
      if (isBc) {
        notify(t('sidebar.toast.welcomeBroadcaster', { name }), 'success')
      } else {
        notify(t('sidebar.toast.welcomeUser', { name }), 'success')
      }
    } catch (err) {
      notify(err.message || t('sidebar.toast.loginFailed'), 'error')
    } finally {
      authBusy.value = false
    }
    return
  }
  window.location.href = api.getTwitchLoginUrl()
}

async function handleAuthorizeBroadcaster() {
  if (authBusy.value) return
  if (api.mode === 'mock') {
    authBusy.value = true
    try {
      const authData = await api.authorizeMockBroadcaster()
      setAuth(authData, { switchToBroadcaster: true })
      const name = authData.user?.user_name || authData.user?.user_login || t('common.broadcaster')
      notify(t('sidebar.toast.broadcasterAuthSuccess', { name }), 'success')
    } catch (err) {
      notify(err.message || t('sidebar.toast.broadcasterAuthFailed'), 'error')
    } finally {
      authBusy.value = false
    }
    return
  }
  window.location.href = api.getBroadcasterAuthorizeUrl()
}

async function handleRevokeBroadcaster() {
  if (authBusy.value || eventsubBusy.value) return
  authBusy.value = true
  try {
    const res = await api.revokeBroadcaster()
    setAuth(res)
    notify(t('sidebar.toast.broadcasterRevoked'), 'info')
  } catch (err) {
    notify(err.message || t('sidebar.toast.broadcasterRevokeFailed'), 'error')
  } finally {
    authBusy.value = false
  }
}

async function handleRevokeAll() {
  if (authBusy.value || eventsubBusy.value) return
  authBusy.value = true
  try {
    const res = await api.revokeAllAuth()
    setAuth(res)
    notify(t('sidebar.toast.revokeAllSuccess'), 'info')
  } catch (err) {
    notify(err.message || t('sidebar.toast.revokeAllFailed'), 'error')
  } finally {
    authBusy.value = false
  }
}

async function handleSyncEventSub() {
  if (eventsubBusy.value || authBusy.value) return
  eventsubBusy.value = true
  try {
    const res = await api.syncEventSub()
    const status = res?.status || ''
    state.eventsubStatus = status
    const activeCount = (res?.subscribed?.length || 0) + (res?.already_subscribed?.length || 0)
    const topicLabel = activeCount === 1 ? t('sidebar.toast.topicSingular') : t('sidebar.toast.topicPlural')

    if (status === 'skipped_non_https') {
      notify(t('sidebar.toast.eventsubSkipped'), 'info')
    } else if (status === 'partial') {
      const errCount = res?.errors?.length || 0
      notify(
        t('sidebar.toast.eventsubPartial', { active: activeCount, topic: topicLabel, failed: errCount }),
        'info',
      )
    } else if (status === 'failed') {
      notify(res?.errors?.[0] || t('sidebar.toast.eventsubFailed'), 'error')
    } else {
      notify(t('sidebar.toast.eventsubSuccess', { active: activeCount, topic: topicLabel }), 'success')
    }
  } catch (err) {
    state.eventsubStatus = 'failed'
    notify(err.message || t('sidebar.toast.eventsubFailed'), 'error')
  } finally {
    eventsubBusy.value = false
  }
}

async function handleLogout() {
  if (authBusy.value) return
  authBusy.value = true
  try {
    await api.logout()
  } catch {
    // Clear client auth state even if server session cookie already expired
  } finally {
    setAuth({
      authenticated: false,
      user: null,
      twitch_configured: state.twitchConfigured,
      mock_mode: state.mockMode,
      dev_login_enabled: state.devLoginEnabled,
    })
    authBusy.value = false
    notify(t('sidebar.toast.loggedOut'), 'info')
  }
}
</script>

<template>
  <aside class="w-72 shrink-0 bg-[#13131A] border-r border-zinc-800/80 flex flex-col justify-between min-h-screen select-none">
    <div>
      <!-- Brand Header -->
      <div class="px-4 pt-7 pb-5 flex items-center justify-between gap-2">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#9146FF] flex items-center justify-center font-black text-white shadow-lg shadow-purple-600/25 shrink-0">
            W
          </div>
          <span class="text-lg font-bold tracking-tight text-white whitespace-nowrap">Twitch Witch</span>
        </div>
        <button
          type="button"
          :title="t('common.switchLanguage')"
          :aria-label="t('common.switchLanguage')"
          class="px-2.5 py-1 rounded-lg bg-[#1B1B24] hover:bg-[#252530] border border-zinc-700/80 hover:border-[#9146FF]/70 text-xs font-semibold text-zinc-200 hover:text-white transition cursor-pointer flex items-center gap-1.5 shrink-0"
          @click="toggleLocale"
        >
          <Globe class="w-3.5 h-3.5 text-[#A970FF]" />
          <span>{{ isZh ? 'EN' : '中文' }}</span>
        </button>
      </div>

      <!-- Read-Only Identity Status & Broadcaster Role Switcher -->
      <div class="mx-4 mb-5 p-3 rounded-xl bg-[#1B1B24] border border-zinc-800/80 space-y-2.5">
        <template v-if="!state.authenticated">
          <div class="text-[11px] uppercase tracking-wider text-zinc-400 font-semibold">
            {{ t('sidebar.guestModeTitle') }}
          </div>
          <p class="text-[11px] leading-snug text-zinc-500">
            {{ t('sidebar.guestModeDesc') }}
          </p>
        </template>

        <template v-else-if="!isBroadcasterAuthorized && !isAdmin">
          <div class="space-y-1">
            <div class="text-[11px] uppercase tracking-wider text-zinc-400">{{ t('sidebar.signedInAs') }}</div>
            <div class="text-xs font-semibold text-zinc-100 truncate">
              @{{ state.authUser?.user_login || state.authUser?.user_id }}
            </div>
          </div>
          <p class="text-[11px] leading-snug text-zinc-500">
            {{ t('sidebar.userModeDesc') }}
          </p>
        </template>

        <template v-else>
          <div class="flex rounded-lg bg-[#111116] p-1 text-xs font-medium gap-1">
            <button
              v-if="isAdmin"
              type="button"
              class="flex-auto px-2 py-1.5 rounded-md transition cursor-pointer whitespace-nowrap"
              :class="effectiveRole === 'admin' ? 'bg-amber-500 text-zinc-950 font-semibold shadow' : 'text-zinc-400 hover:text-zinc-200'"
              @click="setRole('admin')"
            >
              {{ t('sidebar.roleAdmin') }}
            </button>
            <button
              v-if="isBroadcasterAuthorized"
              type="button"
              class="flex-auto px-2 py-1.5 rounded-md transition cursor-pointer whitespace-nowrap"
              :class="effectiveRole === 'broadcaster' ? 'bg-[#9146FF] text-white shadow' : 'text-zinc-400 hover:text-zinc-200'"
              @click="setRole('broadcaster')"
            >
              {{ t('sidebar.roleBroadcaster') }}
            </button>
            <button
              type="button"
              class="flex-auto px-2 py-1.5 rounded-md transition cursor-pointer whitespace-nowrap"
              :class="effectiveRole === 'viewer' ? 'bg-[#9146FF] text-white shadow' : 'text-zinc-400 hover:text-zinc-200'"
              @click="setRole('viewer')"
            >
              {{ isAdmin && isBroadcasterAuthorized ? t('sidebar.roleViewer') : t('sidebar.roleViewerUser') }}
            </button>
          </div>

          <div class="text-xs text-zinc-300 truncate">
            <template v-if="effectiveRole === 'admin'">
              <span class="text-amber-300/90">
                {{ state.broadcasterId ? t('sidebar.inspectingLabel') : t('sidebar.siteAdminLabel') }}
              </span>
              <span class="font-semibold text-white ml-1">
                {{ state.broadcasterId
                  ? (activeBroadcaster?.user_name || activeBroadcaster?.user_login || state.broadcasterId)
                  : (state.authUser?.user_name || state.authUser?.user_login) }}
              </span>
            </template>
            <template v-else>
              <span class="text-zinc-400">
                {{ effectiveRole === 'broadcaster' ? t('sidebar.yourChannelLabel') : t('sidebar.yourAccountLabel') }}
              </span>
              <span class="font-semibold text-white ml-1">
                {{ state.authUser?.user_name || state.authUser?.user_login }}
              </span>
            </template>
          </div>
        </template>
      </div>

      <!-- Primary Navigation (auth & role-scoped) -->
      <nav class="px-3 space-y-1">
        <button
          v-for="item in visibleNavItems"
          :key="item.id"
          type="button"
          class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition cursor-pointer"
          :class="
            state.currentPage === item.id
              ? 'bg-[#2C2541] text-white border border-purple-500/30'
              : 'text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800/40'
          "
          @click="navigate(item.id)"
        >
          <component :is="item.icon" class="w-4 h-4 shrink-0" :class="state.currentPage === item.id ? 'text-[#A970FF]' : ''" />
          <span>{{ t(item.labelKey) }}</span>
        </button>
      </nav>
    </div>

    <!-- Twitch Auth & Multi-Tab Sync Footer -->
    <div class="p-4 border-t border-zinc-800/80 space-y-2.5">
      <div class="flex items-center justify-between text-[11px] text-zinc-500">
        <span>{{ t('sidebar.dataSync') }}</span>
        <button
          type="button"
          :title="t('sidebar.syncTitle')"
          class="text-zinc-400 hover:text-white transition flex items-center gap-1 cursor-pointer"
          @click="triggerRefresh()"
        >
          <RefreshCw class="w-3 h-3" /> {{ t('sidebar.sync') }}
        </button>
      </div>

      <!-- Mock Event Simulator Trigger (visible whenever backend runs in mock mode) -->
      <button
        v-if="state.mockMode"
        type="button"
        class="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/35 text-xs font-semibold text-emerald-200 hover:text-white transition cursor-pointer"
        @click="toggleMockDrawer()"
      >
        <span class="flex items-center gap-2 min-w-0">
          <FlaskConical class="w-3.5 h-3.5 text-emerald-400 shrink-0" />
          <span class="truncate">{{ t('sidebar.mockSimulatorBtn') }}</span>
        </span>
        <span class="px-1.5 py-0.5 rounded bg-emerald-500/25 border border-emerald-400/40 text-[10px] font-bold tracking-wider uppercase text-emerald-300 shrink-0">
          {{ t('sidebar.mockModeBadge') }}
        </span>
      </button>

      <!-- Tier 1 (Guest): Mock Admin One-Click Login &/or Login with Twitch -->
      <div v-if="!state.authenticated" class="space-y-2">
        <template v-if="state.devLoginEnabled">
          <button
            type="button"
            :disabled="authBusy"
            class="w-full flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 disabled:opacity-60 text-zinc-950 text-sm font-bold shadow-lg shadow-amber-500/20 transition cursor-pointer"
            @click="handleMockAdminLogin"
          >
            <Zap class="w-4 h-4 shrink-0" />
            <span>{{ t('sidebar.mockAdminLogin') }}</span>
          </button>
          <p class="text-[11px] leading-snug text-zinc-400 text-center px-1">
            {{ t('sidebar.mockAdminLoginHint') }}
          </p>
        </template>

        <button
          v-if="!state.devLoginEnabled || state.twitchConfigured"
          type="button"
          :disabled="authBusy"
          :class="
            state.devLoginEnabled
              ? 'w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-[#1B1B24] hover:bg-[#252530] disabled:opacity-60 border border-zinc-700/80 text-zinc-200 hover:text-white text-xs font-semibold transition cursor-pointer'
              : 'w-full flex items-center justify-center gap-2.5 px-3.5 py-2.5 rounded-lg bg-[#9146FF] hover:bg-[#772CE8] disabled:opacity-60 text-white text-sm font-semibold shadow-lg shadow-purple-600/20 transition cursor-pointer'
          "
          @click="handleTwitchLogin"
        >
          <svg class="w-4 h-4 shrink-0 fill-current" viewBox="0 0 24 28" aria-hidden="true">
            <path d="M2.149 0L0 4.656v19.442h6.749V28l4.656-3.902h3.724L24 15.226V0H2.149zm19.609 14.3l-3.725 3.724h-4.656l-3.902 3.902v-3.902H4.39V2.241h17.368V14.3zM17.28 6.55h-2.24v6.72h2.24V6.55zm-6.16 0H8.88v6.72h2.24V6.55z" />
          </svg>
          <span>{{ t('sidebar.loginWithTwitch') }}</span>
        </button>
      </div>

      <!-- Tier 2 (Twitch User) & Tier 3 (Broadcaster Authorized) -->
      <div
        v-else
        class="p-2.5 rounded-xl bg-[#1B1B24] border border-zinc-800/90 space-y-2.5"
      >
        <div class="flex items-center gap-2.5 min-w-0">
          <img
            v-if="state.authUser?.profile_image_url && !avatarLoadError"
            :src="state.authUser.profile_image_url"
            :alt="state.authUser.user_name || t('sidebar.twitchAvatarAlt')"
            class="w-9 h-9 rounded-full object-cover border border-purple-500/40 shrink-0"
            @error="avatarLoadError = true"
          />
          <div
            v-else
            class="w-9 h-9 rounded-full bg-[#9146FF] flex items-center justify-center text-sm font-bold text-white shrink-0"
          >
            {{ userInitial }}
          </div>

          <div class="min-w-0 flex-1">
            <div class="text-xs font-semibold text-white truncate">
              {{ state.authUser?.user_name || t('sidebar.twitchUser') }}
            </div>
            <div class="text-[11px] text-zinc-400 truncate">
              @{{ state.authUser?.user_login || state.authUser?.user_id }}
            </div>
            <div
              v-if="isBroadcasterAuthorized"
              class="mt-0.5 flex items-center gap-1.5 text-[10px] text-emerald-400 font-medium"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-emerald-400 inline-block"></span>
              <span>{{ t('sidebar.broadcasterAuthorized') }}</span>
            </div>
            <div
              v-else
              class="mt-0.5 flex items-center gap-1.5 text-[10px] text-purple-300 font-medium"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-purple-400 inline-block"></span>
              <span>{{ t('sidebar.twitchUser') }}</span>
            </div>
          </div>
        </div>

        <div class="space-y-1.5">
          <!-- Tier 2: Upgrade to Broadcaster -->
          <button
            v-if="!isBroadcasterAuthorized"
            type="button"
            :disabled="authBusy"
            class="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#9146FF] hover:bg-[#772CE8] disabled:opacity-60 text-xs font-semibold text-white shadow-sm shadow-purple-600/20 transition cursor-pointer"
            @click="handleAuthorizeBroadcaster"
          >
            <ShieldCheck class="w-3.5 h-3.5" />
            <span>{{ t('sidebar.authorizeBroadcaster') }}</span>
          </button>

          <!-- Tier 3: EventSub Sync & Revoke Broadcaster -->
          <template v-else>
            <button
              type="button"
              :disabled="eventsubBusy || authBusy"
              class="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#2C2541] hover:bg-[#372E52] disabled:opacity-60 border border-purple-500/30 text-xs font-medium text-purple-100 hover:text-white transition cursor-pointer"
              @click="handleSyncEventSub"
            >
              <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': eventsubBusy }" />
              <span>{{ eventsubBusy ? t('sidebar.syncingEventSub') : t('sidebar.syncEventSub') }}</span>
            </button>

            <button
              type="button"
              :disabled="authBusy || eventsubBusy"
              class="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-rose-950/40 hover:bg-rose-900/50 disabled:opacity-60 border border-rose-500/30 text-xs font-medium text-rose-200 hover:text-white transition cursor-pointer"
              @click="handleRevokeBroadcaster"
            >
              <ShieldOff class="w-3.5 h-3.5" />
              <span>{{ t('sidebar.revokeBroadcaster') }}</span>
            </button>
          </template>

          <button
            type="button"
            :disabled="authBusy || eventsubBusy"
            class="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-rose-950/30 hover:bg-rose-900/50 disabled:opacity-60 border border-rose-500/25 text-xs font-medium text-rose-300 hover:text-white transition cursor-pointer"
            @click="handleRevokeAll"
          >
            <Unlink class="w-3.5 h-3.5" />
            <span>{{ t('sidebar.revokeAll') }}</span>
          </button>

          <button
            type="button"
            :disabled="authBusy"
            class="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-800/80 hover:bg-zinc-700/90 disabled:opacity-60 border border-zinc-700/70 text-xs font-medium text-zinc-200 hover:text-white transition cursor-pointer"
            @click="handleLogout"
          >
            <LogOut class="w-3.5 h-3.5" />
            <span>{{ t('sidebar.logout') }}</span>
          </button>

          <a
            :href="state.twitchConnectionsUrl || 'https://www.twitch.tv/settings/connections'"
            target="_blank"
            rel="noopener noreferrer"
            class="block text-center text-[11px] text-zinc-400 hover:text-purple-300 transition pt-0.5"
          >
            {{ t('sidebar.manageOnTwitch') }}
          </a>
        </div>
      </div>
    </div>
  </aside>
</template>
