import type { CoachContext, CoachContextRefKind } from '@/types/coach'

export const COACH_INTENT_KEY_PREFIX = 'coach-intent'
export const COACH_RETRY_UNAVAILABLE = 'retry_unavailable'
export const COACH_RETRY_NOT_LATEST = 'retry_not_latest'

export interface CoachIntentSnapshot {
  readonly key: string
  readonly content: string
  readonly model: string
  readonly reasoningEnabled: boolean
  readonly reasoningEffort: string
  readonly useMemory: boolean
  readonly useSearch: boolean
  readonly libraryItemIds: readonly string[]
  readonly contextRef: { readonly kind: CoachContextRefKind; readonly id: number } | null
  readonly pageContext: { readonly subject?: string; readonly title: string; readonly source?: string } | null
  readonly owner: string
  readonly epoch: number
  readonly createdAt: string
}

export interface CaptureCoachIntentInput {
  content: string
  owner: string
  epoch: number
  context: CoachContext | null
  model: string
  reasoningEnabled: boolean
  reasoningEffort: string
  useMemory: boolean
  useSearch: boolean
  libraryItemIds: string[]
  key?: string
}

export interface CoachIntentRequestFields {
  content: string
  contextRef?: { kind: CoachContextRefKind; id: number }
  pageContext?: { subject?: string; title: string; source?: string }
  useMemory: boolean
  model?: string
  reasoningEnabled: boolean
  reasoningEffort?: string
  useSearch: boolean
  libraryItemIds?: string[]
  idempotencyKey: string
}

export function createCoachIntentKey(prefix = COACH_INTENT_KEY_PREFIX): string {
  const uuid =
    typeof globalThis.crypto?.randomUUID === 'function'
      ? globalThis.crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`
  const key = `${prefix}-${uuid}`
  return key.length <= 255 ? key : key.slice(0, 255)
}

export function captureCoachIntent(input: CaptureCoachIntentInput): CoachIntentSnapshot {
  const context = input.context
  const contextRef = context?.ref ? { kind: context.ref.kind, id: context.ref.id } : null
  const pageContext = context
    ? {
        subject: context.subject,
        title: context.title,
        ...(context.source ? { source: context.source } : {}),
      }
    : null
  return Object.freeze({
    key: input.key ?? createCoachIntentKey(),
    content: input.content,
    model: input.model,
    reasoningEnabled: input.reasoningEnabled,
    reasoningEffort: input.reasoningEffort,
    useMemory: input.useMemory,
    useSearch: input.useSearch,
    libraryItemIds: Object.freeze([...input.libraryItemIds]),
    contextRef: contextRef === null ? null : Object.freeze(contextRef),
    pageContext: pageContext === null ? null : Object.freeze(pageContext),
    owner: input.owner,
    epoch: input.epoch,
    createdAt: new Date().toISOString(),
  })
}

export function isIntentForAccount(intent: CoachIntentSnapshot, owner: string, epoch: number): boolean {
  return intent.owner === owner && intent.epoch === epoch
}

export function coachIntentRequestFields(intent: CoachIntentSnapshot): CoachIntentRequestFields {
  return {
    content: intent.content,
    ...(intent.contextRef ? { contextRef: { kind: intent.contextRef.kind, id: intent.contextRef.id } } : {}),
    ...(intent.pageContext ? { pageContext: { ...intent.pageContext } } : {}),
    useMemory: intent.useMemory,
    ...(intent.model !== '' ? { model: intent.model } : {}),
    reasoningEnabled: intent.reasoningEnabled,
    ...(intent.reasoningEffort !== '' ? { reasoningEffort: intent.reasoningEffort } : {}),
    useSearch: intent.useSearch,
    ...(intent.libraryItemIds.length > 0 ? { libraryItemIds: [...intent.libraryItemIds] } : {}),
    idempotencyKey: intent.key,
  }
}
