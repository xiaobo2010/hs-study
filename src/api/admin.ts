/// <reference types="vite/client" />
import { notWiredError, requestJson } from './client'
import { useMock } from '@/lib/mode'
import type {
  AdminContentItem,
  AdminContentItemType,
  AdminMaterialItem,
  AdminRedeemCode,
  AdminUser,
  AdminUserDetail,
  AdminUsageSummary,
  AdminVariantItem,
  CursorPage,
  PlanKey,
} from '@/types/admin'

const BASE = '/api/v1/admin'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

export interface AdminUsersQuery {
  q?: string
  cursor?: string
  limit?: number
}

export interface RedeemCodesQuery {
  cursor?: string
  limit?: number
}

export interface CreateRedeemCodeInput {
  af?: number
  plan?: PlanKey
  planDays?: number
  maxUses: number
  expiresInDays?: number
  note?: string
}

export interface UpdateRedeemCodeInput {
  enabled?: boolean
  note?: string
}

export interface PendingContentQuery {
  itemType?: AdminContentItemType
  subject?: string
  kind?: string
  cursor?: string
  limit?: number
}

export type AdminReviewedContentItem = AdminContentItem & {
  reviewStatus?: 'pending' | 'retained' | 'removed'
  reviewNote?: string | null
  version?: number
}

export interface AdminContentReviewInput {
  decision: 'retain' | 'remove'
  note?: string
  expectedVersion?: number
}

function withQuery(path: string, params: object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value))
  }
  const qs = search.toString()
  return qs === '' ? path : `${path}?${qs}`
}

export async function fetchAdminUsers(query: AdminUsersQuery = {}): Promise<CursorPage<AdminUser>> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.fetchMockAdminUsers(query)
  }
  return requestJson<CursorPage<AdminUser>>(withQuery(`${BASE}/users`, query))
}

export async function fetchAdminUser(id: number): Promise<AdminUserDetail> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.fetchMockAdminUser(id)
  }
  return requestJson<AdminUserDetail>(`${BASE}/users/${id}`)
}

export async function updateAdminQuotaLimit(id: number, limit: number): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.updateMockAdminQuotaLimit(id, limit)
  }
  await requestJson<unknown>(`${BASE}/users/${id}/quota/limit`, {
    method: 'PUT',
    headers: JSON_HEADERS,
    body: JSON.stringify({ limit }),
  })
}

export async function resetAdminQuota(id: number): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.resetMockAdminQuota(id)
  }
  await requestJson<unknown>(`${BASE}/users/${id}/quota/reset`, {
    method: 'POST',
    headers: JSON_HEADERS,
  })
}

export async function updateAdminPlan(id: number, plan: PlanKey, expiresAt?: string): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.updateMockAdminPlan(id, plan, expiresAt)
  }
  const body: Record<string, unknown> = { plan }
  if (expiresAt !== undefined) body.expiresAt = expiresAt
  await requestJson<unknown>(`${BASE}/users/${id}/plan`, {
    method: 'PUT',
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  })
}

export async function fetchRedeemCodes(query: RedeemCodesQuery = {}): Promise<CursorPage<AdminRedeemCode>> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.fetchMockRedeemCodes(query)
  }
  return requestJson<CursorPage<AdminRedeemCode>>(withQuery(`${BASE}/redeem-codes`, query))
}

export async function createRedeemCode(input: CreateRedeemCodeInput): Promise<{ code: string; item: AdminRedeemCode }> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.createMockRedeemCode(input)
  }
  const grants: Record<string, unknown> = {}
  if (input.af !== undefined) grants.af = input.af
  if (input.plan !== undefined) grants.plan = input.plan
  if (input.planDays !== undefined) grants.planDays = input.planDays
  const body: Record<string, unknown> = { grants, maxUses: input.maxUses }
  if (input.expiresInDays !== undefined) body.expiresInDays = input.expiresInDays
  if (input.note !== undefined) body.note = input.note
  return requestJson<{ code: string; item: AdminRedeemCode }>(`${BASE}/redeem-codes`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  })
}

export async function updateRedeemCode(id: number, input: UpdateRedeemCodeInput): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.updateMockRedeemCode(id, input)
  }
  const body: Record<string, unknown> = {}
  if (input.enabled !== undefined) body.enabled = input.enabled
  if (input.note !== undefined) body.note = input.note
  await requestJson<unknown>(`${BASE}/redeem-codes/${id}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  })
}

export async function fetchAdminUsage(period: string): Promise<AdminUsageSummary> {
  if (useMock) {
    const mock = await import('../mock/admin')
    return mock.fetchMockAdminUsage(period)
  }
  return requestJson<AdminUsageSummary>(withQuery(`${BASE}/usage/summary`, { period }))
}

export async function fetchPendingContent(query: PendingContentQuery = {}): Promise<CursorPage<AdminReviewedContentItem>> {
  const itemType: AdminContentItemType = query.itemType ?? 'variant'
  if (useMock) {
    throw notWiredError('演示模式下的生成内容复核')
  }
  if (itemType === 'variant') {
    const page = await requestJson<CursorPage<AdminVariantItem & AdminReviewedContentItem>>(
      withQuery(`${BASE}/content/pending`, { ...query, itemType }),
    )
    return { ...page, items: page.items.map((item): AdminReviewedContentItem => ({ ...item, itemType })) }
  }
  const page = await requestJson<CursorPage<AdminMaterialItem & AdminReviewedContentItem>>(
    withQuery(`${BASE}/content/pending`, { ...query, itemType }),
  )
  return { ...page, items: page.items.map((item): AdminReviewedContentItem => ({ ...item, itemType })) }
}

export async function reviewAdminContent(
  itemType: AdminContentItemType,
  itemId: number,
  input: AdminContentReviewInput,
): Promise<void> {
  if (useMock) throw notWiredError('演示模式下的生成内容复核')
  await requestJson<unknown>(`${BASE}/content/${itemType}/${itemId}/review`, {
    method: 'PATCH', headers: JSON_HEADERS, body: JSON.stringify(input),
  })
}

export async function verifyAdminContent(
  itemType: AdminContentItemType,
  itemId: number,
  status: 'verified' | 'failed',
  note?: string,
): Promise<void> {
  return reviewAdminContent(itemType, itemId, { decision: status === 'verified' ? 'retain' : 'remove', note })
}
