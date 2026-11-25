import { fetchLibraryItem, saveLibraryResource, updateLibraryItem } from './library'
import type { LibraryDetail, WritingPracticeKind, WritingPracticePayload } from './library'

export type { WritingPracticeKind, WritingPracticePayload } from './library'

export interface WritingPractice extends WritingPracticePayload {
  id: string
  title: string
  updatedAt: string
}

function practiceFrom(item: LibraryDetail): WritingPractice {
  const payload = item.payload
  if (item.kind !== 'writing_practice' || !payload || typeof payload.content !== 'string' || typeof payload.kind !== 'string') {
    throw new Error('这项资源不是写作练习')
  }
  return {
    id: item.id,
    title: item.title,
    updatedAt: item.updatedAt,
    kind: payload.kind as WritingPracticeKind,
    content: payload.content,
    source: typeof payload.source === 'string' ? payload.source : undefined,
    metadata: payload.metadata && typeof payload.metadata === 'object' ? payload.metadata as Record<string, unknown> : {},
  }
}

export async function saveWritingPractice(input: WritingPracticePayload & { title: string; id?: string; updatedAt?: string }, options: { idempotencyKey?: string } = {}): Promise<WritingPractice> {
  const { title, id, updatedAt, ...payload } = input
  const result = id
    ? await updateLibraryItem(id, { title, payload, updatedAt })
    : await saveLibraryResource({ kind: 'writing_practice', title, payload }, options)
  return practiceFrom(result)
}

export async function fetchWritingPractice(id: string): Promise<WritingPractice> {
  return practiceFrom(await fetchLibraryItem(id))
}
