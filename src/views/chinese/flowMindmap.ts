import {
  flattenText,
  sanitizeLabel,
  wrapLabel,
  type AnnotationTone,
  type MindmapDoc,
  type MindNode,
} from './outlineMindmap'

export type MapDirection = 'LR' | 'TB'

export interface MapPlan {
  compact: boolean
  direction: MapDirection
  wrapWidth: number
  maxLines: number
}

export const FULL_WRAP_WIDTH = 14
export const FULL_MAX_LINES = 4
export const COMPACT_WRAP_WIDTH = 18
export const COMPACT_MAX_LINES = 5

export const MAP_MIN_ZOOM = 0.15
export const MAP_MAX_ZOOM = 3
export const MAP_READABLE_SCALE = 0.65

const CHAR_W = 15
const LINE_H = 19
const NODE_PAD_X = 26
const NODE_PAD_Y = 20
const GAP_X = 44
const GAP_Y = 22
const FULL_BIAS = 0.92

const NODE_ID_PATTERN = /^n\d{1,4}$/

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

export interface MapStats {
  nodes: number
  branches: number
  depth: number
  chars: number
  widestLevel: number
}

function walk(node: MindNode, depth: number, visit: (node: MindNode, depth: number) => void): void {
  visit(node, depth)
  for (const child of node.children) walk(child, depth + 1, visit)
}

function levelCounts(doc: MindmapDoc): number[] {
  const levels: number[] = []
  walk(doc.root, 0, (_node, depth) => {
    levels[depth] = (levels[depth] ?? 0) + 1
  })
  return levels
}

export function mapStats(doc: MindmapDoc): MapStats {
  let nodes = 0
  let depth = 0
  let chars = 0
  walk(doc.root, 0, (node, nodeDepth) => {
    nodes += 1
    if (nodeDepth > depth) depth = nodeDepth
    chars += Array.from(node.text).length
  })
  for (const child of doc.root.children) chars += Array.from(flattenText(child)).length
  const levels = levelCounts(doc)
  return { nodes, branches: doc.root.children.length, depth, chars, widestLevel: Math.max(...levels, 1) }
}

function nodeBox(text: string, plan: MapPlan): { w: number; h: number } {
  const chars = Math.max(1, Array.from(text).length)
  const lines = Math.max(1, Math.min(plan.maxLines, Math.ceil(chars / plan.wrapWidth)))
  return { w: plan.wrapWidth * CHAR_W + NODE_PAD_X, h: lines * LINE_H + NODE_PAD_Y }
}

function planTexts(doc: MindmapDoc, plan: MapPlan): string[] {
  if (!plan.compact) {
    const texts: string[] = []
    walk(doc.root, 0, (node) => texts.push(node.text))
    return texts
  }
  return [doc.root.text, ...doc.root.children.map((child) => flattenText(child))]
}

export function estMapBox(doc: MindmapDoc, plan: MapPlan): { w: number; h: number } {
  const texts = planTexts(doc, plan)
  let maxW = 0
  let maxH = 0
  for (const text of texts) {
    const box = nodeBox(text, plan)
    if (box.w > maxW) maxW = box.w
    if (box.h > maxH) maxH = box.h
  }
  const levels = plan.compact ? (texts.length > 1 ? 2 : 1) : mapStats(doc).depth + 1
  const widest = plan.compact ? Math.max(1, doc.root.children.length) : mapStats(doc).widestLevel
  const levelSpanX = levels * (maxW + GAP_X)
  const levelSpanY = levels * (maxH + GAP_Y)
  const wideSpanX = widest * (maxW + GAP_X)
  const wideSpanY = widest * (maxH + GAP_Y)
  return plan.direction === 'LR' ? { w: levelSpanX, h: wideSpanY } : { w: wideSpanX, h: levelSpanY }
}

export function planMapLayout(doc: MindmapDoc, boxW = 1080, boxH = 560): MapPlan {
  const width = boxW > 0 ? boxW : 1080
  const height = boxH > 0 ? boxH : 560
  let best: { plan: MapPlan; score: number } | null = null
  for (const compact of [false, true]) {
    for (const direction of ['LR', 'TB'] as MapDirection[]) {
      const plan: MapPlan = {
        compact,
        direction,
        wrapWidth: compact ? COMPACT_WRAP_WIDTH : FULL_WRAP_WIDTH,
        maxLines: compact ? COMPACT_MAX_LINES : FULL_MAX_LINES,
      }
      const box = estMapBox(doc, plan)
      const score = Math.max(box.w / width, box.h / height) * (compact ? 1 : FULL_BIAS)
      if (!best || score < best.score) best = { plan, score }
    }
  }
  return best!.plan
}

export function mapEntries(doc: MindmapDoc, plan: MapPlan): { id: string; text: string }[] {
  if (!plan.compact) {
    const entries: { id: string; text: string }[] = []
    walk(doc.root, 0, (node) => entries.push({ id: node.id, text: node.text }))
    return entries
  }
  return [
    { id: doc.root.id, text: doc.root.text },
    ...doc.root.children.map((child) => ({ id: child.id, text: flattenText(child) })),
  ]
}

export function mapEdges(doc: MindmapDoc, plan: MapPlan): { from: string; to: string }[] {
  const edges: { from: string; to: string }[] = []
  if (!plan.compact) {
    walk(doc.root, 0, (node) => {
      for (const child of node.children) edges.push({ from: node.id, to: child.id })
    })
    return edges
  }
  for (const child of doc.root.children) edges.push({ from: doc.root.id, to: child.id })
  return edges
}

export function buildFlowMindmapSource(doc: MindmapDoc, tones: Record<string, AnnotationTone> = {}, plan: MapPlan = planMapLayout(doc)): string {
  const entries = mapEntries(doc, plan)
  for (const entry of entries) {
    if (!NODE_ID_PATTERN.test(entry.id)) throw new Error(`导图节点编号不安全：${entry.id}`)
  }
  const lines: string[] = [`flowchart ${plan.direction}`]
  for (const entry of entries) {
    lines.push(`${entry.id}["${wrapLabel(sanitizeLabel(entry.text), plan.wrapWidth, plan.maxLines)}"]`)
  }
  for (const edge of mapEdges(doc, plan)) lines.push(`${edge.from} --> ${edge.to}`)
  for (const tone of TONE_ORDER) lines.push(`classDef ${TONE_CLASS[tone]} ${TONE_CLASSDEF[tone]}`)
  for (const tone of TONE_ORDER) {
    const ids = entries.filter((entry) => tones[entry.id] === tone).map((entry) => entry.id)
    if (ids.length) lines.push(`class ${ids.join(',')} ${TONE_CLASS[tone]}`)
  }
  return lines.join('\n')
}

export function fitMapScale(mapW: number, mapH: number, boxW: number, boxH: number): number {
  if (!(mapW > 0) || !(mapH > 0) || !(boxW > 0) || !(boxH > 0)) return 1
  const scale = Math.min(boxW / mapW, boxH / mapH)
  return Math.max(MAP_MIN_ZOOM, Math.min(MAP_MAX_ZOOM, scale))
}

export function mapStructureKey(doc: MindmapDoc, plan: MapPlan): string {
  const stats = mapStats(doc)
  return JSON.stringify([stats.nodes, stats.branches, stats.depth, plan.compact, plan.direction])
}
