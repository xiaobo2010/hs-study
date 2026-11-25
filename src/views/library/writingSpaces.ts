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
} from 'lucide-vue-next'
import type { LibraryItem, LibraryKind, WritingPracticeKind } from '@/api/library'
import { useWenshuMe } from '@/views/chinese/wenshuStore'
import type { WenshuEssay, WenshuMaterial, WenshuMyPassage } from '@/views/chinese/wenshuTypes'

export type LegacyKind = 'card' | 'essay' | 'passage'

export type MinePanelPurpose = 'all' | 'language' | 'imitation' | 'paragraph' | 'collection'

export interface SpaceView {
  key: string
  label: string
  hint: string
  icon: Component
  kinds: LibraryKind[]
  practiceKinds?: WritingPracticeKind[]
  legacy?: LegacyKind[]
  mine?: MinePanelPurpose
}

export const spaceViews: SpaceView[] = [
  {
    key: 'practice',
    label: '我的练习',
    hint: '新版保存的练习 + 旧版练习档案',
    icon: Sparkles,
    kinds: ['writing_practice'],
    mine: 'all',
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
    hint: '写作素材与旧版素材卡',
    icon: Layers,
    kinds: ['writing_material'],
    legacy: ['card'],
  },
  {
    key: 'work',
    label: '习作',
    hint: '作文与旧版成稿',
    icon: FileText,
    kinds: ['writing_work'],
    legacy: ['essay'],
  },
  {
    key: 'language',
    label: '语言升格',
    hint: '升格稿与 AI 升格示范',
    icon: Sparkles,
    kinds: ['writing_practice'],
    practiceKinds: ['language', 'ai_revision'],
    mine: 'language',
  },
  {
    key: 'imitation',
    label: '语段仿写',
    hint: '仿写稿与我的语段',
    icon: Quote,
    kinds: ['writing_practice'],
    practiceKinds: ['imitation'],
    legacy: ['passage'],
    mine: 'imitation',
  },
  {
    key: 'paragraph',
    label: '主题练习',
    hint: '分论点与整段练习',
    icon: Target,
    kinds: ['writing_practice'],
    practiceKinds: ['paragraph'],
    mine: 'paragraph',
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
    mine: 'collection',
  },
  {
    key: 'math',
    label: '数学',
    hint: '函数图像、计算与笔记',
    icon: Calculator,
    kinds: ['function_plot', 'calculation', 'math_note'],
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
}

export const legacyKindLabels: Record<LegacyKind, string> = {
  card: '素材卡',
  essay: '成稿',
  passage: '我的语段',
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
  return `/chinese/composition/outline?practice=${encodeURIComponent(id)}`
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

export function fmtLegacyTime(ts: number): string {
  const date = new Date(ts || Date.now())
  return Number.isNaN(date.getTime())
    ? '时间未知'
    : new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(date)
}

export interface LegacyRow {
  kind: LegacyKind
  id: string
  title: string
  summary: string
  at: number | null
  note: string
}

export function legacyRows(
  me: { myCards: WenshuMaterial[]; myEssays: WenshuEssay[]; myPassages: WenshuMyPassage[] },
  kind: LegacyKind,
  q: string,
): LegacyRow[] {
  const needle = q.trim().toLowerCase()
  const keep = (text: string) => !needle || text.toLowerCase().includes(needle)
  const rows: LegacyRow[] = []
  if (kind === 'card') {
    for (const card of me.myCards ?? []) {
      const title = card.title || '未命名素材'
      if (!keep(`${title} ${card.text}`)) continue
      rows.push({ kind, id: card.id, title, summary: card.text, at: null, note: '旧版素材卡' })
    }
  } else if (kind === 'essay') {
    for (const essay of me.myEssays ?? []) {
      const title = essay.title || '未命名习作'
      const body = (essay.paras ?? []).join('\n')
      if (!keep(`${title} ${body}`)) continue
      rows.push({
        kind,
        id: essay.id,
        title,
        summary: body,
        at: null,
        note: `旧版成稿 · ${essay.words || (essay.paras ?? []).reduce((n, p) => n + p.length, 0)} 字`,
      })
    }
  } else {
    for (const passage of me.myPassages ?? []) {
      const title = passage.text.slice(0, 24) + (passage.text.length > 24 ? '…' : '')
      if (!keep(passage.text)) continue
      rows.push({ kind, id: passage.id, title, summary: passage.text, at: passage.at || null, note: '旧版语段' })
    }
  }
  return rows
}

export function legacyWritable(state: { loaded: boolean; conflict: boolean }): boolean {
  return state.loaded && !state.conflict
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
  }
}

export function legacyRecord(me: { myCards: WenshuMaterial[]; myEssays: WenshuEssay[]; myPassages: WenshuMyPassage[] }, kind: LegacyKind, id: string): WenshuMaterial | WenshuEssay | WenshuMyPassage | null {
  if (kind === 'card') return (me.myCards ?? []).find((x) => x.id === id) ?? null
  if (kind === 'essay') return (me.myEssays ?? []).find((x) => x.id === id) ?? null
  return (me.myPassages ?? []).find((x) => x.id === id) ?? null
}

export function updateLegacyCard(id: string, patch: Partial<WenshuMaterial>): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const idx = (m.myCards ?? []).findIndex((x) => x.id === id)
    if (idx < 0) return
    hit = true
    const prev = m.myCards[idx]!
    m.myCards[idx] = { ...prev, ...patch, id: prev.id }
  })
  return hit
}

export function removeLegacyCard(id: string): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const before = (m.myCards ?? []).length
    m.myCards = m.myCards.filter((x) => x.id !== id)
    hit = m.myCards.length !== before
    const fav = m.fav.indexOf(id)
    if (fav >= 0) m.fav.splice(fav, 1)
  })
  return hit
}

export function updateLegacyEssay(id: string, patch: Partial<WenshuEssay>): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const idx = (m.myEssays ?? []).findIndex((x) => x.id === id)
    if (idx < 0) return
    hit = true
    const prev = m.myEssays[idx]!
    const paras = patch.paras ? patch.paras.filter((p) => p.trim().length) : prev.paras
    m.myEssays[idx] = {
      ...prev,
      ...patch,
      id: prev.id,
      paras,
      words: paras.reduce((n, p) => n + p.length, 0),
    }
  })
  return hit
}

export function removeLegacyEssay(id: string): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const before = (m.myEssays ?? []).length
    m.myEssays = m.myEssays.filter((x) => x.id !== id)
    hit = m.myEssays.length !== before
  })
  return hit
}

export function updateLegacyPassage(id: string, patch: Partial<WenshuMyPassage>): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const idx = (m.myPassages ?? []).findIndex((x) => x.id === id)
    if (idx < 0) return
    hit = true
    const prev = m.myPassages[idx]!
    m.myPassages[idx] = { ...prev, ...patch, id: prev.id, rev: prev.rev, prev: prev.prev }
  })
  return hit
}

export function removeLegacyPassage(id: string): boolean {
  const { mutate } = useWenshuMe()
  let hit = false
  mutate((m) => {
    const before = (m.myPassages ?? []).length
    m.myPassages = m.myPassages.filter((x) => x.id !== id)
    hit = m.myPassages.length !== before
    delete m.drafts.passNotes[id]
  })
  return hit
}


