import type { PlanKey } from '@/types/admin'

export const planLabels: Record<PlanKey, string> = {
  owner: 'owner',
  ultra: 'Pro',
  premium: 'Plus',
  free: 'Basic',
}

export function planLabel(plan: PlanKey): string {
  return planLabels[plan] ?? 'Basic'
}

export interface GrantLike {
  af?: number
  plan?: PlanKey
  planDays?: number
}

export function grantsLabel(grants: GrantLike | null | undefined): string {
  if (!grants) return '—'
  const parts: string[] = []
  if (typeof grants.af === 'number' && grants.af > 0) parts.push(`AF +${grants.af}`)
  if (grants.plan) {
    let p = `升${planLabel(grants.plan)}`
    if (typeof grants.planDays === 'number' && grants.planDays > 0) p += ` ${grants.planDays} 天`
    parts.push(p)
  }
  return parts.length > 0 ? parts.join('，') : '—'
}
