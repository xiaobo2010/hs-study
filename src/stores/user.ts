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

// 服务端 grade/province/textbook 可为 null，下拉控件需要字符串，以空串承接（不伪造缺省值）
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
  // 后端无 profileComplete 字段，前端按必填档案字段是否齐全计算
  return Boolean(p.grade && p.province && p.textbook)
}

export const useUserStore = defineStore('user', {
  state: () => ({
    // mock 模式沿用 localStorage；真实模式初始为空，等 GET /profile 回填
    profile: useMock ? load() : ({ nickname: '', avatarUrl: '', grade: '', province: '', textbook: '', dailyMinutes: 45 } as ProfileConfig),
    serverProfile: null as ProfilePayload | null,
    profileComplete: useMock,
  }),
  getters: {
    // 档案摘要「年级 · 省份」，缺失字段不拼接、不伪造
    gradeSummary(state): string {
      return [state.profile.grade, state.profile.province].filter(Boolean).join(' · ')
    },
  },
  actions: {
    async loadProfile(): Promise<void> {
      if (useMock) return
      const p = await fetchProfile()
      this.serverProfile = p
      this.profile = fromServer(p)
      this.profileComplete = computeComplete(p)
    },
    async saveProfile(): Promise<void> {
      if (useMock) {
        this.persist()
        return
      }
      const p = await updateProfile({ ...this.profile })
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
