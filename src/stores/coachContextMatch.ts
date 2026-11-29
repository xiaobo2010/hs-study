export interface CoachContextLike {
  subject: string
  title: string
  source?: string
  ref?: { kind: string; id: number }
}

export interface CoachConversationLike {
  context: CoachContextLike | null
  title: string
}

const WENSHU_REVIEW_PREFIXES = ['wenshu:rewrite:', 'wenshu:langup:', 'wenshu:flow:', 'wenshu:recap:'] as const

export function isWenshuReviewSource(source: string | undefined): boolean {
  const value = source ?? ''
  return WENSHU_REVIEW_PREFIXES.some((prefix) => value.startsWith(prefix))
}

export function pickConversationByContext<T extends CoachConversationLike>(
  conversations: readonly T[],
  context: CoachContextLike,
  allowTitleFallback: boolean,
): T | null {
  const exact = conversations.find(
    (c) =>
      c.context !== null &&
      c.context.subject === context.subject &&
      c.context.title === context.title &&
      (c.context.source ?? '') === (context.source ?? '') &&
      c.context.ref?.kind === context.ref?.kind &&
      c.context.ref?.id === context.ref?.id,
  )
  if (exact !== undefined) return exact
  if (isWenshuReviewSource(context.source)) return null
  if (!allowTitleFallback) return null
  return conversations.find((c) => c.context === null && c.title === context.title) ?? null
}
