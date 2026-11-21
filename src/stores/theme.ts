import { computed, onScopeDispose, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import {
  THEME_STORAGE_KEY,
  msUntilThemeBoundary,
  parseThemePreference,
  readDeviceTheme,
  resolveTheme,
  type ResolvedTheme,
  type ThemePreference,
} from '@/lib/theme'

export const useThemeStore = defineStore('theme', () => {
  const devicePreference = ref(readDeviceTheme())
  const accountPreference = ref<ThemePreference | null>(null)
  const preference = computed(() => devicePreference.value ?? accountPreference.value ?? 'auto')
  const resolved = ref<ResolvedTheme>(resolveTheme(preference.value, new Date()))
  let timer: number | undefined

  function refresh() {
    window.clearTimeout(timer)
    const now = new Date()
    resolved.value = resolveTheme(preference.value, now)
    document.documentElement.dataset.theme = resolved.value
    if (preference.value === 'auto') {
      timer = window.setTimeout(refresh, msUntilThemeBoundary(now))
    }
  }

  function setPreference(value: ThemePreference) {
    devicePreference.value = value
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, value)
    } catch {}
  }

  function setAccountPreference(value: unknown) {
    accountPreference.value = parseThemePreference(value)
  }

  function syncDevicePreference(event: StorageEvent) {
    if (event.key === THEME_STORAGE_KEY || event.key === null) {
      devicePreference.value = readDeviceTheme()
    }
  }

  watch(preference, refresh, { immediate: true, flush: 'sync' })
  window.addEventListener('focus', refresh)
  window.addEventListener('storage', syncDevicePreference)
  document.addEventListener('visibilitychange', refresh)

  onScopeDispose(() => {
    window.clearTimeout(timer)
    window.removeEventListener('focus', refresh)
    window.removeEventListener('storage', syncDevicePreference)
    document.removeEventListener('visibilitychange', refresh)
  })

  return { preference, resolved, setPreference, setAccountPreference }
})
