import { onMounted, onUnmounted } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ApiError } from '@/api/client'
export { appendOcrText as appendRecognizedText } from '@/lib/ocr-text'

export interface WritingLeaveShared {
  confirmed: boolean
}

export function useWritingLeaveGuard(
  isDirty: () => boolean,
  message: string,
  isSaving = () => false,
  shared?: WritingLeaveShared,
) {
  onBeforeRouteLeave(() => {
    if (isSaving()) return false
    if (shared?.confirmed) {
      shared.confirmed = false
      return true
    }
    if (!isDirty()) return true
    const ok = window.confirm(message)
    if (ok && shared) shared.confirmed = true
    return ok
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
