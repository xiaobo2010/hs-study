import { delay, requestJson, requestJsonCached } from './client'
import { useMock } from '@/lib/mode'
import { createRequestCache } from '@/lib/request-cache'
import { dropLocalCache } from '@/lib/local-cache'
import { streak, streakRecent, todayActivity, todayTasks } from '@/mock/today'
import type { LearningActivity, SubjectKey, TodayTask } from '@/mock/types'

export interface TodayBundle {
  tasks: TodayTask[]
  activity: LearningActivity
  streak: number
  recentDays: boolean[]
  generatedAt: string
}

interface TodayTaskWire {
  id: string
  subject: string
  title: string
  detail: string
  count: number
  doneCount: number
  route: string
}

interface TodayBundleWire {
  tasks: TodayTaskWire[]
  activity: LearningActivity
  streak: number
  recentDays: boolean[]
  generatedAt: string
}

interface TaskCompleteWire {
  id: string
  done: boolean
  completed: number
}

const TODAY_TASKS_PATH = '/api/v1/today/tasks'
const shanghaiDay = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', dateStyle: 'short' })
const todayCache = createRequestCache<TodayBundle>({
  ttlMs: 10_000,
  getScope: () => shanghaiDay.format(Date.now()),
  isCacheable: (bundle, day) => {
    const generatedAt = Date.parse(bundle.generatedAt)
    return Number.isFinite(generatedAt) && shanghaiDay.format(generatedAt) === day
  },
})

export function peekTodayBundle(): TodayBundle | undefined {
  return todayCache.peek()
}

export function invalidateTodayBundle(): void {
  todayCache.invalidate()
  void dropLocalCache(TODAY_TASKS_PATH)
}

export function fetchTodayBundle({ force = false }: { force?: boolean } = {}): Promise<TodayBundle> {
  if (useMock) return fetchMockTodayBundle()
  return todayCache.load(fetchLiveTodayBundle, force)
}

async function fetchMockTodayBundle(): Promise<TodayBundle> {
  await delay()
  return { tasks: todayTasks, activity: todayActivity, streak, recentDays: streakRecent, generatedAt: new Date().toISOString() }
}

async function fetchLiveTodayBundle(signal: AbortSignal): Promise<TodayBundle> {
  const bundle = await requestJsonCached<TodayBundleWire>(
    TODAY_TASKS_PATH,
    { ttlMs: 60_000, fallbackToCache: true },
    { signal, cache: 'no-store' },
  )
  // TODO: 后端 subject 为开放字符串（SUBJECT_META 之外的科目走 DEFAULT_META），当前仅产生 chinese/math/english
  return {
    tasks: bundle.tasks.map((t) => ({ ...t, subject: t.subject as SubjectKey })),
    activity: bundle.activity,
    streak: bundle.streak,
    recentDays: bundle.recentDays,
    generatedAt: bundle.generatedAt,
  }
}

// 幂等：后端 complete 即把该科目 pending 任务置 done 并失效 today 缓存
export async function completeTodayTask(taskId: string): Promise<TaskCompleteWire> {
  if (useMock) {
    await delay(120)
    // mock 模式完成态由 study store 本地维护，无服务端
    return { id: taskId, done: true, completed: 1 }
  }
  const result = await requestJson<TaskCompleteWire>(`${TODAY_TASKS_PATH}/${encodeURIComponent(taskId)}/complete`, {
    method: 'POST',
  })
  invalidateTodayBundle()
  return result
}
