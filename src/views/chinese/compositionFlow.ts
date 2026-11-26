import { createDoc, docFromPlainText, isFeedbackState, isMindmapDoc, MINDMAP_MAX_NODES, NODE_TEXT_MAX, type FeedbackState, type MindmapDoc } from './outlineMindmap'
import { count, SLOTS, splitSent } from './wenshuEngine'
import type { WenshuFlowDoc, WenshuFlowPara, WenshuFlowReviewSession, WenshuParaMode } from './wenshuTypes'

export const FLOW_STEPS = ['topic', 'outline', 'write', 'review'] as const
export type FlowStep = (typeof FLOW_STEPS)[number]

export function isFlowStep(value: unknown): value is FlowStep {
  return typeof value === 'string' && (FLOW_STEPS as readonly string[]).includes(value)
}

export const FLOW_PARA_MAX = 12
export const FLOW_PARA_TEXT_MAX = 8000
export const FLOW_SLOT_TEXT_MAX = 3000
export const FLOW_TITLE_MAX = 120
export const FLOW_CLAIM_MAX = 600
export const FLOW_TOPIC_MAX = 20000
export const FLOW_OUTLINE_DRAFT_MAX = 6000
export const FLOW_DOC_KEYS_MAX = 200

const PARA_ID_PATTERN = /^p\d{1,4}$/

function clampText(text: unknown, max: number): string {
  return typeof text === 'string' ? text.slice(0, max) : ''
}

function asRec(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {}
}

function slotsFrom(value: unknown): Record<string, string> {
  const src = asRec(value)
  const slots: Record<string, string> = {}
  for (const slot of SLOTS) slots[slot] = clampText(src[slot], FLOW_SLOT_TEXT_MAX)
  return slots
}

export function emptyFlowPara(id: string, mode: WenshuParaMode = 'text'): WenshuFlowPara {
  return { id, mode, text: '', slots: Object.fromEntries(SLOTS.map((slot) => [slot, ''])) }
}

export function createFlowDoc(questionId = ''): WenshuFlowDoc {
  return {
    questionId,
    topicText: '',
    title: '',
    claim: '',
    outlineDraft: '',
    outline: createDoc(),
    outlineFeedback: null,
    intro: '',
    paras: [],
    outro: '',
  }
}

export function emptyFlowReviewSession<R = unknown>(): WenshuFlowReviewSession<R> {
  return { review: null, workId: null, versionId: null, savedId: '', savedSnapshot: '', savedCount: 0, stale: false }
}

export function nextParaId(paras: WenshuFlowPara[]): string {
  let max = 0
  for (const para of paras) {
    const value = Number(para.id.slice(1))
    if (PARA_ID_PATTERN.test(para.id) && Number.isFinite(value) && value > max) max = value
  }
  return `p${max + 1}`
}

export function addFlowPara(doc: WenshuFlowDoc, mode: WenshuParaMode = 'text'): { doc: WenshuFlowDoc; para: WenshuFlowPara } | null {
  if (doc.paras.length >= FLOW_PARA_MAX) return null
  const para = emptyFlowPara(nextParaId(doc.paras), mode)
  return { doc: { ...doc, paras: [...doc.paras, para] }, para }
}

export function removeFlowPara(doc: WenshuFlowDoc, id: string): WenshuFlowDoc {
  const paras = doc.paras.filter((para) => para.id !== id)
  return paras.length === doc.paras.length ? doc : { ...doc, paras }
}

export function replaceFlowPara(doc: WenshuFlowDoc, id: string, next: WenshuFlowPara): WenshuFlowDoc {
  if (!doc.paras.some((para) => para.id === id)) return doc
  return { ...doc, paras: doc.paras.map((para) => (para.id === id ? next : para)) }
}

export function flowSlotsText(slots: Record<string, string>): string {
  return SLOTS.map((slot) => slots[slot] || '').join('')
}

export function flowParaBody(para: WenshuFlowPara): string {
  return para.mode === 'slots' ? flowSlotsText(para.slots) : para.text
}

export interface FlowParasFromText {
  paras: WenshuFlowPara[]
  merged: boolean
  rejected: boolean
}

export function flowParasFromText(text: string): FlowParasFromText {
  let chunks = String(text || '').split(/\n{2,}/).map((t) => t.trim()).filter(Boolean)
  if (chunks.length <= 1) chunks = String(text || '').split(/\n/).map((t) => t.trim()).filter(Boolean)
  if (!chunks.length) return { paras: [], merged: false, rejected: false }
  let merged = false
  if (chunks.length > FLOW_PARA_MAX) {
    merged = true
    const head = chunks.slice(0, FLOW_PARA_MAX - 1)
    const tail = chunks.slice(FLOW_PARA_MAX - 1).join('\n')
    chunks = [...head, tail]
  }
  if (chunks.some((chunk) => chunk.length > FLOW_PARA_TEXT_MAX)) return { paras: [], merged, rejected: true }
  const paras = chunks.map((chunk, index) => ({ id: `p${index + 1}`, mode: 'text' as const, text: chunk, slots: {} }))
  return { paras, merged, rejected: false }
}

export function setParaMode(para: WenshuFlowPara, mode: WenshuParaMode): WenshuFlowPara {
  if (para.mode === mode) return para
  const next: WenshuFlowPara = { ...para, mode, slots: { ...para.slots } }
  if (mode === 'text' && !next.text.trim()) next.text = flowSlotsText(para.slots)
  if (mode === 'slots') {
    const empty = SLOTS.every((slot) => !(next.slots[slot] || '').trim())
    if (empty && para.text.trim()) {
      const sents = splitSent(para.text)
      SLOTS.forEach((slot, index) => {
        next.slots[slot] = index < 5 ? (sents[index] ?? '') : sents.slice(5).join('')
      })
    }
  }
  return next
}

export function flowAssemble(parts: { intro: string; paras: WenshuFlowPara[]; outro: string }): string {
  const rows = [parts.intro.trim(), ...parts.paras.map((para) => flowParaBody(para).trim()), parts.outro.trim()]
  return rows.filter(Boolean).join('\n\n')
}

export function flowFullText(doc: WenshuFlowDoc): string {
  return flowAssemble({ intro: doc.intro, paras: doc.paras, outro: doc.outro })
}

export function flowWordCount(doc: WenshuFlowDoc): number {
  return count(flowFullText(doc))
}

export function flowReviewContentKey(doc: WenshuFlowDoc): string {
  return JSON.stringify([doc.questionId, doc.topicText.trim(), doc.title.trim(), flowFullText(doc)])
}

export interface LegacyFlowDraft {
  blocks?: Record<string, string>
  claim?: string
}

export function adoptLegacyFlowDoc(doc: WenshuFlowDoc, legacy: LegacyFlowDraft): WenshuFlowDoc {
  const next: WenshuFlowDoc = { ...doc, outline: doc.outline }
  const blocks = legacy.blocks ?? {}
  const slotHit = SLOTS.some((slot) => (blocks[slot] || '').trim())
  if (!next.claim.trim() && (legacy.claim || '').trim()) {
    next.claim = clampText(legacy.claim, FLOW_CLAIM_MAX)
    if (!next.outline.root.text.trim() && !next.outline.root.children.length) {
      next.outline = { ...next.outline, root: { ...next.outline.root, text: next.claim } }
    }
  }
  if (slotHit && !next.paras.length) {
    const para = emptyFlowPara('p1', 'slots')
    para.slots = slotsFrom(blocks)
    next.paras = [para]
  }
  return next
}

export function normalizeFlowDoc(raw: unknown, fallbackQuestionId = ''): WenshuFlowDoc {
  const r = asRec(raw)
  const parasRaw = Array.isArray(r.paras) ? r.paras.slice(0, FLOW_PARA_MAX) : []
  const paras: WenshuFlowPara[] = []
  parasRaw.forEach((item, index) => {
    const p = asRec(item)
    const id = typeof p.id === 'string' && PARA_ID_PATTERN.test(p.id) ? p.id : `p${index + 1}`
    if (paras.some((para) => para.id === id)) return
    paras.push({
      id,
      mode: p.mode === 'slots' ? 'slots' : 'text',
      text: clampText(p.text, FLOW_PARA_TEXT_MAX),
      slots: slotsFrom(p.slots),
    })
  })
  return {
    questionId: clampText(r.questionId, 60) || fallbackQuestionId,
    topicText: clampText(r.topicText, FLOW_TOPIC_MAX),
    title: clampText(r.title, FLOW_TITLE_MAX),
    claim: clampText(r.claim, FLOW_CLAIM_MAX),
    outlineDraft: clampText(r.outlineDraft, FLOW_OUTLINE_DRAFT_MAX),
    outline: isMindmapDoc(r.outline) ? r.outline : createDoc(),
    outlineFeedback: isFeedbackState(r.outlineFeedback) ? r.outlineFeedback : null,
    intro: clampText(r.intro, FLOW_PARA_TEXT_MAX),
    paras,
    outro: clampText(r.outro, FLOW_PARA_TEXT_MAX),
  }
}

export function normalizeFlowDocs(raw: unknown): Record<string, WenshuFlowDoc> {
  const src = asRec(raw)
  const out: Record<string, WenshuFlowDoc> = {}
  for (const [key, value] of Object.entries(src).slice(0, FLOW_DOC_KEYS_MAX)) {
    if (!key) continue
    out[key.slice(0, 60)] = normalizeFlowDoc(value, key)
  }
  return out
}

function docHasContent(doc: WenshuFlowDoc): boolean {
  return Boolean(doc.topicText.trim() || doc.title.trim() || doc.claim.trim() || doc.outlineDraft.trim() || outlineHasContent(doc.outline) || flowFullText(doc).trim())
}

export function flowDocHasContent(doc: WenshuFlowDoc): boolean {
  return docHasContent(doc)
}

function bodySpace(text: string): string {
  return text.replace(/\s+/g, '')
}

function rebuildBodyFromContent(doc: WenshuFlowDoc, content: string): { doc: WenshuFlowDoc | null; rejected: boolean } {
  let chunks = content.split(/\n{2,}/).map((t) => t.trim()).filter(Boolean)
  if (chunks.length <= 1) chunks = content.split(/\n/).map((t) => t.trim()).filter(Boolean)
  let intro = ''
  let outro = ''
  let body = chunks
  if (chunks.length === 2) {
    intro = chunks[0]!
    body = chunks.slice(1)
  } else if (chunks.length >= 3) {
    intro = chunks[0]!
    outro = chunks[chunks.length - 1]!
    body = chunks.slice(1, -1)
  }
  if (intro.length > FLOW_PARA_TEXT_MAX || outro.length > FLOW_PARA_TEXT_MAX) return { doc: null, rejected: true }
  const built = flowParasFromText(body.join('\n\n'))
  if (built.rejected) return { doc: null, rejected: true }
  return { doc: normalizeFlowDoc({ ...doc, intro, paras: built.paras, outro }, doc.questionId), rejected: false }
}

function outlineHasContent(outline: MindmapDoc): boolean {
  return Boolean(outline.root.text.trim() || outline.root.children.length)
}

export function mergeFlowDoc(base: WenshuFlowDoc, extra: WenshuFlowDoc): WenshuFlowDoc {
  const pick = (a: string, b: string) => (b.trim() ? b : a)
  return {
    questionId: pick(base.questionId, extra.questionId),
    topicText: pick(base.topicText, extra.topicText),
    title: pick(base.title, extra.title),
    claim: pick(base.claim, extra.claim),
    outlineDraft: pick(base.outlineDraft, extra.outlineDraft),
    outline: outlineHasContent(extra.outline) ? extra.outline : base.outline,
    outlineFeedback: extra.outlineFeedback ?? base.outlineFeedback,
    intro: pick(base.intro, extra.intro),
    paras: extra.paras.length ? extra.paras : base.paras,
    outro: pick(base.outro, extra.outro),
  }
}

export function mergeFlowDocs(server: Record<string, WenshuFlowDoc>, local: Record<string, WenshuFlowDoc>): Record<string, WenshuFlowDoc> {
  const out: Record<string, WenshuFlowDoc> = {}
  for (const [key, value] of Object.entries({ ...server, ...local }).slice(0, FLOW_DOC_KEYS_MAX)) {
    const base = server[key]
    const extra = local[key]
    out[key] = base && extra ? mergeFlowDoc(base, extra) : (extra ?? base ?? value)
  }
  return out
}

export function flowStepReady(doc: WenshuFlowDoc): Record<FlowStep, boolean> {
  return {
    topic: Boolean(doc.topicText.trim() || doc.title.trim()),
    outline: Boolean(doc.claim.trim() || doc.outline.root.children.length || doc.outline.root.text.trim()),
    write: flowWordCount(doc) >= 30,
    review: false,
  }
}

export interface SavedPracticeLike {
  kind: string
  title: string
  content: string
  metadata?: Record<string, unknown>
}

export interface FlowRestoreOutcome {
  doc: WenshuFlowDoc
  bodySynced: boolean
}

export type FlowRestoreResult =
  | { status: 'ok'; doc: WenshuFlowDoc; bodySynced: boolean }
  | { status: 'too_long'; scope: 'body' | 'outline' }

function outlineContentFits(content: string): boolean {
  const lines = String(content || '').split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
  return lines.length <= MINDMAP_MAX_NODES && lines.every((line) => Array.from(line).length <= NODE_TEXT_MAX)
}

export function restoreFlowFromSaved(saved: SavedPracticeLike, fallbackQuestionId = ''): FlowRestoreResult | null {
  const metadata = asRec(saved.metadata)
  const savedBody = saved.content.trim()
  const flowRaw = metadata.flow
  if (flowRaw && typeof flowRaw === 'object') {
    let doc = normalizeFlowDoc(flowRaw, fallbackQuestionId)
    if (!doc.questionId) doc.questionId = fallbackQuestionId
    if (!docHasContent(doc) && !savedBody) return null
    let bodySynced = false
    if (savedBody && bodySpace(flowFullText(doc)) !== bodySpace(savedBody)) {
      const rebuilt = rebuildBodyFromContent(doc, savedBody)
      if (rebuilt.rejected || !rebuilt.doc) return { status: 'too_long', scope: 'body' }
      doc = rebuilt.doc
      bodySynced = true
    }
    return { status: 'ok', doc, bodySynced }
  }
  if (saved.kind !== 'outline') return null
  const tree = metadata.tree
  if (!isMindmapDoc(tree) && !outlineContentFits(saved.content)) return { status: 'too_long', scope: 'outline' }
  const draft = clampText(metadata.draft, FLOW_OUTLINE_DRAFT_MAX)
  const feedback: FeedbackState | null = isFeedbackState(metadata.feedback) ? metadata.feedback : null
  const topicText = clampText(metadata.topicText, FLOW_TOPIC_MAX)
  const doc = createFlowDoc(fallbackQuestionId)
  doc.outline = isMindmapDoc(tree) ? tree : docFromPlainText(saved.content, saved.title)
  doc.outlineDraft = draft
  doc.outlineFeedback = feedback
  doc.topicText = topicText
  doc.title = clampText(saved.title, FLOW_TITLE_MAX)
  return { status: 'ok', doc, bodySynced: false }
}

export function flowArchivePayload(doc: WenshuFlowDoc): { title: string; content: string; metadata: Record<string, unknown> } {
  return {
    title: doc.title.trim() || '未命名习作',
    content: flowFullText(doc),
    metadata: {
      sourceType: doc.questionId && doc.questionId !== 'custom' ? 'question' : 'custom',
      sourceId: doc.questionId,
      topicText: doc.topicText,
      genre: 'argumentative',
      flow: doc,
    },
  }
}
