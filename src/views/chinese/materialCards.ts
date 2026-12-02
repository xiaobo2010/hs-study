import type { WritingMaterial } from '@/mock/types'
import type { WenshuMaterial } from './wenshuTypes'

export interface MaterialCollectDraft {
  cardId: string
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  source: string | null
  note: string | null
}

const WENSHU_KIND: Record<string, string> = {
  person: 'person',
  quote: 'quote',
  event: 'event',
  theory: 'expression',
  poem: 'expression',
}

/** 只保留一条短句，供折叠卡片显示“金句”。 */
export function compactQuote(text: string, max = 72): string {
  const normalized = String(text || '').replace(/\s+/g, ' ').trim()
  if (!normalized) return ''
  const firstSentence = normalized.match(/^.*?[。！？!?；;]/)?.[0] ?? normalized
  return truncateQuote(firstSentence, max)
}

function truncateQuote(text: string, max: number): string {
  if (text.length <= max) return text
  return `${text.slice(0, Math.max(1, max - 1)).trimEnd()}…`
}

export function wenshuCardQuote(card: Pick<WenshuMaterial, 'quote' | 'text'>): string {
  return compactQuote(card.quote || card.text || '')
}

/** 个人素材没有独立金句字段；优先用旧版收藏写入的「金句：」行，否则取正文首句。 */
export function personalMaterialQuote(material: Pick<WritingMaterial, 'content'>): string {
  const lines = String(material.content || '').split(/\r?\n/)
  const quoteLine = lines.find((line) => /^\s*金句[:：]/.test(line))
  if (quoteLine) {
    const quote = quoteLine.replace(/^\s*金句[:：]\s*/, '').replace(/\s+/g, ' ').trim()
    return truncateQuote(quote, 72)
  }
  return compactQuote(material.content)
}

/** 与旧版「存到个人素材库」保持同一正文格式，已有复制数据无需迁移。 */
export function wenshuCollectDraft(card: WenshuMaterial): MaterialCollectDraft {
  return {
    cardId: card.id,
    kind: WENSHU_KIND[card.type] ?? 'expression',
    title: card.title,
    content: card.quote ? `${card.text}\n金句：「${card.quote}」` : card.text,
    themes: card.themes ?? [],
    angles: [],
    source: card.source ?? null,
    note: card.usage ? `适用：${card.usage}` : null,
  }
}

/** 收藏态 = 已关联的个人素材 ∪ 旧版 wenshu fav，兼容旧收藏数据。 */
export function collectedCardIds(
  materials: Array<Pick<WritingMaterial, 'wenshuCardId'>>,
  fav: string[],
): Set<string> {
  const ids = new Set<string>()
  materials.forEach((material) => {
    if (material.wenshuCardId) ids.add(material.wenshuCardId)
  })
  fav.forEach((id) => {
    if (id) ids.add(id)
  })
  return ids
}

export function isCardCollected(id: string, collected: Set<string>, fav: string[]): boolean {
  return collected.has(id) || fav.includes(id)
}
