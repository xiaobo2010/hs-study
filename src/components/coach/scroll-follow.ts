export const COACH_BOTTOM_TOLERANCE = 80
export const FOLLOW_EPSILON = 4

export function isNearBottom(
  scrollHeight: number,
  scrollTop: number,
  clientHeight: number,
  tolerance = COACH_BOTTOM_TOLERANCE,
): boolean {
  return scrollHeight - scrollTop - clientHeight < tolerance
}

export interface ScrollIntentInput {
  scrollHeight: number
  scrollTop: number
  clientHeight: number
  lastFollowTop: number
  atBottom: boolean
  tolerance?: number
  epsilon?: number
}

export interface ScrollIntent {
  atBottom: boolean
  lastFollowTop: number
  follow: boolean
}

export function resolveScrollIntent(input: ScrollIntentInput): ScrollIntent {
  const tolerance = input.tolerance ?? COACH_BOTTOM_TOLERANCE
  const epsilon = input.epsilon ?? FOLLOW_EPSILON
  if (isNearBottom(input.scrollHeight, input.scrollTop, input.clientHeight, tolerance)) {
    return { atBottom: true, lastFollowTop: input.scrollTop, follow: false }
  }
  if (input.scrollTop < input.lastFollowTop - epsilon) {
    return { atBottom: false, lastFollowTop: input.lastFollowTop, follow: false }
  }
  return { atBottom: input.atBottom, lastFollowTop: input.lastFollowTop, follow: input.atBottom }
}

export function anchorScrollTop(
  previousHeight: number,
  nextHeight: number,
  previousTop: number,
): number {
  return Math.max(0, nextHeight - previousHeight + previousTop)
}
