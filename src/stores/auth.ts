import { defineStore } from 'pinia'
import { authentikLogoutUrl, fetchSession, logoutSession } from '@/api/auth'
import { useThemeStore } from '@/stores/theme'
import type { SessionUser } from '@/types/admin'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as SessionUser | null,
    loaded: false,
    loading: false,
    loggingOut: false,
    pending: null as Promise<void> | null,
  }),
  getters: {
    isOwner: (state): boolean => state.user !== null && state.user.role === 'owner',
  },
  actions: {
    async logout() {
      if (this.loggingOut) return
      this.loggingOut = true
      try {
        await logoutSession()
        await this.pending?.catch(() => {})
        this.user = null
        this.loaded = false
        useThemeStore().setAccountPreference(null)
        window.location.assign(authentikLogoutUrl)
      } finally {
        this.loggingOut = false
      }
    },
    loadSession(force = false): Promise<void> {
      if (this.pending !== null) return this.pending
      if (this.loaded && !force) return Promise.resolve()
      const pending = this.loadOnce()
      this.pending = pending
      return pending
    },
    async loadOnce(): Promise<void> {
      this.loading = true
      try {
        this.user = await fetchSession()
        this.loaded = true
      } finally {
        this.loading = false
        this.pending = null
      }
    },
  },
})
