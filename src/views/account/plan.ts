import type { PlanKey } from '@/types/admin'

// 账户域内的小工具：档位文案与徽章样式（不跨域引用 src/components/admin 下同类实现）
export const accountPlanLabels: Record<PlanKey, string> = {
  owner: 'owner',
  premium: '赞助档',
  free: '免费档',
}

export function accountPlanLabel(plan: PlanKey): string {
  return accountPlanLabels[plan] ?? '免费档'
}

export function accountPlanBadgeClass(plan: PlanKey): string {
  switch (plan) {
    case 'owner':
      return 'bg-ink text-white'
    case 'premium':
      return 'bg-brand/10 text-brand'
    default:
      return 'bg-ink/[0.06] text-ink-soft'
  }
}

// 0 或缺失按「不限」展示（owner 的日额度 / 速率倍率后端即用 0 表示不限）
export function afLimitText(limit: number): string {
  return limit > 0 ? String(limit) : '不限'
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 MB'
  const mb = bytes / (1024 * 1024)
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`
  if (mb >= 100) return `${Math.round(mb)} MB`
  return `${mb.toFixed(1)} MB`
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
