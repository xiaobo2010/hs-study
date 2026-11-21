import { reactive, readonly } from 'vue'

export type ToastTone = 'success' | 'error' | 'neutral'

export interface ToastItem {
  id: number
  tone: ToastTone
  message: string
}

const state = reactive<{ items: ToastItem[] }>({ items: [] })
let seq = 0

export function pushToast(message: string, tone: ToastTone = 'success') {
  const id = ++seq
  state.items.push({ id, tone, message })
  window.setTimeout(() => dismissToast(id), 3600)
}

export function dismissToast(id: number) {
  const i = state.items.findIndex((t) => t.id === id)
  if (i !== -1) state.items.splice(i, 1)
}

export function useToasts() {
  return readonly(state)
}
