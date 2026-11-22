import type { RouteLocationNormalizedLoaded } from 'vue-router'
import type { SubjectKey } from 'xiaobo-ui'
import { subjectNames } from 'xiaobo-ui'
import { useMock } from '@/lib/mode'
import type { CoachContext, CoachMessage } from '@/stores/coach'

export const demoMode = useMock

const pageTitles: Record<string, string> = {
  today: '每日任务',
  'chinese-composition': '作文辅导工作台',
  'chinese-composition-essay': '作文批改',
  'chinese-composition-outline': '大纲练习',
  'chinese-materials': '我的素材',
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
  brand: ['我今晚只有 30 分钟，帮我安排今晚的学习', '这道题不会，讲之前先问我卡在哪一步', '帮我规划这周要复习的内容'],
  chinese: ['帮我看看这个开头段怎么改进', '检查我的分论点之间有没有层次', '给我一段「边界」主题的素材并说明适用角度'],
  math: ['这道题我没思路，先给方向不要给答案', '检查我的解题步骤，指出哪一步开始错的', '这道题错因是我概念不清吗，帮我确认'],
  english: ['这个单词总是记不住，帮我用语境记住它', '批改我写的这段英文，指出表达问题', '这个语法点帮我用一个例句讲清楚'],
}

const followUps: Record<SubjectKey, string[]> = {
  brand: ['把刚才的要点变成一个 10 分钟的小任务', '我该在什么时间复习今天的内容'],
  chinese: ['针对刚才指出的问题，给我一个修改示范', '再出一个小题检验我是否真的掌握'],
  math: ['再给一步提示，先不要完整解法', '出一道同类变式题让我独立做'],
  english: ['指出我表达里最需要改的一句并给改法', '换个语境让我再练一次'],
}

export function startersFor(subject: SubjectKey | undefined): string[] {
  return starterChips[subject ?? 'brand']
}

export function followUpsFor(subject: SubjectKey | undefined): string[] {
  return followUps[subject ?? 'brand'].slice(0, 2)
}
