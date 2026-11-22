const maxDraftLength = 2000
const editAllowance = 100
const truncationNote = '\n\n（内容过长，已截断。发送前可编辑补充。）'

export function questionCoachDraft(instruction: string, context: string): string {
  const draft = `${instruction}\n${context}`
  if (draft.length <= maxDraftLength) return draft

  const previewLength = maxDraftLength - editAllowance - truncationNote.length
  const preview = draft.slice(0, previewLength).replace(/[\uD800-\uDBFF]$/, '').trimEnd()
  return `${preview}${truncationNote}`
}
