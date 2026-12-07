import { createDoc, docFromPlainText, isFeedbackState, isMindmapDoc, MINDMAP_MAX_NODES, NODE_TEXT_MAX, repairMindmapDoc, type FeedbackState, type MindmapDoc } from './outlineMindmap'
import { count, SLOTS, splitSent } from './wenshuEngine'
import type { WenshuFlowDoc, WenshuFlowPara, WenshuFlowReviewSession, WenshuParaMode } from './wenshuTypes'

export const FLOW_STEPS = ['topic', 'outline', 'write', 'fulltext', 'review'] as const
export type FlowStep = (typeof FLOW_STEPS)[number]

export function isFlowStep(value: unknown): value is FlowStep {
  return typeof value === 'string' && (FLOW_STEPS as readonly string[]).includes(value)
}

export const FLOW_PARA_MAX = 12
export const FLOW_PARA_TEXT_MAX = 8000
export const FLOW_SLOT_TEXT_MAX = 3000
export const TRANSITION_SLOTS = ['上文论点', '下文论点', '过渡句'] as const
export const TRANSITION_BODY_SLOT = '过渡句'
export const TRANSITION_META_SLOTS = ['上文论点', '下文论点'] as const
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

function slotsFrom(value: unknown, mode: WenshuParaMode = 'text'): Record<string, string> {
  const src = asRec(value)
  const slots: Record<string, string> = {}
  for (const slot of SLOTS) slots[slot] = clampText(src[slot], FLOW_SLOT_TEXT_MAX)
  const transitionHit = mode === 'transition' || TRANSITION_SLOTS.some((slot) => clampText(src[slot], FLOW_SLOT_TEXT_MAX).length > 0)
  if (transitionHit) for (const slot of TRANSITION_SLOTS) slots[slot] = clampText(src[slot], FLOW_SLOT_TEXT_MAX)
  return slots
}

function paraModeOf(value: unknown): WenshuParaMode {
  return value === 'slots' || value === 'transition' ? value : 'text'
}

/**
 * P1：归一化不再因单条超长/非法编号整树清空。
 * 合法直用；非法尝试按条修复（超长单条丢弃、根超长截断），修不好才回空白。
 * 与 outlineMindmap.isMindmapDoc（含标记 2006 / 正文 2000）同口径。
 */
function resolveOutline(raw: unknown): MindmapDoc {
  if (isMindmapDoc(raw)) return raw
  const repaired = repairMindmapDoc(raw)
  if (repaired && isMindmapDoc(repaired)) return repaired
  return createDoc()
}

export function emptyFlowPara(id: string, mode: WenshuParaMode = 'text'): WenshuFlowPara {
  const keys: readonly string[] = mode === 'transition' ? TRANSITION_SLOTS : SLOTS
  return { id, mode, text: '', slots: Object.fromEntries(keys.map((slot) => [slot, ''])) }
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

export function flowTransitionText(slots: Record<string, string>): string {
  return slots[TRANSITION_BODY_SLOT] || ''
}

export function flowParaBody(para: WenshuFlowPara): string {
  if (para.mode === 'slots') return flowSlotsText(para.slots)
  if (para.mode === 'transition') return flowTransitionText(para.slots)
  return para.text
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
  const source = para.text.trim() ? para.text : flowParaBody(para)
  if (mode === 'text' && !next.text.trim()) next.text = flowParaBody(para)
  if (mode === 'slots') {
    const empty = SLOTS.every((slot) => !(next.slots[slot] || '').trim())
    if (empty && source.trim()) {
      const sents = splitSent(source)
      SLOTS.forEach((slot, index) => {
        next.slots[slot] = index < 5 ? (sents[index] ?? '') : sents.slice(5).join('')
      })
    }
  }
  if (mode === 'transition') {
    const empty = TRANSITION_SLOTS.every((slot) => !(next.slots[slot] || '').trim())
    if (empty && source.trim()) next.slots[TRANSITION_BODY_SLOT] = source
  }
  return next
}

function slotDraftOf(source: string, mode: WenshuParaMode): Record<string, string> {
  const draft: Record<string, string> = {}
  if (mode === 'slots') {
    const sents = splitSent(source)
    SLOTS.forEach((slot, index) => {
      draft[slot] = index < 5 ? (sents[index] ?? '') : sents.slice(5).join('')
    })
  } else if (mode === 'transition') {
    draft[TRANSITION_BODY_SLOT] = source
  }
  return draft
}

export function flowModeConversionIssue(source: string, mode: WenshuParaMode): string | null {
  const text = String(source || '').trim()
  if (!text || mode === 'text') return null
  const draft = slotDraftOf(text, mode)
  for (const [slot, value] of Object.entries(draft)) {
    if (value.length > FLOW_SLOT_TEXT_MAX) {
      const target = mode === 'transition' ? '过渡句' : slot
      return `这段切成「${target}」后有 ${value.length} 字，超过 ${FLOW_SLOT_TEXT_MAX} 字会被截断；请精简，或保留整段输入。`
    }
  }
  return null
}

export function paraModeConversionIssue(para: WenshuFlowPara, mode: WenshuParaMode): string | null {
  if (para.mode === mode) return null
  if (mode === 'text') {
    if (para.text.trim()) return null
    const fill = flowParaBody(para)
    return fill.length > FLOW_PARA_TEXT_MAX
      ? `切回整段输入会拼出 ${fill.length} 字，超过 ${FLOW_PARA_TEXT_MAX} 字会被截断；请先精简当前格子，或保留当前写法。`
      : null
  }
  const source = para.text.trim() ? para.text : flowParaBody(para)
  const targetFilled = mode === 'slots'
    ? SLOTS.some((slot) => (para.slots[slot] || '').trim())
    : TRANSITION_SLOTS.some((slot) => (para.slots[slot] || '').trim())
  if (targetFilled) return null
  return flowModeConversionIssue(source, mode)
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
    const mode = paraModeOf(p.mode)
    paras.push({
      id,
      mode,
      text: clampText(p.text, FLOW_PARA_TEXT_MAX),
      slots: slotsFrom(p.slots, mode),
    })
  })
  return {
    questionId: clampText(r.questionId, 60) || fallbackQuestionId,
    topicText: clampText(r.topicText, FLOW_TOPIC_MAX),
    title: clampText(r.title, FLOW_TITLE_MAX),
    claim: clampText(r.claim, FLOW_CLAIM_MAX),
    outlineDraft: clampText(r.outlineDraft, FLOW_OUTLINE_DRAFT_MAX),
    outline: resolveOutline(r.outline),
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
    write: flowWordCount(doc) >= 30 && flowTransitionBlockers(doc).length === 0,
    fulltext: Boolean(flowFullText(doc).trim()),
    review: false,
  }
}

export interface FlowBody {
  intro: string
  paras: WenshuFlowPara[]
  outro: string
}

export function flowTransitionBlockers(body: FlowBody): number[] {
  const out: number[] = []
  body.paras.forEach((para, index) => {
    if (para.mode !== 'transition') return
    if (flowTransitionText(para.slots).trim()) return
    out.push(index + 1)
  })
  return out
}

const PARA_SEPARATOR_LINE = /^[\s\u3000]*(?:[-=_*~·.。…—─━]{3,}|\/{2,}|[※☆★#]{1,})[\s\u3000]*$/
const LINE_INDENT = /^(?:\u3000| {2,}|\t)/

function trimEdges(text: string): string {
  return text.replace(/^[\s\u3000]+/, '').replace(/[\s\u3000]+$/, '')
}

export function splitArticleParagraphs(text: string): string[] {
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n')
  const groups: string[][] = []
  let current: string[] = []
  for (const line of lines) {
    if (!trimEdges(line) || PARA_SEPARATOR_LINE.test(line)) {
      if (current.length) {
        groups.push(current)
        current = []
      }
      continue
    }
    current.push(line)
  }
  if (current.length) groups.push(current)
  const out: string[] = []
  for (const group of groups) {
    const perLine = group.length > 1 && group.every((line) => LINE_INDENT.test(line))
    if (perLine) {
      for (const line of group) out.push(trimEdges(line))
    } else {
      out.push(trimEdges(group.join('\n')))
    }
  }
  return out
}

export type FlowImportDest = 'intro' | 'body' | 'outro'

export interface FlowImportItem {
  id: string
  text: string
  dest: FlowImportDest
  mode: WenshuParaMode
}

export type FlowApplyErrorCode =
  | 'empty'
  | 'transition_required'
  | 'intro_occupied'
  | 'outro_occupied'
  | 'intro_duplicate'
  | 'outro_duplicate'
  | 'para_overflow'
  | 'text_too_long'
  | 'mode_capacity'
  | 'para_missing'
  | 'para_count_mismatch'

export interface FlowImportApply {
  ok: boolean
  code?: FlowApplyErrorCode
  reason?: string
  itemIndex?: number
  body?: FlowBody
  paraIds?: string[]
}

export function splitFlowImportItem(item: FlowImportItem, at: number): FlowImportItem[] {
  const text = item.text
  if (!(at > 0) || at >= text.length) return [item]
  const head = text.slice(0, at)
  const tail = text.slice(at)
  if (!head.trim() || !tail.trim()) return [item]
  return [
    { ...item, id: `${item.id}h`, text: head },
    { ...item, id: `${item.id}t`, text: tail },
  ]
}

export function applyFlowImport(
  base: FlowBody,
  items: readonly FlowImportItem[],
  options: { overwriteIntro?: boolean; overwriteOutro?: boolean } = {},
): FlowImportApply {
  const brokenTransition = items.findIndex((item) => item.mode === 'transition' && !item.text.trim())
  if (brokenTransition >= 0) {
    return {
      ok: false,
      code: 'transition_required',
      reason: `第 ${brokenTransition + 1} 段是过渡模板：「过渡句」必填，不能为空；整批未导入，暂存的文段全部保留。`,
      itemIndex: brokenTransition,
    }
  }
  const active = items.map((item, index) => ({ item, index })).filter(({ item }) => item.text.trim())
  if (!active.length) return { ok: false, code: 'empty', reason: '没有可导入的文段' }
  for (const { item, index } of active) {
    if (item.text.length > FLOW_PARA_TEXT_MAX) {
      return { ok: false, code: 'text_too_long', reason: `第 ${index + 1} 段超过单段上限 ${FLOW_PARA_TEXT_MAX} 字，未导入、原文未动`, itemIndex: index }
    }
    if (item.dest === 'body') {
      const issue = flowModeConversionIssue(trimEdges(item.text), item.mode)
      if (issue) {
        return { ok: false, code: 'mode_capacity', reason: `第 ${index + 1} 段：${issue}未导入、原文未动。`, itemIndex: index }
      }
    }
  }
  const introItems = active.filter(({ item }) => item.dest === 'intro')
  const outroItems = active.filter(({ item }) => item.dest === 'outro')
  const bodyItems = active.filter(({ item }) => item.dest === 'body')
  if (introItems.length > 1) {
    return { ok: false, code: 'intro_duplicate', reason: '只能有一段导入到开头，未导入、原文未动', itemIndex: introItems[1]!.index }
  }
  if (outroItems.length > 1) {
    return { ok: false, code: 'outro_duplicate', reason: '只能有一段导入到结尾，未导入、原文未动', itemIndex: outroItems[1]!.index }
  }
  if (introItems.length && base.intro.trim() && !options.overwriteIntro) {
    return { ok: false, code: 'intro_occupied', reason: '开头已有内容，未覆盖', itemIndex: introItems[0]!.index }
  }
  if (outroItems.length && base.outro.trim() && !options.overwriteOutro) {
    return { ok: false, code: 'outro_occupied', reason: '结尾已有内容，未覆盖', itemIndex: outroItems[0]!.index }
  }
  if (base.paras.length + bodyItems.length > FLOW_PARA_MAX) {
    return { ok: false, code: 'para_overflow', reason: `主体段将达到 ${base.paras.length + bodyItems.length} 段，超过 ${FLOW_PARA_MAX} 段上限，未导入、原文未动` }
  }
  const intro = introItems.length ? trimEdges(introItems[0]!.item.text) : base.intro
  const outro = outroItems.length ? trimEdges(outroItems[0]!.item.text) : base.outro
  const paras = base.paras.slice()
  const paraIds: string[] = []
  for (const { item } of bodyItems) {
    const built = emptyFlowPara(nextParaId(paras), item.mode)
    const text = trimEdges(item.text)
    built.text = text
    if (item.mode !== 'text') {
      const source: WenshuFlowPara = { id: built.id, mode: 'text', text, slots: built.slots }
      built.slots = setParaMode(source, item.mode).slots
    }
    paras.push(built)
    paraIds.push(built.id)
  }
  return { ok: true, body: { intro, paras, outro }, paraIds }
}

export type FlowAdoptScope = 'single' | 'multi' | 'full'

export interface FlowAdoptRequest {
  scope: FlowAdoptScope
  paraIds: readonly string[]
  text: string
}

export interface FlowAdoptApply {
  ok: boolean
  code?: FlowApplyErrorCode
  reason?: string
  body?: FlowBody
}

export function applyFlowAdopt(base: FlowBody, req: FlowAdoptRequest): FlowAdoptApply {
  const chunks = splitArticleParagraphs(req.text)
  if (!chunks.length) return { ok: false, code: 'empty', reason: 'AI 范文是空的，原文未动' }
  for (const chunk of chunks) {
    if (chunk.length > FLOW_PARA_TEXT_MAX) {
      return { ok: false, code: 'text_too_long', reason: `AI 范文有段落超过单段上限 ${FLOW_PARA_TEXT_MAX} 字，原文未动` }
    }
  }
  const rewrite = (para: WenshuFlowPara, text: string): WenshuFlowPara => ({ ...para, mode: 'text', text })
  if (req.scope === 'single') {
    if (req.paraIds.length !== 1) return { ok: false, code: 'para_count_mismatch', reason: '目标段落不明确，原文未动' }
    const para = base.paras.find((p) => p.id === req.paraIds[0])
    if (!para) return { ok: false, code: 'para_missing', reason: '目标段落已变动，请重新选择后再采纳' }
    const joined = chunks.join('\n')
    if (joined.length > FLOW_PARA_TEXT_MAX) {
      return { ok: false, code: 'text_too_long', reason: `AI 范文合起来超过单段上限 ${FLOW_PARA_TEXT_MAX} 字，原文未动` }
    }
    const paras = base.paras.map((p) => (p.id === para.id ? rewrite(p, joined) : p))
    return { ok: true, body: { ...base, paras } }
  }
  if (req.scope === 'multi') {
    if (!req.paraIds.length) return { ok: false, code: 'para_count_mismatch', reason: '还没选段落，原文未动' }
    const ids = [...req.paraIds]
    if (ids.some((id) => !base.paras.some((p) => p.id === id))) {
      return { ok: false, code: 'para_missing', reason: '所选段落已变动，请重新选择后再采纳' }
    }
    if (chunks.length !== ids.length) {
      return { ok: false, code: 'para_count_mismatch', reason: `AI 范文拆出 ${chunks.length} 段，与所选 ${ids.length} 段数量不一致，原文未动；可改用复制，或调整选择` }
    }
    const byId = new Map(ids.map((id, i) => [id, chunks[i]!]))
    const paras = base.paras.map((p) => (byId.has(p.id) ? rewrite(p, byId.get(p.id)!) : p))
    return { ok: true, body: { ...base, paras } }
  }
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
  if (body.length > FLOW_PARA_MAX) {
    return { ok: false, code: 'para_overflow', reason: `AI 范文拆出 ${body.length} 个主体段，超过 ${FLOW_PARA_MAX} 段上限，原文未动` }
  }
  const paras = body.map((text, index) => {
    const para = emptyFlowPara(`p${index + 1}`, 'text')
    para.text = text
    return para
  })
  return { ok: true, body: { intro, paras, outro } }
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
  const repairedTree = isMindmapDoc(tree) ? tree : repairMindmapDoc(tree)
  const usableTree = repairedTree && isMindmapDoc(repairedTree) ? repairedTree : null
  if (!usableTree && !outlineContentFits(saved.content)) return { status: 'too_long', scope: 'outline' }
  const draft = clampText(metadata.draft, FLOW_OUTLINE_DRAFT_MAX)
  const feedback: FeedbackState | null = isFeedbackState(metadata.feedback) ? metadata.feedback : null
  const topicText = clampText(metadata.topicText, FLOW_TOPIC_MAX)
  const doc = createFlowDoc(fallbackQuestionId)
  doc.outline = usableTree ?? docFromPlainText(saved.content, saved.title)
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
