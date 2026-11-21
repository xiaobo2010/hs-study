import { defineStore } from 'pinia'
import { useMock } from '@/lib/mode'
import { completeTodayTask } from '@/api/today'
import { streak as mockStreak } from '@/mock/today'

const STORAGE_KEY = 'hs-study-progress'

function load(): string[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as string[]) : []
  } catch {
    return []
  }
}

export const useStudyStore = defineStore('study', {
  state: () => ({
    // mock 模式保留演示值；真实模式 streak 由 today bundle 驱动（AppLayout/TodayView 写入）
    streak: useMock ? mockStreak : 0,
    // 真实模式完成态仅存会话内存（权威来源是服务端）；mock 模式沿用 localStorage
    completed: useMock ? load() : ([] as string[]),
  }),
  actions: {
    async toggleTask(id: string) {
      if (useMock) {
        const idx = this.completed.indexOf(id)
        if (idx >= 0) {
          this.completed.splice(idx, 1)
        } else {
          this.completed.push(id)
        }
        localStorage.setItem(STORAGE_KEY, JSON.stringify(this.completed))
        return
      }
      // 真实模式：完成状态由服务端权威维护；后端无「取消完成」端点，已完成不再变更
      if (this.completed.includes(id)) return
      await completeTodayTask(id)
      if (!this.completed.includes(id)) this.completed.push(id)
    },
    isDone(id: string) {
      return this.completed.includes(id)
    },
    setStreak(value: number) {
      this.streak = value
    },
  },
})
