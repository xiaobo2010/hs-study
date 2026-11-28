/// <reference types="vite/client" />
import { requestJson } from './client'
import { useMock } from '@/lib/mode'
import type { CursorPage } from '@/types/admin'
import type {
  AdminAiDiscoveredModels,
  AdminAiKey,
  AdminAiModel,
  AdminAiModelCapability,
  AdminAiOverview,
  AdminAiPlanGate,
  AdminAiProvider,
  AdminAiProviderTestResult,
  AdminAiStatus,
} from '@/types/adminAi'

const BASE = '/api/v1/admin/ai'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

export interface AdminAiKeysQuery {
  userId?: number
  cursor?: string
  limit?: number
}

export interface CreateAdminAiModelInput {
  name: string
  rate: number
  providerId: number
  upstreamName: string
  minPlan?: AdminAiPlanGate | null
  displayName?: string
  logoUrl?: string | null
  contextWindow?: number | null
  maxOutputTokens?: number | null
  capabilities?: AdminAiModelCapability[]
  reasoningEfforts?: string[]
  defaultReasoningEffort?: string | null
  enabled?: boolean
}

export interface UpdateAdminAiModelInput {
  rate?: number
  minPlan?: AdminAiPlanGate | null
  displayName?: string | null
  logoUrl?: string | null
  enabled?: boolean
  providerId?: number | null
  upstreamName?: string | null
  contextWindow?: number | null
  maxOutputTokens?: number | null
  capabilities?: AdminAiModelCapability[]
  reasoningEfforts?: string[]
  defaultReasoningEffort?: string | null
}

export interface CreateAdminAiProviderInput {
  name: string
  baseUrl: string
  apiKey: string
}

export interface UpdateAdminAiProviderInput {
  enabled?: boolean
  priority?: number
  name?: string
}

export interface UpdateAdminAiKeyInput {
  enabled?: boolean
  expiresAt?: string | null
}

function withQuery(path: string, params: object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value))
  }
  const qs = search.toString()
  return qs === '' ? path : `${path}?${qs}`
}

export async function fetchAdminAiOverview(period?: string): Promise<AdminAiOverview> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.fetchMockAdminAiOverview(period)
  }
  return requestJson<AdminAiOverview>(withQuery(`${BASE}/overview`, { period }))
}

export async function fetchAdminAiStatus(): Promise<AdminAiStatus> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.fetchMockAdminAiStatus()
  }
  return requestJson<AdminAiStatus>(`${BASE}/status`)
}

export async function fetchAdminAiModels(period?: string): Promise<CursorPage<AdminAiModel>> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.fetchMockAdminAiModels(period)
  }
  return requestJson<CursorPage<AdminAiModel>>(withQuery(`${BASE}/models`, { period }))
}

export async function createAdminAiModel(input: CreateAdminAiModelInput): Promise<{ model: AdminAiModel }> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.createMockAdminAiModel(input)
  }
  return requestJson<{ model: AdminAiModel }>(`${BASE}/models`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function updateAdminAiModel(id: number, input: UpdateAdminAiModelInput): Promise<{ model: AdminAiModel }> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.updateMockAdminAiModel(id, input)
  }
  return requestJson<{ model: AdminAiModel }>(`${BASE}/models/${id}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function fetchAdminAiProviders(): Promise<CursorPage<AdminAiProvider>> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.fetchMockAdminAiProviders()
  }
  return requestJson<CursorPage<AdminAiProvider>>(`${BASE}/providers`)
}

export async function createAdminAiProvider(input: CreateAdminAiProviderInput): Promise<{ provider: AdminAiProvider }> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.createMockAdminAiProvider(input)
  }
  return requestJson<{ provider: AdminAiProvider }>(`${BASE}/providers`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function updateAdminAiProvider(id: number, input: UpdateAdminAiProviderInput): Promise<{ provider: AdminAiProvider }> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.updateMockAdminAiProvider(id, input)
  }
  return requestJson<{ provider: AdminAiProvider }>(`${BASE}/providers/${id}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function rotateAdminAiProviderKey(id: number, apiKey: string): Promise<{ provider: AdminAiProvider }> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.rotateMockAdminAiProviderKey(id, apiKey)
  }
  return requestJson<{ provider: AdminAiProvider }>(`${BASE}/providers/${id}/key`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ apiKey }),
  })
}

export async function testAdminAiProvider(id: number): Promise<AdminAiProviderTestResult> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.testMockAdminAiProvider(id)
  }
  return requestJson<AdminAiProviderTestResult>(`${BASE}/providers/${id}/test`, { method: 'POST' })
}

export async function discoverAdminAiProviderModels(id: number): Promise<AdminAiDiscoveredModels> {
  if (useMock) return { items: [] }
  return requestJson<AdminAiDiscoveredModels>(`${BASE}/providers/${id}/discover-models`, { method: 'POST' })
}

export async function deleteAdminAiProvider(id: number): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.deleteMockAdminAiProvider(id)
  }
  await requestJson<unknown>(`${BASE}/providers/${id}`, { method: 'DELETE' })
}

export async function fetchAdminAiKeys(query: AdminAiKeysQuery = {}): Promise<CursorPage<AdminAiKey>> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.fetchMockAdminAiKeys(query)
  }
  return requestJson<CursorPage<AdminAiKey>>(withQuery(`${BASE}/keys`, query))
}

export async function updateAdminAiKey(id: number, input: UpdateAdminAiKeyInput): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.updateMockAdminAiKey(id, input)
  }
  await requestJson<unknown>(`${BASE}/keys/${id}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function revokeAdminAiKey(id: number): Promise<void> {
  if (useMock) {
    const mock = await import('../mock/adminAi')
    return mock.revokeMockAdminAiKey(id)
  }
  await requestJson<unknown>(`${BASE}/keys/${id}`, { method: 'DELETE' })
}
