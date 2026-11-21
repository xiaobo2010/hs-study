import { delay, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { streak, streakRecent, todayTasks } from '@/mock/today'
import type { SubjectKey, TodayTask } from '@/mock/types'

export interface TodayBundle {
  tasks: TodayTask[]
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

// 一次调用拿完整 bundle（tasks + streak + generatedAt），替代原先 fetchTodayTasks/fetchStreak 两次打同端点的冗余请求
export async function fetchTodayBundle(): Promise<TodayBundle> {
  if (useMock) {
    await delay()
    return { tasks: todayTasks, streak, recentDays: streakRecent, generatedAt: new Date().toISOString() }
  }
  const bundle = await requestJson<TodayBundleWire>(TODAY_TASKS_PATH)
  // TODO: 后端 subject 为开放字符串（SUBJECT_META 之外的科目走 DEFAULT_META），当前仅产生 chinese/math/english
  return {
    tasks: bundle.tasks.map((t) => ({ ...t, subject: t.subject as SubjectKey })),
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
  return requestJson<TaskCompleteWire>(`${TODAY_TASKS_PATH}/${encodeURIComponent(taskId)}/complete`, {
    method: 'POST',
  })
}
