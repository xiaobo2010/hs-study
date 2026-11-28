import { defineStore } from 'pinia'
import { useMock } from '@/lib/mode'
import { fetchProfile, updateProfile, type ProfilePayload, type ProfileUpdateInput } from '@/api/profile'
import { cacheScopeStatus, captureCacheScope, type CacheScopeToken } from '@/lib/local-cache'

export interface ProfileConfig {
  nickname: string
  avatarUrl: string
  grade: string
  province: string
  textbook: string
  dailyMinutes: number
}

export const PROFILE_NOT_LOADED_MESSAGE = '当前账号的档案尚未加载，无法保存'

export class ProfileNotLoadedError extends Error {
  readonly code = 'profile_not_loaded'

  constructor() {
    super(PROFILE_NOT_LOADED_MESSAGE)
    this.name = 'ProfileNotLoadedError'
  }
}

const STORAGE_KEY = 'hs-study-profile'
const pendingLoads = new WeakMap<
  object,
  { token: CacheScopeToken; profileRef: ProfileConfig; promise: Promise<void> }
>()

function defaultProfile(): ProfileConfig {
  return { nickname: '', avatarUrl: '', grade: '', province: '', textbook: '', dailyMinutes: 45 }
}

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
    dailyMinutes: typeof p.dailyMinutes === 'number' && Number.isFinite(p.dailyMinutes) ? p.dailyMinutes : 45,
  }
}

function computeComplete(p: ProfilePayload): boolean {
  return Boolean(p.grade)
}

function sameToken(a: CacheScopeToken, b: CacheScopeToken): boolean {
  return a.scope === b.scope && a.generation === b.generation
}

function profileDiff(profile: ProfileConfig, server: ProfilePayload): ProfileUpdateInput {
  const saved = fromServer(server)
  const patch: ProfileUpdateInput = {}
  if (profile.nickname !== saved.nickname) patch.nickname = profile.nickname
  if (profile.avatarUrl !== saved.avatarUrl) patch.avatarUrl = profile.avatarUrl
  if (profile.grade !== saved.grade) patch.grade = profile.grade
  if (profile.province !== saved.province) patch.province = profile.province
  if (profile.textbook !== saved.textbook) patch.textbook = profile.textbook
  if (profile.dailyMinutes !== saved.dailyMinutes) patch.dailyMinutes = profile.dailyMinutes
  return patch
}

function identityChangedError(): DOMException {
  return new DOMException('账号已切换，已丢弃过期档案响应', 'AbortError')
}

export const useUserStore = defineStore('user', {
  state: () => ({
    // mock 模式沿用 localStorage；真实模式初始为空，等 GET /profile 回填
    profile: useMock ? load() : defaultProfile(),
    serverProfile: null as ProfilePayload | null,
    profileComplete: useMock,
    profileLoaded: useMock,
    profileIdentity: null as CacheScopeToken | null,
    loadingProfile: false,
  }),
  getters: {
    gradeSummary(state): string {
      return state.profile.grade
    },
  },
  actions: {
    async loadProfile(): Promise<void> {
      if (useMock) return
      const token = captureCacheScope()
      const pending = pendingLoads.get(this)
      if (pending && pending.profileRef === this.profile && sameToken(pending.token, token)) return pending.promise

      const serverAtStart = this.serverProfile
      const profileAtStart = this.profile
      const draftAtStart = { ...profileAtStart }
      const lastSaved = serverAtStart ? fromServer(serverAtStart) : draftAtStart
      this.loadingProfile = true
      const request = fetchProfile()
        .then((p) => {
          const status = cacheScopeStatus(token)
          if (status === 'promoted') return this.loadProfile()
          if (status === 'stale') return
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
            province: keepEdit('province'),
            textbook: keepEdit('textbook'),
            dailyMinutes: keepEdit('dailyMinutes'),
          }
          this.profileComplete = computeComplete(p)
          this.profileLoaded = true
          this.profileIdentity = { ...token }
        })
        .finally(() => {
          const current = pendingLoads.get(this)
          if (!current || current.promise !== request) return
          pendingLoads.delete(this)
          this.loadingProfile = false
        })
      pendingLoads.set(this, { token, profileRef: profileAtStart, promise: request })
      return request
    },
    async saveProfile(): Promise<void> {
      if (useMock) {
        this.persist()
        return
      }
      const token = captureCacheScope()
      if (
        this.profileLoaded &&
        this.serverProfile &&
        this.profileIdentity?.scope === 'anonymous' &&
        token.scope !== 'anonymous'
      ) {
        await this.loadProfile()
      }
      const current = captureCacheScope()
      if (
        !this.profileLoaded ||
        !this.serverProfile ||
        !this.profileIdentity ||
        this.loadingProfile ||
        !sameToken(this.profileIdentity, current)
      ) {
        throw new ProfileNotLoadedError()
      }
      const patch = profileDiff(this.profile, this.serverProfile)
      if (Object.keys(patch).length === 0) return
      const p = await updateProfile(patch)
      if (cacheScopeStatus(current) !== 'current') throw identityChangedError()
      this.serverProfile = p
      this.profile = fromServer(p)
      this.profileComplete = computeComplete(p)
    },
    resetProfile(): void {
      if (useMock) return
      this.profile = defaultProfile()
      this.serverProfile = null
      this.profileComplete = false
      this.profileLoaded = false
      this.profileIdentity = null
      this.loadingProfile = false
      pendingLoads.delete(this)
    },
    persist() {
      // 仅 mock 模式使用（saveProfile 内部已分流）
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.profile))
    },
  },
})
