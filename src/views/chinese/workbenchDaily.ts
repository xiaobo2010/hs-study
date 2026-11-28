export const DAILY_TEXT_MAX = 110
export const DAILY_NOTE_MAX = 54

function chars(text: string): string[] {
  return Array.from(String(text || ''))
}

export function dailyTextClipped(raw: string, limit = DAILY_TEXT_MAX): boolean {
  return chars(raw).length > limit
}

export function dailyText(raw: string, expanded: boolean, limit = DAILY_TEXT_MAX): string {
  const list = chars(raw)
  if (expanded || list.length <= limit) return list.join('')
  return `${list.slice(0, limit).join('')}…`
}
