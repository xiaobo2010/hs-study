import { onMounted, onUnmounted } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ApiError } from '@/api/client'

export function appendRecognizedText(existing: string, recognized: string): string {
  const text = recognized.replace(/^[\r\n]+|[\r\n]+$/g, '')
  if (!text.trim()) return existing
  return existing && !existing.endsWith('\n') ? `${existing}\n${text}` : `${existing}${text}`
}

export function useWritingLeaveGuard(isDirty: () => boolean, message: string, isSaving = () => false) {
  onBeforeRouteLeave(() => {
    if (isSaving()) return false
    return !isDirty() || window.confirm(message)
  })

  function beforeUnload(event: BeforeUnloadEvent) {
    if (!isDirty() && !isSaving()) return
    event.preventDefault()
    event.returnValue = true
  }

  onMounted(() => window.addEventListener('beforeunload', beforeUnload))
  onUnmounted(() => window.removeEventListener('beforeunload', beforeUnload))
}

export function writingErrorText(error: unknown): string {
  if (error instanceof ApiError) return `${error.message}（${error.code}）`
  return error instanceof Error ? error.message : String(error)
}
