import { onBeforeUnmount, watch } from 'vue'
import { ApiError } from '@/api/client'
import { deleteLibraryItem } from '@/api/library'
import { saveWritingPractice, type WritingPractice, type WritingPracticeKind } from '@/api/writingPractice'
import { useAuthStore } from '@/stores/auth'

export interface PracticeSaveInput {
  title: string
  kind: WritingPracticeKind
  content: string
  source?: string
  metadata?: Record<string, unknown>
}

export type PracticeSaveOutcome =
  | { status: 'saved'; practice: WritingPractice }
  | { status: 'failed'; error: string }
  | { status: 'stale' }

export type CollectionRemoveOutcome =
  | { status: 'removed' }
  | { status: 'failed'; error: string }
  | { status: 'stale' }

export function practiceErrorText(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return error instanceof Error ? error.message : '保存失败，请重试'
}

function newIdempotencyKey(kind: WritingPracticeKind): string {
  return `practice:${kind}:${Date.now().toString(36)}:${Math.random().toString(36).slice(2, 10)}`
}

export function usePracticeSaver() {
  const auth = useAuthStore()
  let alive = true
  let generation = 0

  onBeforeUnmount(() => {
    alive = false
    generation += 1
  })
  watch(
    () => auth.user?.id ?? '',
    () => { generation += 1 },
  )

  function snapshot(): { generation: number; userId: number | null } {
    return { generation, userId: auth.user?.id ?? null }
  }

  function stale(ticket: { generation: number; userId: number | null }): boolean {
    return !alive || ticket.generation !== generation || ticket.userId !== (auth.user?.id ?? null)
  }

  async function save(input: PracticeSaveInput): Promise<PracticeSaveOutcome> {
    const ticket = snapshot()
    try {
      const practice = await saveWritingPractice(
        {
          title: input.title,
          kind: input.kind,
          content: input.content,
          source: input.source,
          metadata: input.metadata,
        },
        { idempotencyKey: newIdempotencyKey(input.kind) },
      )
      return stale(ticket) ? { status: 'stale' } : { status: 'saved', practice }
    } catch (error) {
      return stale(ticket) ? { status: 'stale' } : { status: 'failed', error: practiceErrorText(error) }
    }
  }

  async function removeCollection(practiceId: string): Promise<CollectionRemoveOutcome> {
    const ticket = snapshot()
    try {
      await deleteLibraryItem(practiceId)
      return stale(ticket) ? { status: 'stale' } : { status: 'removed' }
    } catch (error) {
      if (stale(ticket)) return { status: 'stale' }
      if (error instanceof ApiError && error.status === 404) return { status: 'removed' }
      return { status: 'failed', error: practiceErrorText(error) }
    }
  }

  return { save, removeCollection }
}
