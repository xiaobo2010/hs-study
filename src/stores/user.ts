import { defineStore } from 'pinia'
import { useMock } from '@/lib/mode'
import { fetchProfile, updateProfile, type ProfilePayload } from '@/api/profile'

export interface ProfileConfig {
  nickname: string
  avatarUrl: string
  grade: string
  province: string
  textbook: string
  dailyMinutes: number
}

const STORAGE_KEY = 'hs-study-profile'
const pendingLoads = new WeakMap<object, Promise<void>>()

function load(): ProfileConfig {
  const fallback: ProfileConfig = { nickname: '', avatarUrl: '', grade: '高二', province: '江苏', textbook: '人教版', dailyMinutes: 45 }
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return fallback
    return { ...fallback, ...(JSON.parse(raw) as Partial<ProfileConfig>) }
  } catch {
    return fallback
  }
}

function fromServer(p: ProfilePayload): ProfileConfig {
  return {
    nickname: p.nickname ?? '',
    avatarUrl: p.avatarUrl ?? '',
    grade: p.grade ?? '',
    province: p.province ?? '',
    textbook: p.textbook ?? '',
    dailyMinutes: p.dailyMinutes,
  }
}

function computeComplete(p: ProfilePayload): boolean {
  return Boolean(p.grade)
}

export const useUserStore = defineStore('user', {
  state: () => ({
    // mock 模式沿用 localStorage；真实模式初始为空，等 GET /profile 回填
    profile: useMock ? load() : ({ nickname: '', avatarUrl: '', grade: '', province: '', textbook: '', dailyMinutes: 45 } as ProfileConfig),
    serverProfile: null as ProfilePayload | null,
    profileComplete: useMock,
  }),
  getters: {
    gradeSummary(state): string {
      return state.profile.grade
    },
  },
  actions: {
    async loadProfile(): Promise<void> {
      if (useMock) return
      const pending = pendingLoads.get(this)
      if (pending) return pending

      const serverAtStart = this.serverProfile
      const profileAtStart = this.profile
      const draftAtStart = { ...profileAtStart }
      const lastSaved = serverAtStart ? fromServer(serverAtStart) : draftAtStart
      const request = fetchProfile().then((p) => {
        if (this.serverProfile !== serverAtStart || this.profile !== profileAtStart) return

        const next = fromServer(p)
        const keepEdit = <K extends keyof ProfileConfig>(field: K): ProfileConfig[K] => {
          const value = profileAtStart[field]
          return value !== draftAtStart[field] || value !== lastSaved[field] ? value : next[field]
        }
        this.serverProfile = p
        this.profile = {
          ...next,
          nickname: keepEdit('nickname'),
          avatarUrl: keepEdit('avatarUrl'),
          grade: keepEdit('grade'),
          dailyMinutes: keepEdit('dailyMinutes'),
        }
        this.profileComplete = computeComplete(p)
      }).finally(() => {
        pendingLoads.delete(this)
      })
      pendingLoads.set(this, request)
      return request
    },
    async saveProfile(): Promise<void> {
      if (useMock) {
        this.persist()
        return
      }
      const { nickname, avatarUrl, grade, dailyMinutes } = this.profile
      const p = await updateProfile({ nickname, avatarUrl, grade, dailyMinutes })
      this.serverProfile = p
      this.profile = fromServer(p)
      this.profileComplete = computeComplete(p)
    },
    persist() {
      // 仅 mock 模式使用（saveProfile 内部已分流）
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.profile))
    },
  },
})
