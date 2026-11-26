const GAP = '\n\n'

export interface AttachBlock {
  head: string
  body: string
  carry: number
  truncated: boolean
}

interface Fit {
  head: string
  carry: number
  truncated: boolean
}

function fitHead(
  bodyLen: number,
  textLen: number,
  minCarry: number,
  cap: number,
  limit: number,
  makeHead: (carry: number, truncated: boolean) => string,
): Fit | null {
  const floor = Math.min(minCarry, bodyLen)
  let carry = Math.min(bodyLen, cap)
  for (let i = 0; i < 5; i++) {
    const truncated = bodyLen > carry
    const head = makeHead(Math.max(carry, 0), truncated)
    const total = head.length + GAP.length + Math.max(carry, 0) + GAP.length + textLen
    if (total <= limit) {
      if (carry < floor) return null
      return { head, carry, truncated }
    }
    carry -= total - limit
    if (carry < floor) return null
  }
  return null
}

export function buildFullAttach(bodyRaw: string, text: string, limit = 2000, cap = 1500): AttachBlock | null {
  const body = bodyRaw.trim()
  if (body === '') return null
  const fit = fitHead(body.length, text.length, 200, cap, limit, (carry, truncated) =>
    truncated
      ? `我的稿子（最新，共 ${body.length} 字，先带开头 ${carry} 字，后面还有）：`
      : `我的稿子（最新全文 ${body.length} 字）：`,
  )
  if (fit === null) return null
  return { head: fit.head, body: body.slice(0, fit.carry), carry: fit.carry, truncated: fit.truncated }
}

export function buildSelectionAttach(selectionRaw: string, text: string, limit = 2000, cap = 1500): AttachBlock | null {
  const body = selectionRaw.trim()
  if (body === '') return null
  const fit = fitHead(body.length, text.length, 20, cap, limit, (carry, truncated) =>
    truncated
      ? `我选中的这一段（共 ${body.length} 字，先带开头 ${carry} 字）：`
      : `我选中的这一段（${body.length} 字）：`,
  )
  if (fit === null) return null
  return { head: fit.head, body: body.slice(0, fit.carry), carry: fit.carry, truncated: fit.truncated }
}

export function composeAttachMessage(block: AttachBlock, text: string): string {
  return `${block.head}${GAP}${block.body}${GAP}${text}`
}

export function attachScopeLabel(mode: 'full' | 'selection', count: number, cap = 1500): string {
  if (mode === 'selection') return `将随消息带上选中的 ${count} 字`
  return count <= cap
    ? `将随消息带上全文 ${count} 字`
    : `将随消息带上开头最多 ${cap} 字（共 ${count} 字，注明后略）`
}
