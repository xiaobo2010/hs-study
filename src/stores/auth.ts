import { defineStore } from 'pinia'
import { authentikLogoutUrl, fetchSession, logoutSession } from '@/api/auth'
import { fetchTodayBundle, invalidateTodayBundle } from '@/api/today'
import {
  bumpCacheGeneration,
  captureCacheScope,
  clearLocalCache,
  dropCacheScope,
  getCacheScope,
  isCacheScopeCurrent,
  setCacheScope,
} from '@/lib/local-cache'
import { useMock } from '@/lib/mode'
import { clearEditorDraftStore } from '@/components/library/editorDrafts'
import { useThemeStore } from '@/stores/theme'
import { useUserStore } from '@/stores/user'
import { useStudyStore } from '@/stores/study'
import { useCoachStore } from '@/stores/coach'
import { finalizeLogout, SessionLifecycle } from '@/stores/sessionLifecycle'
import type { SessionUser } from '@/types/admin'

interface AuthStateLike {
  user: SessionUser | null
  loaded: boolean
  loading: boolean
}

const lifecycles = new WeakMap<object, SessionLifecycle>()

function resetAccountScopedState(): void {
  useUserStore().$reset()
  useCoachStore().resetAccountScoped()
  useStudyStore().$reset()
}

function applySessionState(
  store: AuthStateLike,
  next: SessionUser | null,
  previous: SessionUser | null,
): void {
  const changed = (previous?.id ?? null) !== (next?.id ?? null)
  const previousScope = getCacheScope()
  store.user = next
  store.loaded = true
  const scope = next ? `user:${next.id}` : 'anonymous'
  setCacheScope(scope)
  if (changed || next === null) invalidateTodayBundle()
  if (!changed) return

  resetAccountScopedState()
  if (!useMock && next !== null) {
    void useUserStore().loadProfile().catch(() => {})
    void useCoachStore().ensureLoaded().catch(() => {})
    const scopeToken = captureCacheScope()
    const expectedId = next.id
    void fetchTodayBundle()
      .then((bundle) => {
        if (!isCacheScopeCurrent(scopeToken)) return
        if (store.user?.id !== expectedId) return
        useStudyStore().setStreak(bundle.streak)
      })
      .catch(() => {})
  }
  if (previousScope !== 'anonymous' && previousScope !== scope) {
    void dropCacheScope(previousScope).catch(() => {})
  }
}

function lifecycleFor(store: AuthStateLike): SessionLifecycle {
  let lifecycle = lifecycles.get(store)
  if (lifecycle !== undefined) return lifecycle
  lifecycle = new SessionLifecycle({
    fetchSession,
    currentUser: () => store.user,
    setLoading: (loading) => {
      store.loading = loading
    },
    setLoaded: (loaded) => {
      store.loaded = loaded
    },
    applySession: (next, previous) => applySessionState(store, next, previous),
  })
  lifecycles.set(store, lifecycle)
  return lifecycle
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as SessionUser | null,
    loaded: false,
    loading: false,
    loggingOut: false,
  }),
  getters: {
    isOwner: (state): boolean => state.user !== null && state.user.role === 'owner',
  },
  actions: {
    async logout() {
      if (this.loggingOut) return
      this.loggingOut = true
      try {
        const lifecycle = lifecycleFor(this)
        await finalizeLogout({
          logoutRemote: logoutSession,
          invalidate: () => {
            lifecycle.invalidate()
            bumpCacheGeneration()
            setCacheScope('anonymous')
            this.user = null
            this.loaded = false
            invalidateTodayBundle()
            resetAccountScopedState()
          },
          pending: () => lifecycle.inflight,
          cleanup: async () => {
            try {
              await clearLocalCache()
            } finally {
              clearEditorDraftStore()
              setCacheScope('anonymous')
              useThemeStore().setAccountPreference(null)
            }
          },
          navigate: () => {
            window.location.assign(authentikLogoutUrl)
          },
        })
      } finally {
        this.loggingOut = false
      }
    },
    loadSession(force = false): Promise<void> {
      if (this.loggingOut) return Promise.resolve()
      return lifecycleFor(this).load(force)
    },
  },
})
