export const RECAP_TEXT_MAX = 20000

export interface RecapSetText {
  text: string
  truncated: boolean
}

export type RecapMergeText = { ok: true; text: string } | { ok: false; reason: string }

export function setRecapText(incoming: string, max = RECAP_TEXT_MAX): RecapSetText {
  const next = String(incoming ?? '')
  if (next.length <= max) return { text: next, truncated: false }
  return { text: next.slice(0, max), truncated: true }
}

export function mergeRecapText(existing: string, incoming: string, max = RECAP_TEXT_MAX): RecapMergeText {
  const base = String(existing ?? '').trimEnd()
  const add = String(incoming ?? '').trim()
  const merged = [base, add].filter(Boolean).join('\n\n')
  if (merged.length <= max) return { ok: true, text: merged }
  return {
    ok: false,
    reason: `合并后有 ${merged.length} 字，超过单份草稿 ${max} 字上限。为不丢内容，这次没有合并：两份草稿都原样保留，请先精简其中一份再合并。`,
  }
}

export function adoptRecapText(incoming: string, max = RECAP_TEXT_MAX): RecapMergeText {
  const next = String(incoming ?? '')
  if (next.length <= max) return { ok: true, text: next }
  return {
    ok: false,
    reason: `这份内容有 ${next.length} 字，超过单份草稿 ${max} 字上限。为不丢内容，这次没有装入：来源内容原样保留，请精简后再带来复盘。`,
  }
}
