import type { AdminUserFuel, PlanKey } from '@/types/admin'

export const PLAN_RANK: Record<PlanKey, number> = { free: 0, premium: 1, ultra: 2, owner: 3 }

export function planMonthlyLimit(plan: PlanKey): number {
  if (plan === 'ultra') return 6000
  if (plan === 'premium') return 3000
  if (plan === 'owner') return 20000
  return 500
}

export function planDailyLimit(plan: PlanKey, used: number): { used: number; limit: number } | undefined {
  if (plan === 'ultra') return { used, limit: 400 }
  if (plan === 'premium') return { used, limit: 200 }
  if (plan === 'owner') return undefined
  return { used, limit: 50 }
}

export function applyPlanToFuel(fuel: AdminUserFuel, plan: PlanKey, dayPeriod: string): AdminUserFuel {
  if (PLAN_RANK[plan] <= PLAN_RANK.free) return fuel
  const limit = fuel.source === 'plan_default' ? planMonthlyLimit(plan) : fuel.limit
  const daily = planDailyLimit(plan, fuel.daily?.used ?? 0)
  return {
    ...fuel,
    plan,
    limit,
    daily: daily === undefined ? undefined : { period: dayPeriod, ...daily },
  }
}

export function addAfToFuel(fuel: AdminUserFuel, af: number): AdminUserFuel {
  return { ...fuel, limit: fuel.limit + af, source: 'override' }
}
