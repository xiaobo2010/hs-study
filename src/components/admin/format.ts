export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' })
}

export function inputText(v: unknown): string {
  if (typeof v === 'string') return v
  if (typeof v === 'number') return Number.isNaN(v) ? '' : String(v)
  return ''
}

export function isExpired(iso: string | null | undefined): boolean {
  if (!iso) return false
  const d = new Date(iso)
  return !Number.isNaN(d.getTime()) && d.getTime() < Date.now()
}

export function periodOf(date: Date): string {
  return `${date.getFullYear()}${String(date.getMonth() + 1).padStart(2, '0')}`
}

export function shiftPeriod(period: string, delta: number): string {
  const y = Number(period.slice(0, 4))
  const m = Number(period.slice(4))
  return periodOf(new Date(y, m - 1 + delta, 1))
}

export function periodLabel(period: string): string {
  return `${Number(period.slice(0, 4))} 年 ${Number(period.slice(4))} 月`
}
