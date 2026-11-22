import { reactive } from 'vue'

export interface CoachDraft {
  text: string
  review: string
}

const caches = new WeakMap<object, Map<string | null, CoachDraft>>()

export function coachDraft(owner: object, conversationId: string | null): CoachDraft {
  let cache = caches.get(owner)
  if (!cache) {
    cache = new Map()
    caches.set(owner, cache)
  }
  let draft = cache.get(conversationId)
  if (!draft) {
    draft = reactive({ text: '', review: '' })
    cache.set(conversationId, draft)
  }
  return draft
}
