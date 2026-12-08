import { ref, computed, watch } from 'vue'
import en from '../i18n/en.js'
import zhTW from '../i18n/zhTW.js'

const STORAGE_KEY = 'tw_locale'
const VALID_LOCALES = new Set(['en', 'zh-TW'])
const MESSAGES = {
  en,
  'zh-TW': zhTW,
}

function readInitialLocale() {
  if (typeof localStorage === 'undefined') return 'en'
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return VALID_LOCALES.has(saved) ? saved : 'en'
  } catch {
    return 'en'
  }
}

const locale = ref(readInitialLocale())

watch(
  locale,
  (next) => {
    if (typeof document !== 'undefined' && document.documentElement) {
      document.documentElement.lang = next
    }
  },
  { immediate: true },
)

function lookup(dict, key) {
  if (!dict || typeof key !== 'string') return undefined
  const parts = key.split('.')
  let cur = dict
  for (const part of parts) {
    if (cur == null || typeof cur !== 'object' || !(part in cur)) {
      return undefined
    }
    cur = cur[part]
  }
  return typeof cur === 'string' ? cur : undefined
}

function interpolate(template, params) {
  if (!params || typeof params !== 'object') return template
  return template.replace(/\{(\w+)\}/g, (match, name) =>
    Object.prototype.hasOwnProperty.call(params, name) && params[name] !== undefined && params[name] !== null
      ? String(params[name])
      : match,
  )
}

function setLocale(next) {
  const normalized = VALID_LOCALES.has(next) ? next : 'en'
  locale.value = normalized
  if (typeof localStorage !== 'undefined') {
    try {
      localStorage.setItem(STORAGE_KEY, normalized)
    } catch {
      // Ignore storage quota or privacy-mode errors
    }
  }
}

function toggleLocale() {
  setLocale(locale.value === 'zh-TW' ? 'en' : 'zh-TW')
}

function t(key, params = {}) {
  const currentDict = MESSAGES[locale.value] || en
  const raw = lookup(currentDict, key) ?? lookup(en, key)
  if (raw === undefined) return key
  return interpolate(raw, params)
}

const isZh = computed(() => locale.value === 'zh-TW')

export function useI18n() {
  return {
    locale,
    isZh,
    setLocale,
    toggleLocale,
    t,
  }
}
