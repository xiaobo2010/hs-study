import type { PlanKey } from '@/types/admin'

export interface MemoryQuotaFacts {
  plan: string
  used: number
  limit: number | null
  remaining: number | null
  canCreate: boolean
}

const MEMORY_LIMIT_FREE = 200
const MEMORY_LIMIT_PREMIUM = 5000
const MEMORY_LIMIT_ULTRA = 10000
const MEMORY_LIMIT_OWNER: number | null = null

export function memoryLimitFor(plan: PlanKey | string): number | null {
  if (plan === 'owner') return MEMORY_LIMIT_OWNER
  if (plan === 'ultra') return MEMORY_LIMIT_ULTRA
  if (plan === 'premium') return MEMORY_LIMIT_PREMIUM
  return MEMORY_LIMIT_FREE
}

export function memoryQuotaFacts(plan: PlanKey | string, used: number): MemoryQuotaFacts {
  const limit = memoryLimitFor(plan)
  const remaining = limit === null ? null : Math.max(limit - used, 0)
  return {
    plan,
    used,
    limit,
    remaining,
    canCreate: limit === null ? true : used < limit,
  }
}
