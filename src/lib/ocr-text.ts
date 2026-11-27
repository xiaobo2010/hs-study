export function appendOcrText(existing: string, recognized: string): string {
  const text = recognized.replace(/^[\r\n]+|[\r\n]+$/g, '')
  if (!text.trim()) return existing
  return existing && !existing.endsWith('\n') ? `${existing}\n${text}` : `${existing}${text}`
}

export function appendOcrJsonText(source: string, recognized: string): string {
  const value: unknown = JSON.parse(source.trim() || 'null')
  if (value !== null && (typeof value !== 'object' || Array.isArray(value))) {
    throw new Error('请先把题干改为 JSON 或 null')
  }
  const stem = (value ?? {}) as Record<string, unknown>
  if (stem.text !== undefined && stem.text !== null && typeof stem.text !== 'string') {
    throw new Error('题干 text 字段必须是文字')
  }
  return JSON.stringify({ ...stem, text: appendOcrText(typeof stem.text === 'string' ? stem.text : '', recognized) }, null, 2)
}
