import { delay, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { calendarDays, masteryGroups, monthlySummary, studyStats } from '@/mock/profile'
import type { CalendarDay, MasteryGroup, StudyStats } from '@/mock/types'

// 后端 GET/PUT /api/v1/profile 的 ProfileOut/ProfileUpdate（camelCase 别名序列化）：
// grade/province/textbook/dailyMinutes/examDate/subjectScopes，均可为 null（dailyMinutes 缺省 45）
// 注意：后端无 profileComplete 字段，是否补全由前端按必填字段自行计算
// TODO: 前端暂无 examDate/subjectScopes 编辑入口，只透传不伪造
export interface ProfilePayload {
  nickname: string | null
  avatarUrl: string | null
  grade: string | null
  province: string | null
  textbook: string | null
  dailyMinutes: number
  examDate: string | null
  subjectScopes: Record<string, unknown> | null
}

export type ProfileUpdateInput = Partial<
  Pick<ProfilePayload, 'nickname' | 'avatarUrl' | 'grade' | 'province' | 'textbook' | 'dailyMinutes' | 'examDate' | 'subjectScopes'>
>

const PROFILE_PATH = '/api/v1/profile'

// 仅真实模式调用（mock 模式档案以 localStorage 为权威，见 stores/user.ts）
export async function fetchProfile(): Promise<ProfilePayload> {
  return requestJson<ProfilePayload>(PROFILE_PATH)
}

export async function updateProfile(input: ProfileUpdateInput): Promise<ProfilePayload> {
  return requestJson<ProfilePayload>(PROFILE_PATH, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function fetchMastery(): Promise<MasteryGroup[]> {
  if (useMock) {
    await delay()
    return masteryGroups
  }
  return requestJson<MasteryGroup[]>(`${PROFILE_PATH}/mastery`)
}

export async function fetchStats(): Promise<StudyStats> {
  if (useMock) {
    await delay()
    return studyStats
  }
  return requestJson<StudyStats>(`${PROFILE_PATH}/stats`)
}

export async function fetchCalendar(month?: string): Promise<{ month: string; days: CalendarDay[]; summary: string }> {
  if (useMock) {
    await delay()
    const now = new Date()
    const selected = month ?? `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
    return { month: selected, days: calendarDays, summary: monthlySummary }
  }
  return requestJson(`${PROFILE_PATH}/calendar${month ? `?month=${encodeURIComponent(month)}` : ''}`)
}
