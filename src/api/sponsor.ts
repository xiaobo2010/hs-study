import { requestJson } from './client'
import { useMock } from '@/lib/mode'
import type { AdminUserFuel, PlanKey, RedeemGrants } from '@/types/admin'

// backend/app/routers/sponsor.py
// POST /api/v1/sponsor/redeem → { granted: { af?, plan?, planExpiresAt? } }
// GET  /api/v1/sponsor/status → effectivePlan/groupPlan/grant/fuel/redeemHistory
export interface RedeemGranted {
  af?: number
  plan?: PlanKey
  planExpiresAt?: string
}

export interface SponsorGrantView {
  plan: PlanKey
  expiresAt: string | null
  source: string
}

export interface SponsorStatus {
  effectivePlan: PlanKey
  groupPlan: PlanKey
  grant: SponsorGrantView | null
  fuel: AdminUserFuel
  redeemHistory: RedeemGrantsHistoryItem[]
}

export interface RedeemGrantsHistoryItem {
  codeHint: string | null
  granted: RedeemGrants
  createdAt: string | null
}

const REDEEM_PATH = '/api/v1/sponsor/redeem'
const STATUS_PATH = '/api/v1/sponsor/status'

function asPlanKey(value: unknown): PlanKey | undefined {
  return value === 'owner' || value === 'premium' || value === 'free' ? value : undefined
}

function toGranted(body: { granted?: unknown }): RedeemGranted {
  const raw = body.granted
  const granted: RedeemGranted = {}
  if (raw !== null && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>
    if (typeof obj.af === 'number') granted.af = obj.af
    const plan = asPlanKey(obj.plan)
    if (plan !== undefined) granted.plan = plan
    if (typeof obj.planExpiresAt === 'string' && obj.planExpiresAt !== '') granted.planExpiresAt = obj.planExpiresAt
  }
  return granted
}

export async function redeemCode(code: string): Promise<RedeemGranted> {
  if (useMock) {
    const mock = await import('../mock/sponsor')
    return mock.mockRedeem(code)
  }
  // 幂等键：同一次提交的并发/网络重试由后端幂等缓存兜底
  const body = await requestJson<{ granted?: unknown }>(REDEEM_PATH, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': crypto.randomUUID(),
    },
    body: JSON.stringify({ code }),
  })
  return toGranted(body)
}

export async function fetchSponsorStatus(): Promise<SponsorStatus> {
  if (useMock) {
    const mock = await import('../mock/sponsor')
    return mock.mockSponsorStatus()
  }
  return requestJson<SponsorStatus>(STATUS_PATH)
}
