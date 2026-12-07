export interface MindNode {
  id: string
  text: string
  children: MindNode[]
}

export interface MindmapDoc {
  title: string
  root: MindNode
}

export interface OutlineLike {
  title: string
  sections: { stage: string; content: string }[]
}

export interface FrameworkFeedbackLike {
  thesis: { verdict: string; comment: string }
  points: { verdict: string; comment: string }[]
  overall: string
}

export type AnnotationTone = 'good' | 'ok' | 'warn' | 'bad'

export interface NodeBinding {
  nodeId: string
  anchor: string
  scope: 'thesis' | 'point'
}

export interface FeedbackEntry extends NodeBinding {
  verdict: string
  comment: string
}

export interface FeedbackState {
  overall: string
  entries: FeedbackEntry[]
}

export interface MatchedAnnotation {
  verdict: string
  comment: string
  tone: AnnotationTone
}

export interface EditRow {
  id: string
  text: string
  depth: number
  parentId: string | null
  index: number
  childCount: number
}

export interface OutlineSnapshotState {
  doc: MindmapDoc
  draft: string
  materialIds: number[]
  topicText: string
}

export const MINDMAP_MAX_NODES = 60
export const MINDMAP_MAX_DEPTH = 8
export const NODE_TEXT_MAX = 400
export const LABEL_WRAP_WIDTH = 14
export const LABEL_MAX_LINES = 4

/**
 * 提纲正文与存储口径（P1 统一口径）：
 * - 用户可编辑正文上限 2000 字（三处共用）；
 * - 非根节点存储含类型标记【分论点/方法论/总结/中心论点】，最长标记 6 字，
 *   因此存储上限为 2006；根节点不拼标记，上限仍为 2000。
 * - MINDMAP_MAX_NODES / MINDMAP_MAX_DEPTH 语义保持不变。
 */
export const OUTLINE_ITEM_TEXT_MAX = 2000
export const OUTLINE_ITEM_MARKER_OVERHEAD_MAX = 6
export const OUTLINE_STORED_TEXT_MAX = OUTLINE_ITEM_TEXT_MAX + OUTLINE_ITEM_MARKER_OVERHEAD_MAX
export const OUTLINE_ITEM_MARKER_RE = /^【(分论点|方法论|总结|中心论点)】[ \t\u3000]*/
export type OutlineMarkerType = '分论点' | '方法论' | '总结' | '中心论点'

export function splitOutlineMarker(raw: string): { body: string; type: OutlineMarkerType | null; marked: boolean } {
  const hit = OUTLINE_ITEM_MARKER_RE.exec(raw)
  if (hit) return { body: raw.slice(hit[0].length), type: hit[1] as OutlineMarkerType, marked: true }
  return { body: raw, type: null, marked: false }
}

export function withOutlineMarker(type: string, body: string): string {
  return `【${type}】${body}`
}

export function checkOutlineItemBody(body: string): string | null {
  if (body.length <= OUTLINE_ITEM_TEXT_MAX) return null
  return `单条提纲最多 ${OUTLINE_ITEM_TEXT_MAX} 字，当前 ${body.length} 字。请删减后再保存；草稿没有被截断。`
}

export function checkOutlineStoredText(stored: string): string | null {
  if (stored.length <= OUTLINE_STORED_TEXT_MAX) return null
  return `单条提纲含标记最多 ${OUTLINE_STORED_TEXT_MAX} 字，当前 ${stored.length} 字。请删减后再保存；草稿没有被截断。`
}

/** 根节点按正文上限，其余节点按含标记上限做标记感知截断（仅归一化修复用，编辑路径一律拒绝）。 */
export function clampOutlineStoredText(stored: string, root: boolean): string {
  const limit = root ? OUTLINE_ITEM_TEXT_MAX : OUTLINE_STORED_TEXT_MAX
  if (stored.length <= limit) return stored
  if (!root) {
    const hit = OUTLINE_ITEM_MARKER_RE.exec(stored)
    if (hit) {
      const body = stored.slice(hit[0].length).slice(0, OUTLINE_ITEM_TEXT_MAX)
      return withOutlineMarker(hit[1], body)
    }
  }
  return stored.slice(0, limit)
}

/**
 * 归一化修复：单条非法（编号不安全/重复、超深、超长）只丢该子树，
 * 其余有效节点全部保留；根节点超长做截断以保住整树。
 * 全部无可用节点或根非法时返回 null，由调用方决定回退（不静默吞整树由调用方显式处理）。
 */
export function repairMindmapDoc(value: unknown): MindmapDoc | null {
  if (!value || typeof value !== 'object') return null
  const src = value as { title?: unknown; root?: unknown }
  const title = typeof src.title === 'string' ? src.title.slice(0, 400) : ''
  const rootSrc = src.root
  if (!rootSrc || typeof rootSrc !== 'object') return null
  const rootCandidate = rootSrc as { id?: unknown; text?: unknown; children?: unknown }
  if (typeof rootCandidate.id !== 'string' || !isSafeNodeId(rootCandidate.id)) return null
  if (typeof rootCandidate.text !== 'string') return null
  const seen = new Set<string>()
  let count = 0
  const walk = (node: unknown, depth: number, isRoot: boolean): MindNode | null => {
    if (!node || typeof node !== 'object') return null
    const candidate = node as { id?: unknown; text?: unknown; children?: unknown }
    if (typeof candidate.id !== 'string' || !isSafeNodeId(candidate.id) || seen.has(candidate.id)) return null
    if (typeof candidate.text !== 'string' || !Array.isArray(candidate.children) || depth > MINDMAP_MAX_DEPTH) return null
    const limit = isRoot ? OUTLINE_ITEM_TEXT_MAX : OUTLINE_STORED_TEXT_MAX
    if (candidate.text.length > limit) {
      if (!isRoot) return null
    }
    if (count >= MINDMAP_MAX_NODES) return null
    seen.add(candidate.id)
    count += 1
    const text = isRoot ? clampOutlineStoredText(candidate.text, true) : candidate.text
    const out: MindNode = { id: candidate.id, text, children: [] }
    for (const child of candidate.children) {
      if (count >= MINDMAP_MAX_NODES) break
      const fixed = walk(child, depth + 1, false)
      if (fixed) out.children.push(fixed)
    }
    return out
  }
  const root = walk(rootSrc, 0, true)
  if (!root) return null
  return { title, root }
}

export const TONE_CHIP_CLASS: Record<AnnotationTone, string> = {
  good: 'bg-success/10 text-success',
  ok: 'bg-ink/[0.06] text-ink-soft',
  warn: 'bg-warn/10 text-warn',
  bad: 'bg-danger/10 text-danger',
}

export const TONE_BORDER_CLASS: Record<AnnotationTone, string> = {
  good: 'border-success',
  ok: 'border-line',
  warn: 'border-warn',
  bad: 'border-danger',
}

const NODE_ID_PATTERN = /^n\d{1,4}$/

function isSafeNodeId(id: string): boolean {
  return NODE_ID_PATTERN.test(id)
}

function clampText(text: string): string {
  return text.replace(/[\r\n\t]+/g, ' ').slice(0, NODE_TEXT_MAX)
}

function cloneDoc(doc: MindmapDoc): MindmapDoc {
  const walk = (node: MindNode): MindNode => ({
    id: node.id,
    text: node.text,
    children: node.children.map(walk),
  })
  return { title: doc.title, root: walk(doc.root) }
}

function walkNodes(node: MindNode, visit: (node: MindNode, parent: MindNode | null, depth: number) => void, parent: MindNode | null = null, depth = 0): void {
  visit(node, parent, depth)
  for (const child of node.children) walkNodes(child, visit, node, depth + 1)
}

function findWithParent(doc: MindmapDoc, id: string): { node: MindNode; parent: MindNode | null } | null {
  let found: { node: MindNode; parent: MindNode | null } | null = null
  walkNodes(doc.root, (node, parent) => {
    if (!found && node.id === id) found = { node, parent }
  })
  return found
}

function maxIdNumber(doc: MindmapDoc): number {
  let max = 0
  walkNodes(doc.root, (node) => {
    const value = Number(node.id.slice(1))
    if (Number.isFinite(value) && value > max) max = value
  })
  return max
}

function renumberIds(doc: MindmapDoc): MindmapDoc {
  let counter = 0
  walkNodes(doc.root, (node) => {
    node.id = `n${counter}`
    counter += 1
  })
  return doc
}

export function createDoc(options: { title?: string; thesis?: string } = {}): MindmapDoc {
  return {
    title: clampText(options.title ?? ''),
    root: { id: 'n0', text: clampText(options.thesis ?? ''), children: [] },
  }
}

export function countNodes(doc: MindmapDoc): number {
  let count = 0
  walkNodes(doc.root, () => {
    count += 1
  })
  return count
}

export function findNode(doc: MindmapDoc, id: string): MindNode | null {
  return findWithParent(doc, id)?.node ?? null
}

export function setText(doc: MindmapDoc, id: string, text: string): MindmapDoc | null {
  const found = findWithParent(doc, id)
  if (!found) return null
  const next = cloneDoc(doc)
  const target = findWithParent(next, id)
  if (!target) return null
  target.node.text = clampText(text)
  return next
}

export function addChild(doc: MindmapDoc, parentId: string, text = ''): { doc: MindmapDoc; node: MindNode } | null {
  const found = findWithParent(doc, parentId)
  if (!found) return null
  if (countNodes(doc) >= MINDMAP_MAX_NODES) return null
  let depth = 0
  walkNodes(doc.root, (node, _parent, nodeDepth) => {
    if (node.id === parentId) depth = nodeDepth
  })
  if (depth >= MINDMAP_MAX_DEPTH) return null
  const next = cloneDoc(doc)
  const target = findWithParent(next, parentId)
  if (!target) return null
  const node: MindNode = { id: `n${maxIdNumber(next) + 1}`, text: clampText(text), children: [] }
  target.node.children.push(node)
  return { doc: next, node }
}

export function removeNode(doc: MindmapDoc, id: string): MindmapDoc | null {
  const found = findWithParent(doc, id)
  if (!found || !found.parent) return null
  const next = cloneDoc(doc)
  const target = findWithParent(next, id)
  if (!target || !target.parent) return null
  target.parent.children = target.parent.children.filter((child) => child.id !== id)
  return next
}

export function moveNode(doc: MindmapDoc, id: string, delta: number): MindmapDoc | null {
  const found = findWithParent(doc, id)
  if (!found || !found.parent || !Number.isInteger(delta) || delta === 0) return null
  const siblings = found.parent.children
  const from = siblings.findIndex((child) => child.id === id)
  const to = from + delta
  if (from < 0 || to < 0 || to >= siblings.length) return null
  const next = cloneDoc(doc)
  const target = findWithParent(next, id)
  if (!target || !target.parent) return null
  const list = target.parent.children
  const [moved] = list.splice(from, 1)
  list.splice(to, 0, moved)
  return next
}

export function flattenText(node: MindNode): string {
  const text = node.text.trim()
  const parts = node.children.map((child) => flattenText(child)).filter(Boolean)
  if (!parts.length) return text
  return text ? `${text}：${parts.join('；')}` : parts.join('；')
}

export function docToPlainText(doc: MindmapDoc): string {
  const lines: string[] = []
  const walk = (node: MindNode, depth: number) => {
    lines.push(`${'  '.repeat(depth)}${node.text.trim()}`.trimEnd())
    for (const child of node.children) walk(child, depth + 1)
  }
  walk(doc.root, 0)
  return lines.join('\n')
}

export function docFromPlainText(content: string, title = ''): MindmapDoc {
  const rows = content
    .split(/\r?\n/)
    .map((line) => {
      const indent = line.match(/^ */)![0].length
      return { depth: Math.floor(indent / 2), text: line.trim() }
    })
    .filter((row) => row.text)
  const doc = createDoc({ title })
  if (!rows.length) return doc
  doc.root.text = clampText(rows[0].text)
  const stack: MindNode[] = [doc.root]
  for (const row of rows.slice(1)) {
    const depth = Math.min(row.depth, stack.length)
    const parent = stack[Math.max(0, depth - 1)] ?? doc.root
    const node: MindNode = { id: '', text: clampText(row.text), children: [] }
    parent.children.push(node)
    stack.length = depth + 1
    stack[depth] = node
    if (countNodes(doc) >= MINDMAP_MAX_NODES) break
  }
  return renumberIds(doc)
}

export function extractThesis(outline: OutlineLike): string {
  const intro = outline.sections.find((section) => /引论|开头|立论|中心|破题/.test(section.stage)) ?? outline.sections[0]
  const content = intro?.content.trim() ?? ''
  const match = content.match(/(?:中心论点|中心立意|总论点|论点|立意)[:：]\s*([\s\S]+)$/)
  if (match) return clampText(match[1].trim())
  const colon = Math.min(...[content.indexOf('：'), content.indexOf(':')].filter((index) => index >= 0), content.length)
  return clampText(colon < content.length - 1 ? content.slice(colon + 1).trim() : content)
}

export function outlineToDoc(outline: OutlineLike): MindmapDoc {
  let doc = createDoc({ title: outline.title, thesis: extractThesis(outline) })
  for (const section of outline.sections) {
    const stage = section.stage.trim()
    const content = section.content.trim()
    const branch = addChild(doc, doc.root.id, stage || content)
    if (!branch) break
    doc = branch.doc
    if (stage && content) {
      const leaf = addChild(doc, branch.node.id, content)
      if (!leaf) break
      doc = leaf.doc
    }
  }
  return doc
}

export function docFromLines(draft: string, title = ''): MindmapDoc {
  const lines = draft
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  let doc = createDoc({ title, thesis: lines[0] ?? '' })
  for (const line of lines.slice(1)) {
    const added = addChild(doc, doc.root.id, line)
    if (!added) break
    doc = added.doc
  }
  return doc
}

export function docToFrameworkInput(doc: MindmapDoc): { thesis: string; points: string[] } {
  return {
    thesis: doc.root.text.trim(),
    points: doc.root.children.map((child) => flattenText(child)),
  }
}

export function makeBindings(doc: MindmapDoc): NodeBinding[] {
  const bindings: NodeBinding[] = [{ nodeId: doc.root.id, anchor: doc.root.text.trim(), scope: 'thesis' }]
  for (const child of doc.root.children) {
    bindings.push({ nodeId: child.id, anchor: flattenText(child), scope: 'point' })
  }
  return bindings
}

export function snapshotOf(state: OutlineSnapshotState): string {
  return JSON.stringify([
    docToPlainText(state.doc),
    state.doc.title,
    state.draft,
    [...state.materialIds].sort(),
    state.topicText,
  ])
}

export function verdictTone(verdict: string): AnnotationTone {
  const value = verdict.trim()
  if (/亮点|贴合|可行|成立|出彩/.test(value)) return 'good'
  if (/需重写|不成立|偏题|离题|严重|跑题/.test(value)) return 'bad'
  if (/调整|修改|重写|欠缺|不足|待定|存疑|补充/.test(value)) return 'warn'
  return 'ok'
}

export function feedbackFromApi(feedback: FrameworkFeedbackLike, bindings: NodeBinding[]): FeedbackState {
  const entries: FeedbackEntry[] = []
  const thesis = bindings.find((binding) => binding.scope === 'thesis')
  entries.push({
    nodeId: thesis?.nodeId ?? '',
    anchor: thesis?.anchor ?? '',
    scope: 'thesis',
    verdict: feedback.thesis.verdict,
    comment: feedback.thesis.comment,
  })
  const points = bindings.filter((binding) => binding.scope === 'point')
  feedback.points.forEach((point, index) => {
    const binding = points[index]
    entries.push({
      nodeId: binding?.nodeId ?? '',
      anchor: binding?.anchor ?? '',
      scope: 'point',
      verdict: point.verdict,
      comment: point.comment,
    })
  })
  return { overall: feedback.overall, entries }
}

export function matchFeedback(doc: MindmapDoc, state: FeedbackState): { matched: Record<string, MatchedAnnotation>; unmatched: FeedbackEntry[] } {
  const matched: Record<string, MatchedAnnotation> = {}
  const unmatched: FeedbackEntry[] = []
  for (const entry of state.entries) {
    const node = entry.nodeId ? findNode(doc, entry.nodeId) : null
    const anchor = node ? (entry.scope === 'thesis' ? node.text.trim() : flattenText(node)) : ''
    if (node && anchor === entry.anchor) {
      matched[entry.nodeId] = { verdict: entry.verdict, comment: entry.comment, tone: verdictTone(entry.verdict) }
    } else {
      unmatched.push(entry)
    }
  }
  return { matched, unmatched }
}

export function tonesOf(matched: Record<string, MatchedAnnotation>): Record<string, AnnotationTone> {
  const tones: Record<string, AnnotationTone> = {}
  for (const [id, annotation] of Object.entries(matched)) tones[id] = annotation.tone
  return tones
}

export function flattenForEdit(doc: MindmapDoc): EditRow[] {
  const rows: EditRow[] = []
  const walk = (node: MindNode, depth: number, parentId: string | null) => {
    node.children.forEach((child, index) => {
      rows.push({ id: child.id, text: child.text, depth, parentId: node.id, index, childCount: child.children.length })
      walk(child, depth + 1, child.id)
    })
  }
  rows.push({ id: doc.root.id, text: doc.root.text, depth: 0, parentId: null, index: 0, childCount: doc.root.children.length })
  walk(doc.root, 1, doc.root.id)
  return rows
}

const LABEL_REPLACEMENTS: Record<string, string> = {
  '"': '”',
  "'": '’',
  '\\': '＼',
  '`': '＇',
  '<': '〈',
  '>': '〉',
  '&': '＆',
  ';': '；',
  '(': '（',
  ')': '）',
  '[': '【',
  ']': '】',
  '{': '｛',
  '}': '｝',
  '#': '＃',
  '|': '｜',
}

export function sanitizeLabel(text: string): string {
  const cleaned = Array.from(text.slice(0, 240))
    .map((char) => {
      if (char.charCodeAt(0) < 0x20 || char.charCodeAt(0) === 0x7f) return ' '
      return LABEL_REPLACEMENTS[char] ?? char
    })
    .join('')
    .trim()
  return cleaned
}

export function wrapLabel(text: string, width = LABEL_WRAP_WIDTH, maxLines = LABEL_MAX_LINES): string {
  const chars = Array.from(text)
  if (!chars.length) return '…'
  const lines: string[] = []
  for (let index = 0; index < chars.length && lines.length < maxLines; index += width) {
    lines.push(chars.slice(index, index + width).join(''))
  }
  if (chars.length > width * maxLines) {
    const lastIndex = lines.length - 1
    lines[lastIndex] = `${Array.from(lines[lastIndex]).slice(0, width - 1).join('')}…`
  }
  return lines.join('<br/>')
}

const TONE_CLASS: Record<AnnotationTone, string> = {
  good: 'a-good',
  ok: 'a-ok',
  warn: 'a-warn',
  bad: 'a-bad',
}

const TONE_CLASSDEF: Record<AnnotationTone, string> = {
  good: 'fill:#e9f1e6,stroke:#177a46,stroke-width:3px,color:#141413',
  ok: 'fill:#efece2,stroke:#5e5d59,stroke-width:2px,color:#141413',
  warn: 'fill:#f6ecd8,stroke:#8a5b11,stroke-width:3px,color:#141413',
  bad: 'fill:#f6e4e4,stroke:#b53333,stroke-width:3px,color:#141413',
}

const TONE_ORDER: AnnotationTone[] = ['good', 'ok', 'warn', 'bad']

export function buildMindmapSource(doc: MindmapDoc, tones: Record<string, AnnotationTone> = {}): string {
  const nodes: MindNode[] = []
  walkNodes(doc.root, (node) => {
    nodes.push(node)
  })
  for (const node of nodes) {
    if (!isSafeNodeId(node.id)) throw new Error(`导图节点编号不安全：${node.id}`)
  }
  const lines: string[] = ['flowchart LR']
  for (const node of nodes) {
    lines.push(`${node.id}["${wrapLabel(sanitizeLabel(node.text))}"]`)
  }
  for (const node of nodes) {
    for (const child of node.children) lines.push(`${node.id} --> ${child.id}`)
  }
  for (const tone of TONE_ORDER) lines.push(`classDef ${TONE_CLASS[tone]} ${TONE_CLASSDEF[tone]}`)
  for (const tone of TONE_ORDER) {
    const ids = nodes.filter((node) => tones[node.id] === tone).map((node) => node.id)
    if (ids.length) lines.push(`class ${ids.join(',')} ${TONE_CLASS[tone]}`)
  }
  return lines.join('\n')
}

const SAFE_LABEL = /^(?:[^"'`\\<>;()[\]{}#&]|<br\/>)*$/

export function isSafeMindmapSource(source: string): boolean {
  if (!source || source.length > 20000) return false
  if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(source)) return false
  if (source.includes('\\')) return false
  const lines = source.split('\n')
  if (lines.length > 400) return false
  let header = false
  let nodeLines = 0
  let edgeLines = 0
  let classDefs = 0
  for (const line of lines) {
    if (/^flowchart (?:TB|TD|BT|RL|LR)$/.test(line)) {
      header = true
      continue
    }
    const node = /^n\d{1,4}\["([\s\S]*)"\]$/.exec(line)
    if (node) {
      if (!SAFE_LABEL.test(node[1])) return false
      nodeLines += 1
      continue
    }
    if (/^n\d{1,4} --> n\d{1,4}$/.test(line)) {
      edgeLines += 1
      continue
    }
    if (/^classDef a-(?:good|ok|warn|bad) fill:#[0-9a-f]{6},stroke:#[0-9a-f]{6},stroke-width:[0-9]+px,color:#[0-9a-f]{6}$/.test(line)) {
      classDefs += 1
      continue
    }
    if (/^class (?:n\d{1,4},)*n\d{1,4} a-(?:good|ok|warn|bad)$/.test(line)) continue
    return false
  }
  return header && nodeLines >= 1 && nodeLines <= 120 && edgeLines <= 160 && classDefs <= 4
}

export function isMindmapDoc(value: unknown): value is MindmapDoc {
  if (!value || typeof value !== 'object') return false
  const doc = value as { title?: unknown; root?: unknown }
  if (typeof doc.title !== 'string' || doc.title.length > 400) return false
  const seen = new Set<string>()
  let count = 0
  let ok = true
  const walk = (node: unknown, depth: number): void => {
    if (!ok || !node || typeof node !== 'object') {
      ok = false
      return
    }
    const candidate = node as { id?: unknown; text?: unknown; children?: unknown }
    if (typeof candidate.id !== 'string' || !isSafeNodeId(candidate.id) || seen.has(candidate.id)) {
      ok = false
      return
    }
    const storedLimit = depth === 0 ? OUTLINE_ITEM_TEXT_MAX : OUTLINE_STORED_TEXT_MAX
    if (typeof candidate.text !== 'string' || candidate.text.length > storedLimit) {
      ok = false
      return
    }
    if (!Array.isArray(candidate.children) || depth > MINDMAP_MAX_DEPTH) {
      ok = false
      return
    }
    seen.add(candidate.id)
    count += 1
    if (count > MINDMAP_MAX_NODES) {
      ok = false
      return
    }
    for (const child of candidate.children) walk(child, depth + 1)
  }
  walk(doc.root, 0)
  return ok && count >= 1
}

export function isFeedbackState(value: unknown): value is FeedbackState {
  if (!value || typeof value !== 'object') return false
  const state = value as { overall?: unknown; entries?: unknown }
  if (typeof state.overall !== 'string' || !Array.isArray(state.entries) || state.entries.length > 40) return false
  return state.entries.every((entry: unknown) => {
    if (!entry || typeof entry !== 'object') return false
    const item = entry as { nodeId?: unknown; anchor?: unknown; scope?: unknown; verdict?: unknown; comment?: unknown }
    return (
      typeof item.nodeId === 'string' &&
      typeof item.anchor === 'string' &&
      (item.scope === 'thesis' || item.scope === 'point') &&
      typeof item.verdict === 'string' &&
      typeof item.comment === 'string'
    )
  })
}
