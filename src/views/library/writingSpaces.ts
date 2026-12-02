import type { Component } from 'vue'
import {
  BookOpenText,
  Bot,
  Brain,
  Calculator,
  File,
  FileText,
  Layers,
  LineChart,
  ListTree,
  Quote,
  Sparkles,
  Star,
  Target,
} from '@lucide/vue'
import type { LibraryItem, LibraryKind, WritingPracticeKind } from '@/api/library'

export interface SpaceView {
  key: string
  label: string
  hint: string
  icon: Component
  kinds: LibraryKind[]
  practiceKinds?: WritingPracticeKind[]
}

export const spaceViews: SpaceView[] = [
  {
    key: 'practice',
    label: '我的练习',
    hint: '保存过的写作练习',
    icon: Sparkles,
    kinds: ['writing_practice'],
  },
  {
    key: 'courseware',
    label: '课件文件',
    hint: '课件与上传的文件',
    icon: BookOpenText,
    kinds: ['courseware', 'asset'],
  },
  {
    key: 'material',
    label: '素材',
    hint: '写作素材',
    icon: Layers,
    kinds: ['writing_material'],
  },
  {
    key: 'work',
    label: '习作',
    hint: '作文与成稿',
    icon: FileText,
    kinds: ['writing_work'],
  },
  {
    key: 'language',
    label: '语言升格',
    hint: '升格稿与 AI 升格示范',
    icon: Sparkles,
    kinds: ['writing_practice'],
    practiceKinds: ['language', 'ai_revision'],
  },
  {
    key: 'imitation',
    label: '语段仿写',
    hint: '仿写稿与我的语段',
    icon: Quote,
    kinds: ['writing_practice'],
    practiceKinds: ['imitation'],
  },
  {
    key: 'paragraph',
    label: '主题练习',
    hint: '分论点与整段练习',
    icon: Target,
    kinds: ['writing_practice'],
    practiceKinds: ['paragraph'],
  },
  {
    key: 'outline',
    label: '大纲',
    hint: '写作大纲与导图',
    icon: ListTree,
    kinds: ['writing_practice'],
    practiceKinds: ['outline'],
  },
  {
    key: 'collection',
    label: '摘句',
    hint: '摘下来的句子',
    icon: Star,
    kinds: ['writing_practice'],
    practiceKinds: ['collection'],
  },
  {
    key: 'math',
    label: '数学',
    hint: '函数图像、计算与来源草稿',
    icon: Calculator,
    kinds: ['function_plot', 'calculation', 'math_note', 'web_capture', 'math_bank_draft'],
  },
  {
    key: 'memory',
    label: '记忆会话',
    hint: '记忆条目与 AI 会话',
    icon: Bot,
    kinds: ['memory', 'coach_session'],
  },
]

export const spaceViewKeys = spaceViews.map((view) => view.key)

export function spaceViewOf(key: string): SpaceView {
  return spaceViews.find((view) => view.key === key) ?? spaceViews[0]!
}

export const practiceKindLabels: Record<WritingPracticeKind, string> = {
  outline: '大纲',
  ai_revision: 'AI 升格示范',
  paragraph: '整段练习',
  imitation: '语段仿写',
  language: '语言升格',
  collection: '摘句收藏',
}

const practiceKindSet = new Set<string>(Object.keys(practiceKindLabels))

export const kindMeta: Record<LibraryKind, { label: string; icon: Component }> = {
  courseware: { label: '课件', icon: BookOpenText },
  function_plot: { label: '函数图像', icon: LineChart },
  calculation: { label: '计算记录', icon: Calculator },
  writing_material: { label: '写作素材', icon: Layers },
  writing_work: { label: '习作', icon: FileText },
  writing_practice: { label: '写作练习', icon: Sparkles },
  math_note: { label: '数学笔记', icon: FileText },
  memory: { label: '记忆条目', icon: Brain },
  asset: { label: '上传文件', icon: File },
  coach_session: { label: 'AI 会话', icon: Bot },
  web_capture: { label: '来源快照', icon: File },
  math_bank_draft: { label: '题库候选', icon: FileText },
}

export function normalizePurpose(raw: unknown): WritingPracticeKind | null {
  if (typeof raw !== 'string') return null
  const value = raw.trim().toLowerCase().replace(/^writing_practice[:/]/, '')
  return practiceKindSet.has(value) ? (value as WritingPracticeKind) : null
}

export function purposeOfItem(item: LibraryItem): WritingPracticeKind | null {
  if (item.kind !== 'writing_practice') return null
  return normalizePurpose(item.purpose)
}

export function purposeFromPayload(payload: Record<string, unknown> | null | undefined): WritingPracticeKind | null {
  return normalizePurpose(payload ? payload.kind : null)
}

export function matchesView(item: LibraryItem, view: SpaceView, resolved?: string | null): boolean {
  if (!view.kinds.includes(item.kind)) return false
  if (!view.practiceKinds) return true
  const purpose = purposeOfItem(item) ?? normalizePurpose(resolved) ?? null
  return purpose !== null && view.practiceKinds.includes(purpose)
}

export function outlineHref(id: string): string {
  return `/chinese/composition?w=practice&step=outline&practice=${encodeURIComponent(id)}`
}

export function splitTags(raw: string): string[] {
  return raw.split(/[,，;；、\s]+/).map((tag) => tag.trim()).filter(Boolean)
}

export function joinTags(tags: string[] | undefined): string {
  return (tags ?? []).join('，')
}

export function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log(value) / Math.log(1024)))
  return `${Number((value / 1024 ** index).toFixed(index > 1 ? 1 : 0))} ${units[index]}`
}

export function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '时间未知'
    : new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' }).format(date)
}

export function formatClock(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '时间未知'
    : new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(date)
}

export interface MaterialRecord {
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  source: string
  note: string
  verification: string
  wenshuCardId: string
}

export function materialRecord(item: { title: string; summary: string; material?: Record<string, unknown> }): MaterialRecord | null {
  const raw = item.material
  if (!raw || typeof raw !== 'object') return null
  const rec = raw as Record<string, unknown>
  const str = (v: unknown) => (typeof v === 'string' ? v : '')
  const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])
  const content = str(rec.content) || item.summary
  if (!content.trim()) return null
  return {
    kind: str(rec.kind),
    title: str(rec.title) || item.title,
    content,
    themes: list(rec.themes),
    angles: list(rec.angles),
    source: str(rec.source),
    note: str(rec.note),
    verification: str(rec.verification),
    wenshuCardId: str(rec.wenshuCardId),
  }
}
