import { reactive } from 'vue'
import { ApiError } from '@/api/client'
import { rateCoachModel, withdrawCoachModelRating } from '@/api/coach'
import { captureCacheScope, isCacheScopeCurrent, type CacheScopeToken } from '@/lib/local-cache'
import { useMock } from '@/lib/mode'
import type { CoachModelRating, ModelRatingResult, ModelRatingValue } from '@/types/coach'

export interface RatingAwareModel {
  ratingTargetId?: number | null
  providerName?: string | null
  rating?: CoachModelRating | null
  available?: boolean
}

export interface CoachRatingTransport {
  rate(targetId: number, value: ModelRatingValue): Promise<ModelRatingResult>
  withdraw(targetId: number): Promise<void>
}

export interface CoachRatingControllerOptions<T extends RatingAwareModel> {
  models: () => readonly T[]
  transport?: CoachRatingTransport
  mock?: boolean
  token?: () => unknown
  isCurrent?: (token: unknown) => boolean
}

export interface CoachRatingController<T extends RatingAwareModel> {
  pendingFor(model: RatingAwareModel): boolean
  errorFor(model: RatingAwareModel): string
  vote(model: T, value: ModelRatingValue): Promise<boolean>
  withdraw(model: T): Promise<boolean>
  reset(): void
}

const REASON_TEXT: Record<string, string> = {
  successful_usage_required: '成功使用后可评价',
  target_unavailable: '渠道暂不可用',
  channel_registration_required: '渠道暂未登记',
  rating_target_not_found: '评价目标已失效',
}

const ERROR_TEXT: Record<string, string> = {
  rating_successful_usage_required: '需成功使用过该渠道后才能评价',
  rating_target_unavailable: '该渠道暂不可用，暂时不能评价',
  rating_target_not_found: '该渠道的评价目标已失效',
  rating_rate_limited: '评价太频繁，请稍后再试',
  rating_storage_unavailable: '评价服务暂不可用，请稍后再试',
  rating_invalid_value: '评价内容无效',
  network_error: '网络异常，暂时无法确认评价结果',
  gateway_unavailable: '评价服务暂不可用，请稍后再试',
}

function countOf(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0
}

function ratingValueOf(value: unknown): ModelRatingValue | null {
  return value === 'like' || value === 'dislike' ? value : null
}

export function ratingTargetIdOf(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0 ? value : null
}

export function normalizeCoachRating(raw: unknown): CoachModelRating | null {
  if (raw === null || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const likes = countOf(record.likes)
  const dislikes = countOf(record.dislikes)
  return {
    likes,
    dislikes,
    sample: Math.max(countOf(record.sample), likes + dislikes),
    myRating: ratingValueOf(record.myRating),
    canRate: record.canRate === true,
    reason: typeof record.reason === 'string' && record.reason.trim() !== '' ? record.reason : null,
  }
}

export function ratingReasonText(reason: string | null | undefined): string {
  if (reason === null || reason === undefined || reason === '') return ''
  return Object.prototype.hasOwnProperty.call(REASON_TEXT, reason) ? REASON_TEXT[reason] : '暂不可评价'
}

export function ratingErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (Object.prototype.hasOwnProperty.call(ERROR_TEXT, error.code)) return ERROR_TEXT[error.code]
    return error.message
  }
  return '评价失败，请稍后重试'
}

export function canVoteOnModel(model: RatingAwareModel): boolean {
  if (ratingTargetIdOf(model.ratingTargetId) === null) return false
  if (model.available === false) return false
  return model.rating?.canRate === true
}

/** Withdrawal must stay available after eligibility, availability or plan changes. */
export function canWithdrawModelRating(model: RatingAwareModel): boolean {
  return ratingTargetIdOf(model.ratingTargetId) !== null && model.rating?.myRating != null
}

export function mergeRatingResult(
  current: CoachModelRating | null | undefined,
  result: ModelRatingResult,
): CoachModelRating {
  const base = current ?? {
    likes: 0,
    dislikes: 0,
    sample: 0,
    myRating: null,
    canRate: false,
    reason: null,
  }
  const likes = countOf(result.likes)
  const dislikes = countOf(result.dislikes)
  return {
    ...base,
    likes,
    dislikes,
    sample: Math.max(countOf(result.sample), likes + dislikes),
    myRating: ratingValueOf(result.myRating),
  }
}

export function withdrawnRating(current: CoachModelRating | null | undefined): CoachModelRating | null {
  if (!current || current.myRating === null) return current ?? null
  const likes = current.myRating === 'like' ? Math.max(0, current.likes - 1) : current.likes
  const dislikes = current.myRating === 'dislike' ? Math.max(0, current.dislikes - 1) : current.dislikes
  return {
    ...current,
    likes,
    dislikes,
    sample: Math.max(0, current.sample - 1),
    myRating: null,
  }
}

function localRatingResult(targetId: number, current: CoachModelRating | null | undefined, value: ModelRatingValue): ModelRatingResult {
  const previous = current?.myRating ?? null
  let likes = current?.likes ?? 0
  let dislikes = current?.dislikes ?? 0
  if (previous === 'like') likes = Math.max(0, likes - 1)
  if (previous === 'dislike') dislikes = Math.max(0, dislikes - 1)
  if (value === 'like') likes += 1
  else dislikes += 1
  return { targetId, myRating: value, likes, dislikes, sample: likes + dislikes }
}

/**
 * Rating mutations are scoped to the immutable server target, so aliases sharing
 * that target update together. A per-target sequence plus the account cache token
 * makes a late response from a previous click or a previous account a no-op.
 */
export function createCoachRatingController<T extends RatingAwareModel>(
  options: CoachRatingControllerOptions<T>,
): CoachRatingController<T> {
  const transport: CoachRatingTransport = options.transport ?? {
    rate: rateCoachModel,
    withdraw: withdrawCoachModelRating,
  }
  const mock = options.mock ?? useMock
  const tokenOf = options.token ?? captureCacheScope
  const isCurrent = options.isCurrent
    ?? ((token: unknown): boolean => isCacheScopeCurrent(token as CacheScopeToken))
  const state = reactive({
    pending: {} as Record<number, boolean>,
    errors: {} as Record<number, string>,
  })
  let sequence = 0
  const active = new Map<number, number>()

  function targetOf(model: RatingAwareModel): number | null {
    return ratingTargetIdOf(model.ratingTargetId)
  }

  function start(targetId: number): number {
    const token = ++sequence
    active.set(targetId, token)
    state.pending[targetId] = true
    delete state.errors[targetId]
    return token
  }

  function finish(targetId: number, token: number): void {
    if (active.get(targetId) !== token) return
    active.delete(targetId)
    state.pending[targetId] = false
  }

  function fail(targetId: number, token: number, message: string): void {
    if (active.get(targetId) !== token) return
    active.delete(targetId)
    state.pending[targetId] = false
    state.errors[targetId] = message
  }

  function expire(targetId: number, token: number): void {
    if (active.get(targetId) !== token) return
    active.delete(targetId)
    state.pending[targetId] = false
  }

  function apply(targetId: number, update: (rating: CoachModelRating | null | undefined) => CoachModelRating | null): void {
    for (const model of options.models()) {
      if (ratingTargetIdOf(model.ratingTargetId) !== targetId) continue
      model.rating = update(model.rating)
    }
  }

  async function vote(model: T, value: ModelRatingValue): Promise<boolean> {
    const targetId = targetOf(model)
    if (targetId === null || !canVoteOnModel(model)) return false
    if (state.pending[targetId] === true) return false
    const token = start(targetId)
    const account = tokenOf()
    try {
      const result = mock
        ? localRatingResult(targetId, model.rating, value)
        : await transport.rate(targetId, value)
      if (active.get(targetId) !== token) return false
      if (!isCurrent(account)) {
        expire(targetId, token)
        return false
      }
      if (result.targetId !== targetId || result.myRating !== value) {
        fail(targetId, token, '评价结果无法确认，请重新打开模型列表。')
        return false
      }
      apply(targetId, (rating) => mergeRatingResult(rating, result))
      finish(targetId, token)
      return true
    } catch (error) {
      if (active.get(targetId) !== token) return false
      if (!isCurrent(account)) {
        expire(targetId, token)
        return false
      }
      fail(targetId, token, ratingErrorMessage(error))
      return false
    }
  }

  async function withdraw(model: T): Promise<boolean> {
    const targetId = targetOf(model)
    if (targetId === null || !canWithdrawModelRating(model)) return false
    if (state.pending[targetId] === true) return false
    const token = start(targetId)
    const account = tokenOf()
    try {
      if (!mock) await transport.withdraw(targetId)
      if (active.get(targetId) !== token) return false
      if (!isCurrent(account)) {
        expire(targetId, token)
        return false
      }
      apply(targetId, withdrawnRating)
      finish(targetId, token)
      return true
    } catch (error) {
      if (active.get(targetId) !== token) return false
      if (!isCurrent(account)) {
        expire(targetId, token)
        return false
      }
      fail(targetId, token, ratingErrorMessage(error))
      return false
    }
  }

  function reset(): void {
    active.clear()
    sequence += 1
    for (const key of Object.keys(state.pending)) delete state.pending[Number(key)]
    for (const key of Object.keys(state.errors)) delete state.errors[Number(key)]
  }

  return {
    pendingFor(model: RatingAwareModel): boolean {
      const targetId = targetOf(model)
      return targetId !== null && state.pending[targetId] === true
    },
    errorFor(model: RatingAwareModel): string {
      const targetId = targetOf(model)
      return targetId === null ? '' : (state.errors[targetId] ?? '')
    },
    vote,
    withdraw,
    reset,
  }
}
