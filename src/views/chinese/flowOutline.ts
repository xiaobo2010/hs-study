import {
  checkOutlineItemBody,
  checkOutlineStoredText,
  createDoc,
  extractThesis,
  flattenText,
  matchFeedback,
  MINDMAP_MAX_NODES,
  moveNode,
  OUTLINE_ITEM_TEXT_MAX,
  OUTLINE_STORED_TEXT_MAX,
  splitOutlineMarker,
  withOutlineMarker,
  type FeedbackState,
  type MindmapDoc,
  type MindNode,
} from './outlineMindmap'

export { OUTLINE_ITEM_TEXT_MAX, OUTLINE_STORED_TEXT_MAX }
import {
  emptyFlowPara,
  FLOW_PARA_MAX,
  flowFullText,
  nextParaId,
} from './compositionFlow'
import type { WenshuFlowDoc, WenshuFlowPara } from './wenshuTypes'

export const OUTLINE_ITEM_TYPES = ['分论点', '方法论', '总结', '中心论点'] as const
export type OutlineItemType = (typeof OUTLINE_ITEM_TYPES)[number]

/**
 * 用户正文上限与存储含标记上限统一口径：正文 2000 字，存储含标记 2006 字。
 * 编辑/改类型/导入三处共用 outlineMindmap 的同一套 check/parse/withMarker/clamp。
 */
export const OUTLINE_ITEM_MARKER = '【'
const CENTER_TEXT = /^(?:中心论点|总论点|中心立意|立意)[：:]\s*/

export interface FlowOutlineItem {
  id: string
  type: OutlineItemType
  /** 展示 / 编辑用正文；新增条目不会把类型标记混进正文。 */
  text: string
  /** MindmapDoc 里真实保存的节点文字。 */
  rawText: string
  /** 是否带显式类型标记（旧数据通常没有）。 */
  marked: boolean
  /** 中心论点固定在 root，不参与上下移动。 */
  root: boolean
  /** 旧版层级里的子节点数量；不会在列表编辑时被静默丢弃。 */
  childCount: number
}

export interface FlowOutlineMutation {
  doc: MindmapDoc
  changed: boolean
  error?: string
}

function clampType(value: unknown): OutlineItemType | null {
  return (OUTLINE_ITEM_TYPES as readonly string[]).includes(String(value))
    ? (value as OutlineItemType)
    : null
}

function inferType(text: string, root: boolean): OutlineItemType {
  if (root) return '中心论点'
  const value = text.trim()
  if (CENTER_TEXT.test(value)) return '中心论点'
  if (/^(?:总结|总之|综上|收束|结尾|由此可见|因此)/.test(value)) return '总结'
  if (/^(?:方法论|方法|做法|怎么办|如何|措施|路径|策略)/.test(value)) return '方法论'
  return '分论点'
}

function parseNodeText(raw: string, root: boolean): { text: string; type: OutlineItemType; marked: boolean } {
  if (!root) {
    const hit = splitOutlineMarker(raw)
    if (hit.marked && hit.type) {
      return {
        text: hit.body,
        type: hit.type as OutlineItemType,
        marked: true,
      }
    }
  }
  return { text: raw, type: inferType(raw, root), marked: false }
}

function maxNodeNumber(doc: MindmapDoc): number {
  let max = 0
  const walk = (node: MindNode): void => {
    const value = Number(node.id.slice(1))
    if (Number.isFinite(value) && value > max) max = value
    node.children.forEach(walk)
  }
  walk(doc.root)
  return max
}

function cloneDoc(doc: MindmapDoc): MindmapDoc {
  const walk = (node: MindNode): MindNode => ({
    id: node.id,
    text: node.text,
    children: node.children.map(walk),
  })
  return { title: doc.title, root: walk(doc.root) }
}

function findNode(doc: MindmapDoc, id: string): MindNode | null {
  if (doc.root.id === id) return doc.root
  let found: MindNode | null = null
  const walk = (node: MindNode): void => {
    if (found) return
    for (const child of node.children) {
      if (child.id === id) {
        found = child
        return
      }
      walk(child)
      if (found) return
    }
  }
  walk(doc.root)
  return found
}

function findParent(doc: MindmapDoc, id: string): MindNode | null {
  let found: MindNode | null = null
  const walk = (node: MindNode): void => {
    if (found) return
    if (node.children.some((child) => child.id === id)) {
      found = node
      return
    }
    node.children.forEach(walk)
  }
  walk(doc.root)
  return found
}

function countNodes(node: MindNode): number {
  return 1 + node.children.reduce((sum, child) => sum + countNodes(child), 0)
}

function withMarker(type: OutlineItemType, text: string): string {
  return withOutlineMarker(type, text)
}

function checkText(text: string): string | null {
  return checkOutlineItemBody(text)
}

function checkStored(stored: string): string | null {
  return checkOutlineStoredText(stored)
}

/** 有序条目：中心论点在前，其后是 root 下的顶层条目。 */
export function outlineItems(doc: MindmapDoc): FlowOutlineItem[] {
  const root = parseNodeText(doc.root.text, true)
  const out: FlowOutlineItem[] = [{
    id: doc.root.id,
    type: '中心论点',
    text: root.text,
    rawText: doc.root.text,
    marked: false,
    root: true,
    childCount: doc.root.children.length,
  }]
  for (const child of doc.root.children) {
    const parsed = parseNodeText(child.text, false)
    out.push({
      id: child.id,
      type: parsed.type,
      text: parsed.text,
      rawText: child.text,
      marked: parsed.marked,
      root: false,
      childCount: child.children.length,
    })
  }
  return out
}

export function outlineItemTexts(doc: MindmapDoc, type?: OutlineItemType): string[] {
  return outlineItems(doc)
    .filter((item) => (type ? item.type === type : item.type !== '中心论点'))
    .map((item) => item.text.trim())
    .filter(Boolean)
}

/** 给 AI 的框架输入：去掉类型标记，旧层级用「：」串起来，不丢子节点。 */
export function outlineFrameworkInput(doc: MindmapDoc): { thesis: string; points: string[] } {
  const items = outlineItems(doc)
  const center = items.find((item) => item.root)?.text.trim() ?? ''
  const points = items
    .filter((item) => !item.root)
    .map((item) => {
      const node = findNode(doc, item.id)
      if (!node) return item.text.trim()
      return [item.text.trim(), ...node.children.map((child) => flattenText(child))]
        .filter(Boolean)
        .join('；')
    })
    .filter(Boolean)
  return { thesis: center, points }
}

export function hasOutlineContent(doc: MindmapDoc): boolean {
  return Boolean(doc.root.text.trim() || doc.root.children.length)
}

/** 草稿整理：首行中心论点，其余每行一条；超限直接拒收，不截断。 */
export function docFromOutlineDraft(draft: string, title = ''): FlowOutlineMutation {
  const lines = String(draft || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  if (!lines.length) return { doc: createDoc({ title }), changed: false, error: '草稿还是空的。' }
  if (lines.length > MINDMAP_MAX_NODES) {
    return {
      doc: createDoc({ title }),
      changed: false,
      error: `草稿有 ${lines.length} 条，超过提纲 ${MINDMAP_MAX_NODES} 条上限；未替换，原文未动。`,
    }
  }
  const tooLong = lines.find((line) => checkText(line))
  if (tooLong) {
    return {
      doc: createDoc({ title }),
      changed: false,
      error: `有一行 ${tooLong.length} 字，超过单条 ${OUTLINE_ITEM_TEXT_MAX} 字上限；未替换，原文未动。`,
    }
  }
  const doc = createDoc({ title })
  doc.root.text = lines[0]!
  lines.slice(1).forEach((line, index) => {
    doc.root.children.push({ id: `n${index + 1}`, text: line, children: [] })
  })
  return { doc, changed: true }
}

export interface OutlineSectionLike {
  stage: string
  content: string
}

function typeForStage(stage: string): OutlineItemType {
  if (/总结|结尾|收束|升华/.test(stage)) return '总结'
  if (/方法|怎么办|措施|路径|策略|做法/.test(stage)) return '方法论'
  return '分论点'
}

/** AI 大纲 / 旧大纲段落转成有序条目：中心论点仍在 root，其余保留每段原文。单条超限只丢该条，不清空整树。 */
export function docFromOutlineSections(title: string, sections: readonly OutlineSectionLike[]): MindmapDoc {
  const doc = createDoc({ title })
  const centerIndex = sections.findIndex((section) => /引论|开头|立论|破题|中心/.test(section.stage))
  if (centerIndex >= 0) {
    const center = sections[centerIndex]!
    const thesis = extractThesis({ title, sections: sections as { stage: string; content: string }[] })
    const centerText = (thesis || center.content.trim()).slice(0, OUTLINE_ITEM_TEXT_MAX)
    doc.root.text = centerText
  }
  let nextId = 1
  sections.forEach((section, index) => {
    if (index === centerIndex) return
    if (1 + doc.root.children.length >= MINDMAP_MAX_NODES) return
    const content = section.content.trim()
    const text = content || section.stage.trim()
    if (!text) return
    const type = typeForStage(section.stage)
    if (type === '中心论点') return
    if (checkText(text)) return
    const stored = withMarker(type, text)
    if (checkStored(stored)) return
    doc.root.children.push({ id: `n${nextId}`, text: stored, children: [] })
    nextId += 1
  })
  return doc
}

export function addOutlineItem(doc: MindmapDoc, type: OutlineItemType): FlowOutlineMutation & { id?: string } {
  if (type === '中心论点') {
    if (doc.root.text.trim()) {
      return { doc, changed: false, error: '中心论点已经写在上方，直接改那一条即可。' }
    }
    return { doc, changed: false, id: doc.root.id }
  }
  if (countNodes(doc.root) >= MINDMAP_MAX_NODES) {
    return { doc, changed: false, error: `提纲最多 ${MINDMAP_MAX_NODES} 条，先删掉不用的再新增。` }
  }
  const next = cloneDoc(doc)
  const id = `n${maxNodeNumber(next) + 1}`
  next.root.children.push({ id, text: withMarker(type, ''), children: [] })
  return { doc: next, changed: true, id }
}

export function updateOutlineItemText(doc: MindmapDoc, id: string, text: string): FlowOutlineMutation {
  const node = findNode(doc, id)
  if (!node) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  if (node.text === text) return { doc, changed: false }
  const isRoot = doc.root.id === id
  // 口径统一：先按用户正文上限校验，再按存储含标记上限校验；任一超限都保留原稿并报错。
  const issue = checkText(text)
  if (issue) return { doc, changed: false, error: issue }
  const parsed = isRoot ? null : parseNodeText(node.text, false)
  const stored = isRoot ? text : parsed!.marked ? withMarker(parsed!.type, text) : text
  const storedIssue = checkStored(stored)
  if (storedIssue) return { doc, changed: false, error: storedIssue }
  const next = cloneDoc(doc)
  const target = findNode(next, id)
  if (!target) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  target.text = stored
  return { doc: next, changed: true }
}

export function updateOutlineItemType(doc: MindmapDoc, id: string, type: OutlineItemType): FlowOutlineMutation {
  if (doc.root.id === id) {
    return type === '中心论点' ? { doc, changed: false } : { doc, changed: false, error: '中心论点固定在第一条，不能改成其他类型。' }
  }
  if (type === '中心论点') {
    return { doc, changed: false, error: '中心论点固定在第一条；把这条改成中心论点会多出一个中心，先改第一条。' }
  }
  const node = findNode(doc, id)
  if (!node) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  const parsed = parseNodeText(node.text, false)
  if (parsed.type === type && parsed.marked) return { doc, changed: false }
  const bodyIssue = checkText(parsed.text)
  if (bodyIssue) return { doc, changed: false, error: bodyIssue }
  const stored = withMarker(type, parsed.text)
  const storedIssue = checkStored(stored)
  if (storedIssue) return { doc, changed: false, error: storedIssue }
  const next = cloneDoc(doc)
  const target = findNode(next, id)
  if (!target) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  target.text = stored
  return { doc: next, changed: true }
}

export function removeOutlineItem(doc: MindmapDoc, id: string): FlowOutlineMutation {
  if (doc.root.id === id) {
    if (!doc.root.text && !doc.root.children.length) return { doc, changed: false }
    const next = cloneDoc(doc)
    next.root.text = ''
    return { doc: next, changed: true }
  }
  const parent = findParent(doc, id)
  if (!parent) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  const next = cloneDoc(doc)
  const nextParent = findParent(next, id)
  if (!nextParent) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  const index = nextParent.children.findIndex((child) => child.id === id)
  if (index < 0) return { doc, changed: false, error: '这条提纲已经不存在，刷新后再改。' }
  nextParent.children.splice(index, 1)
  return { doc: next, changed: true }
}

export function moveOutlineItem(doc: MindmapDoc, id: string, delta: number): FlowOutlineMutation {
  if (doc.root.id === id) return { doc, changed: false }
  const next = moveNode(doc, id, delta)
  return next ? { doc: next, changed: true } : { doc, changed: false }
}

export function outlineItemById(doc: MindmapDoc, id: string): FlowOutlineItem | null {
  return outlineItems(doc).find((item) => item.id === id) ?? null
}

export function outlineLegacyChildCount(doc: MindmapDoc): number {
  return doc.root.children.reduce((sum, child) => sum + child.children.length, 0)
}

export interface OutlineAutofillResult {
  doc: WenshuFlowDoc
  filled: number
  skipped: string[]
}

function normalized(text: string): string {
  return text.replace(/\s+/g, '')
}

function alreadyPresent(doc: WenshuFlowDoc, text: string): boolean {
  const value = normalized(text)
  if (!value) return true
  if (normalized(flowFullText(doc)).includes(value)) return true
  return normalized(doc.claim).includes(value)
}

/**
 * 进入写作步时把提纲里的论点补进空白主体段；只填空字段，覆盖已有正文一律不动。
 * 同一份草稿重复调用不会重复追加（已出现在全文里的论点会跳过）。
 */
export function autofillFlowFromOutline(doc: WenshuFlowDoc): OutlineAutofillResult {
  let next = doc
  let filled = 0
  const skipped: string[] = []
  const items = outlineItems(doc.outline)
  const center = items.find((item) => item.type === '中心论点' && item.text.trim())?.text.trim() ?? ''
  if (center && !next.claim.trim()) {
    next = { ...next, claim: center }
    filled += 1
  }

  const argumentsList = items
    .filter((item) => !item.root && (item.type === '分论点' || item.type === '方法论'))
    .map((item) => item.text.trim())
    .filter(Boolean)

  for (const argument of argumentsList) {
    if (alreadyPresent(next, argument)) continue
    let index = next.paras.findIndex((para) => para.mode === 'text' && !para.text.trim())
    if (index < 0) {
      if (next.paras.length >= FLOW_PARA_MAX) {
        skipped.push(argument)
        continue
      }
      const para = emptyFlowPara(nextParaId(next.paras), 'text')
      next = { ...next, paras: [...next.paras, para] }
      index = next.paras.length - 1
    }
    const paras: WenshuFlowPara[] = next.paras.map((para, i) => (
      i === index ? { ...para, mode: 'text', text: argument } : para
    ))
    next = { ...next, paras }
    filled += 1
  }

  const summary = items.find((item) => !item.root && item.type === '总结')?.text.trim() ?? ''
  if (summary && !next.outro.trim() && !alreadyPresent(next, summary)) {
    next = { ...next, outro: summary }
    filled += 1
  }

  return { doc: next, filled, skipped }
}

export function feedbackForOutline(doc: MindmapDoc, feedback: FeedbackState | null): {
  matched: Record<string, { verdict: string; comment: string; tone: 'good' | 'ok' | 'warn' | 'bad' }>
  unmatched: FeedbackState['entries']
} {
  if (!feedback) return { matched: {}, unmatched: [] }
  // 这里只依赖现有节点 id / 文本锚点；导图被改过的旧点评会进入 unmatched。
  return matchFeedback(doc, feedback)
}

export function isOutlineItemType(value: unknown): value is OutlineItemType {
  return clampType(value) !== null
}
