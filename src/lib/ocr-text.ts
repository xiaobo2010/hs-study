export function appendOcrText(existing: string, recognized: string): string {
  const text = recognized.replace(/^[\r\n]+|[\r\n]+$/g, '')
  if (!text.trim()) return existing
  return existing && !existing.endsWith('\n') ? `${existing}\n${text}` : `${existing}${text}`
}

export function appendOcrJsonText(source: string, recognized: string): string {
  const value: unknown = JSON.parse(source.trim() || 'null')
  if (value !== null && (typeof value !== 'object' || Array.isArray(value))) {
    throw new Error('请先将题干修正为 JSON 对象或 null，再识别图片。')
  }
  const stem = (value ?? {}) as Record<string, unknown>
  if (stem.text !== undefined && stem.text !== null && typeof stem.text !== 'string') {
    throw new Error('题干的 text 字段不是文字，请先检查 JSON。')
  }
  return JSON.stringify({ ...stem, text: appendOcrText(typeof stem.text === 'string' ? stem.text : '', recognized) }, null, 2)
}
