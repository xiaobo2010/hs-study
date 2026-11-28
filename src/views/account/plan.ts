// 账户域内的小工具：档位文案与徽章样式（不跨域引用 src/components/admin 下同类实现）
export type PlanTone = 'basic' | 'plus' | 'pro' | 'owner'

export type UsageLevel = 'unlimited' | 'ok' | 'warn' | 'critical' | 'exhausted' | 'over'

export interface PlanFacts {
  key: string
  monthlyAf: number
  dailyAf: number
  storageMb: number
  maxUploadMb: number
  rateMultiplier: number
  models?: string[] | null
  memoryLimit?: number | null
}

export interface PlanRow {
  label: string
  value: string
}

export function planToneOf(key: string): PlanTone {
  if (key === 'premium') return 'plus'
  if (key === 'ultra') return 'pro'
  if (key === 'owner') return 'owner'
  return 'basic'
}

export const accountPlanLabels: Record<string, string> = {
  owner: 'owner',
  premium: 'Plus',
  ultra: 'Pro',
  free: 'Basic',
}

export function accountPlanLabel(plan: string): string {
  return accountPlanLabels[String(plan)] ?? 'Basic'
}

export const accountPlanTaglines: Record<string, string> = {
  free: '快速开始',
  premium: '良好进阶',
  ultra: '卷王必备',
}

export function accountPlanTagline(plan: string): string {
  return accountPlanTaglines[String(plan)] ?? ''
}

export function accountPlanBadgeClass(plan: string): string {
  switch (planToneOf(String(plan))) {
    case 'owner':
      return 'bg-ink text-white'
    case 'plus':
    case 'pro':
      return 'bg-[color:var(--plan-wash)] text-[color:var(--plan-ink)]'
    default:
      return 'bg-ink/[0.06] text-ink-soft'
  }
}

export function planStepCount(key: string): number {
  switch (planToneOf(String(key))) {
    case 'plus':
      return 2
    case 'pro':
    case 'owner':
      return 3
    default:
      return 1
  }
}

export function usageLevel(used: number, limit: number | null | undefined, unlimited = false): UsageLevel {
  if (unlimited || limit === null || limit === undefined) return 'unlimited'
  if (limit <= 0) return used > 0 ? 'over' : 'exhausted'
  if (used > limit) return 'over'
  if (used >= limit) return 'exhausted'
  const pct = (used / limit) * 100
  if (pct >= 95) return 'critical'
  if (pct >= 80) return 'warn'
  return 'ok'
}

export function usageBarWidth(used: number, limit: number | null | undefined): number {
  if (limit === null || limit === undefined || limit <= 0) return 0
  return Math.min(100, Math.max(0, (used / limit) * 100))
}

export function usageLevelText(
  level: UsageLevel,
  used = 0,
  limit = 0,
  format: (value: number) => string = String,
): string {
  switch (level) {
    case 'unlimited':
      return '不限'
    case 'warn':
      return '接近上限'
    case 'critical':
      return '即将用尽'
    case 'exhausted':
      return '已用尽'
    case 'over':
      return `已超出上限 ${format(Math.max(used - limit, 0))}`
    default:
      return '用量正常'
  }
}

export function usageValueClass(level: UsageLevel): string {
  if (level === 'warn') return 'font-medium text-warn'
  if (level === 'critical' || level === 'exhausted' || level === 'over') return 'font-medium text-danger'
  return 'text-ink-soft'
}

export function usageFillClass(level: UsageLevel): string {
  if (level === 'warn') return 'bg-warn'
  if (level === 'critical' || level === 'exhausted' || level === 'over') return 'bg-danger'
  return 'bg-brand'
}

export function afLimitText(limit: number, unlimited = false): string {
  return unlimited ? '不限' : String(limit)
}

export function planMemoryText(memoryLimit: number | null | undefined): string {
  if (memoryLimit === undefined) return '—'
  if (memoryLimit === null) return '不限'
  return `${memoryLimit} 条`
}

export function planModelText(plan: { key: string; models?: string[] | null }): string {
  const tone = planToneOf(String(plan.key))
  const base =
    tone === 'pro' || tone === 'owner' ? '全部高级模型' : tone === 'plus' ? '更多高级模型' : '基础模型'
  if (Array.isArray(plan.models) && plan.models.length === 0) return '暂未开放'
  return base
}

const PLAN_ROW_LABELS = [
  '每月 AF 额度',
  '每日 AF 额度',
  '记忆条目额度',
  '存储空间',
  '单文件上传上限',
  '请求速率',
  '可用模型',
]

export function planRows(plan: PlanFacts | null): PlanRow[] {
  if (!plan) return PLAN_ROW_LABELS.map((label) => ({ label, value: '—' }))
  const unlimited = planToneOf(plan.key) === 'owner'
  return [
    { label: '每月 AF 额度', value: afLimitText(plan.monthlyAf, unlimited) },
    { label: '每日 AF 额度', value: afLimitText(plan.dailyAf, unlimited) },
    { label: '记忆条目额度', value: planMemoryText(plan.memoryLimit) },
    { label: '存储空间', value: formatBytes(plan.storageMb * 1024 * 1024) },
    { label: '单文件上传上限', value: plan.maxUploadMb > 0 ? `${plan.maxUploadMb} MB` : '不限' },
    { label: '请求速率', value: plan.rateMultiplier > 0 ? `×${plan.rateMultiplier}` : '不限速' },
    { label: '可用模型', value: planModelText(plan) },
  ]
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
