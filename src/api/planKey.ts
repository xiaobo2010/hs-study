import type { PlanKey } from '@/types/admin'

export const PLAN_KEYS: readonly PlanKey[] = ['free', 'premium', 'ultra', 'owner']

export function asPlanKey(value: unknown): PlanKey | undefined {
  return value === 'owner' || value === 'ultra' || value === 'premium' || value === 'free' ? value : undefined
}
