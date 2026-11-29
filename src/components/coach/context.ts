import type { RouteLocationNormalizedLoaded } from 'vue-router'
import type { SubjectKey } from 'xiaobo-ui'
import { subjectNames } from 'xiaobo-ui'
import { useMock } from '@/lib/mode'
import type { CoachContext, CoachMessage } from '@/stores/coach'

export const demoMode = useMock

const pageTitles: Record<string, string> = {
  today: '每日任务',
  'chinese-home': '语文空间',
  'chinese-coach': '语文 AI 教练',
  'chinese-practices': '我的语文练习',
  'chinese-composition': '作文工作台',
  'chinese-composition-essay': '作文批改',
  'chinese-composition-outline': '大纲练习',
  'chinese-materials': '素材库',
  'chinese-material-create': '录入素材',
  'chinese-dictation': '理解性默写',
  'chinese-dictation-review': '本轮默写复盘',
  'chinese-dictation-due': '到期默写复习',
  'math-diagnose': '拍题诊断与讲解',
  'math-solve': '手写解答评分',
  'math-daily': '每日一题',
  'math-variant': '变式训练',
  'math-mistakes': '错题本',
  'english-words': '背单词',
  'english-practice': '出题训练',
  'english-writing': '读后续写与应用文',
  'english-writing-continuation': '读后续写',
  'english-writing-letter': '应用文',
  profile: '学习档案',
}

const subjectPrefixes: Array<[string, SubjectKey]> = [
  ['/chinese', 'chinese'],
  ['/math', 'math'],
  ['/english', 'english'],
]

export function contextFromRoute(route: RouteLocationNormalizedLoaded): CoachContext | undefined {
  const name = String(route.name ?? '')
  const title = pageTitles[name]
  if (!title) return undefined
  const subject = subjectPrefixes.find(([p]) => route.path.startsWith(p))?.[1] ?? 'brand'
  return { subject, title, source: subjectNames[subject] }
}

export interface ConversationLike {
  id: string
  title?: string
  context?: CoachContext | null
  messages?: CoachMessage[]
  updatedAt?: string
}

export function convTitle(c: ConversationLike): string {
  if (c.title?.trim()) return c.title
  if (c.context?.title) return c.context.title
  const firstUser = c.messages?.find((m) => m.role === 'user')
  if (firstUser?.content) {
    const t = firstUser.content.trim().replace(/\s+/g, ' ')
    return t.length > 18 ? `${t.slice(0, 18)}…` : t
  }
  return '新会话'
}

export function convPreview(c: ConversationLike): string {
  const last = c.messages?.[c.messages.length - 1]
  if (!last?.content) return '还没有消息'
  const t = last.content.trim().replace(/\s+/g, ' ')
  return t.length > 32 ? `${t.slice(0, 32)}…` : t
}

export function convTime(c: ConversationLike): string {
  const fromUpdate = formatClock(c.updatedAt)
  if (fromUpdate) return fromUpdate
  return formatClock(c.messages?.[c.messages.length - 1]?.createdAt)
}

export function formatClock(ts: number | string | undefined): string {
  if (ts === undefined || ts === null) return ''
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ''
  const h = String(d.getHours()).padStart(2, '0')
  const m = String(d.getMinutes()).padStart(2, '0')
  return `${h}:${m}`
}

export function shortRequestId(id: string | undefined): string {
  if (!id) return ''
  return id.length > 12 ? id.slice(0, 12) : id
}

const starterChips: Record<SubjectKey, string[]> = {
  brand: ['我今晚只有 30 分钟，帮我安排', '这题不会，先问我卡在哪', '帮我规划这周的复习'],
  chinese: ['帮我改这个开头段', '检查分论点之间有没有层次', '给一段「边界」素材，说明适用角度'],
  math: ['这题没思路，先给方向别给答案', '检查解题步骤，指出从哪一步错', '这题是概念不清吗，帮我确认'],
  english: ['这个单词记不住，用语境帮我记', '批改这段英文，指出表达问题', '用一个例句讲清这个语法点'],
}

const followUps: Record<SubjectKey, string[]> = {
  brand: ['把刚才的要点变成 10 分钟任务', '今天的内容该什么时候复习'],
  chinese: ['针对刚才的问题，给个修改示范', '再出一个小题，检验我是否掌握'],
  math: ['再给一步提示，不要完整解法', '出一道同类变式，让我独立做'],
  english: ['指出最需要改的一句，给出改法', '换个语境再练一次'],
}

export function startersFor(subject: SubjectKey | undefined): string[] {
  return starterChips[subject ?? 'brand']
}

export function followUpsFor(subject: SubjectKey | undefined): string[] {
  return followUps[subject ?? 'brand'].slice(0, 2)
}
