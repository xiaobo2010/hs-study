import { ApiError, delay } from '@/api/client'
import type { AdminUserFuel, PlanKey, RedeemGrants } from '@/types/admin'
import type { RedeemGranted, SponsorStatus } from '@/api/sponsor'

const DAY_MS = 86400000

// 模拟当前用户状态（模块级内存态，刷新页面重置）
let groupPlan: PlanKey = 'free'
let effectivePlan: PlanKey = 'free'
let fuel: AdminUserFuel = {
  period: currentPeriod(),
  used: 137,
  limit: 500,
  plan: 'free',
  source: 'plan_default',
  daily: { period: currentDayPeriod(), used: 12, limit: 50 },
}
let bestGrant: { plan: PlanKey; expiresAt: string | null; source: string } | null = null

interface MockHistoryEntry {
  codeHint: string
  granted: RedeemGrants
  createdAt: string
}

const history: MockHistoryEntry[] = [
  { codeHint: 'STAIRS-8KP2QX31…77', granted: { af: 100 }, createdAt: daysAgo(9) },
]

const redeemed = new Set<string>()

function daysAgo(days: number): string {
  return new Date(Date.now() - days * DAY_MS).toISOString()
}

function currentPeriod(): string {
  const now = new Date()
  return `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}`
}

function currentDayPeriod(): string {
  const now = new Date()
  return `${currentPeriod()}${String(now.getDate()).padStart(2, '0')}`
}

function defaultMonthlyLimit(plan: PlanKey): number {
  if (plan === 'premium') return 3000
  if (plan === 'owner') return 20000
  return 500
}

function defaultDailyLimit(plan: PlanKey): { period: string; used: number; limit: number } | undefined {
  if (plan === 'premium') return { period: currentDayPeriod(), used: fuel.daily?.used ?? 0, limit: 200 }
  if (plan === 'owner') return undefined
  return { period: currentDayPeriod(), used: fuel.daily?.used ?? 0, limit: 50 }
}

function codeHintOf(code: string): string {
  const body = code.startsWith('STAIRS-') ? code.slice('STAIRS-'.length) : code
  const head = body.replace(/-/g, '').slice(0, 8)
  return `STAIRS-${head}…${code.slice(-2)}`
}

function applyPlan(plan: PlanKey, expiresAt: string | null): void {
  if (plan === 'premium' || plan === 'owner') {
    effectivePlan = plan
    bestGrant = { plan, expiresAt, source: 'redeem' }
    fuel = {
      ...fuel,
      plan,
      limit: fuel.source === 'plan_default' ? defaultMonthlyLimit(plan) : fuel.limit,
      daily: defaultDailyLimit(plan),
    }
  }
}

// 演示码：STAIRS-DEMO-AF500 / STAIRS-DEMO-PREMIUM / STAIRS-DEMO-USED / STAIRS-DEMO-EXPIRED
export async function mockRedeem(raw: string): Promise<RedeemGranted> {
  await delay()
  const code = raw.trim().toUpperCase()
  if (code === '') throw new ApiError('validation_error', '兑换码格式不正确', 422)
  if (code === 'STAIRS-DEMO-USED') {
    throw new ApiError('redeem_already_used', '你已兑换过这个码', 422)
  }
  if (code === 'STAIRS-DEMO-EXPIRED') {
    throw new ApiError('redeem_code_expired', '该兑换码已过期', 422)
  }
  if (code === 'STAIRS-DEMO-DISABLED') {
    throw new ApiError('redeem_code_disabled', '该兑换码已被停用', 422)
  }
  const granted: RedeemGranted = {}
  if (code === 'STAIRS-DEMO-AF500') {
    granted.af = 500
  } else if (code === 'STAIRS-DEMO-PREMIUM') {
    granted.plan = 'premium'
    granted.planExpiresAt = new Date(Date.now() + 30 * DAY_MS).toISOString()
  } else {
    throw new ApiError('redeem_invalid_code', '兑换码不存在', 404)
  }
  if (redeemed.has(code)) {
    throw new ApiError('redeem_already_used', '你已兑换过这个码', 422)
  }
  redeemed.add(code)
  if (typeof granted.af === 'number') {
    fuel = { ...fuel, limit: fuel.limit + granted.af, source: 'override' }
  }
  if (granted.plan) {
    applyPlan(granted.plan, granted.planExpiresAt ?? null)
  }
  history.unshift({
    codeHint: codeHintOf(code),
    granted: granted.af !== undefined ? { af: granted.af } : { plan: granted.plan },
    createdAt: new Date().toISOString(),
  })
  return granted
}

export async function mockSponsorStatus(): Promise<SponsorStatus> {
  await delay()
  return {
    effectivePlan,
    groupPlan,
    grant: bestGrant,
    fuel: { ...fuel, period: currentPeriod(), daily: fuel.daily ? { ...fuel.daily, period: currentDayPeriod() } : undefined },
    redeemHistory: history.map((h) => ({ ...h })),
  }
}
