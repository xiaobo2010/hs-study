export type CoachPlanGate = 'free' | 'premium' | 'ultra' | 'owner'

export const PLAN_GATE_RANK: Record<CoachPlanGate, number> = { free: 0, premium: 1, ultra: 2, owner: 3 }

export function planRankOf(value: CoachPlanGate | null | undefined): number {
  return value === null || value === undefined ? 0 : PLAN_GATE_RANK[value] ?? 0
}

export function isPlanGate(value: unknown): value is CoachPlanGate {
  return value === 'free' || value === 'premium' || value === 'ultra' || value === 'owner'
}

export function planGateLabel(value: CoachPlanGate | null): string {
  if (value === 'free') return 'Basic 及以上'
  if (value === 'premium') return 'Plus 及以上'
  if (value === 'ultra') return 'Pro 及以上'
  if (value === 'owner') return '仅 owner'
  return '不限'
}

export function planGateAllows(account: CoachPlanGate | null, gate: CoachPlanGate | null): boolean {
  if (gate === null || account === null) return true
  return planRankOf(account) >= planRankOf(gate)
}
