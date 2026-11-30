import { ApiError, delay } from '@/api/client'
import type { CursorPage } from '@/types/admin'
import type {
  AdminAiKey,
  AdminAiModel,
  AdminAiOverview,
  AdminAiOverviewErrorRow,
  AdminAiOverviewModelRow,
  AdminAiOverviewStatusRow,
  AdminAiPlanGate,
  AdminAiProvider,
  AdminAiProviderTestResult,
  AdminAiStatus,
  AdminAiUsage,
} from '@/types/adminAi'
import type {
  AdminAiKeysQuery,
  CreateAdminAiModelInput,
  CreateAdminAiProviderInput,
  UpdateAdminAiKeyInput,
  UpdateAdminAiModelInput,
  UpdateAdminAiProviderInput,
} from '@/api/adminAi'

const DAY_MS = 86400000
const HOUR_MS = 3600000
const DEFAULT_LIMIT = 20
const MAX_LIMIT = 100

function daysAgo(days: number): string {
  return new Date(Date.now() - days * DAY_MS).toISOString()
}

function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * HOUR_MS).toISOString()
}

function daysFromNow(days: number): string {
  return new Date(Date.now() + days * DAY_MS).toISOString()
}

function currentPeriod(): string {
  const now = new Date()
  return `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}`
}

function previousPeriod(): string {
  const d = new Date()
  d.setMonth(d.getMonth() - 1)
  return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}`
}

interface MockModelRecord {
  id: number
  name: string
  displayName: string | null
  logoUrl: string | null
  rate: number
  minPlan: AdminAiPlanGate | null
  enabled: boolean
  updatedBy: number | null
  updatedAt: string
  usage: AdminAiUsage | null
  prevUsage: AdminAiUsage | null
}

interface MockProviderRecord extends AdminAiProvider {
  apiKey: string
}

let nextModelId = 6

const models: MockModelRecord[] = [
  {
    id: 1,
    name: 'deepseek-v3',
    displayName: 'DeepSeek V3 · 通用',
    logoUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAATUlEQVR42u3WsQkAMAgEQDdJnQncf7KkThEIQsDi5Cvh4TqNMbNVAggICAgICAgIqNhclwE6Qe97ICAgICCnoxvIPwQEBAQEBAQE9CUbOUMqvM6jEiMAAAAASUVORK5CYII=',
    rate: 1,
    minPlan: null,
    enabled: true,
    updatedBy: 1,
    updatedAt: daysAgo(14),
    usage: { calls: 1820, units: 1820 },
    prevUsage: { calls: 980, units: 980 },
  },
  {
    id: 2,
    name: 'deepseek-r1',
    displayName: 'DeepSeek R1 · 推理',
    logoUrl: null,
    rate: 3,
    minPlan: 'premium',
    enabled: true,
    updatedBy: 1,
    updatedAt: daysAgo(9),
    usage: { calls: 412, units: 1236 },
    prevUsage: { calls: 180, units: 540 },
  },
  {
    id: 3,
    name: 'qwen-vl-plus',
    displayName: 'Qwen-VL · 图像理解',
    logoUrl: null,
    rate: 2,
    minPlan: null,
    enabled: true,
    updatedBy: null,
    updatedAt: daysAgo(60),
    usage: { calls: 156, units: 312 },
    prevUsage: null,
  },
  {
    id: 4,
    name: 'glm-4-flash',
    displayName: null,
    logoUrl: null,
    rate: 0.5,
    minPlan: null,
    enabled: false,
    updatedBy: 1,
    updatedAt: daysAgo(5),
    usage: null,
    prevUsage: null,
  },
  {
    id: 5,
    name: 'deepseek-v3.2-pro',
    displayName: 'DeepSeek V3.2 Pro · 旗舰',
    logoUrl: null,
    rate: 5,
    minPlan: 'ultra',
    enabled: true,
    updatedBy: 1,
    updatedAt: daysAgo(2),
    usage: { calls: 96, units: 480 },
    prevUsage: null,
  },
]

let nextProviderId = 3

const providers: MockProviderRecord[] = [
  {
    id: 1,
    name: 'DeepSeek 官方',
    baseUrlHost: 'api.deepseek.com',
    keyHint: 'sk-a9…f21c',
    enabled: true,
    priority: 10,
    lastUsedAt: hoursAgo(1),
    lastOkAt: hoursAgo(1),
    lastErrorCode: null,
    lastErrorAt: null,
    createdAt: daysAgo(120),
    apiKey: 'sk-aaaaaaaaaaaaaaaaaaaa-f21c',
  },
  {
    id: 2,
    name: 'SiliconFlow 中转',
    baseUrlHost: 'api.siliconflow.cn',
    keyHint: 'sk-c4…88de',
    enabled: true,
    priority: 20,
    lastUsedAt: hoursAgo(3),
    lastOkAt: daysAgo(1),
    lastErrorCode: 'upstream_5xx',
    lastErrorAt: hoursAgo(3),
    createdAt: daysAgo(45),
    apiKey: 'sk-cccccccccccccccccccc-88de',
  },
]

let nextKeyId = 7

const keys: AdminAiKey[] = [
  {
    id: 1,
    userId: 1,
    username: 'xiaobo',
    name: '主力脚本',
    keyHint: 'sk-hs-ai…k3f',
    enabled: true,
    expiresAt: null,
    lastUsedAt: hoursAgo(2),
    createdAt: daysAgo(60),
    usage: { calls: 186, units: 244 },
  },
  {
    id: 2,
    userId: 1,
    username: 'xiaobo',
    name: '旧测试机',
    keyHint: 'sk-hs-ai…9dx',
    enabled: true,
    expiresAt: daysAgo(5),
    lastUsedAt: daysAgo(6),
    createdAt: daysAgo(90),
    usage: { calls: 12, units: 12 },
  },
  {
    id: 3,
    userId: 2,
    username: 'chenjia',
    name: '默认密钥',
    keyHint: 'sk-hs-ai…7q2',
    enabled: true,
    expiresAt: null,
    lastUsedAt: hoursAgo(8),
    createdAt: daysAgo(30),
    usage: { calls: 64, units: 88 },
  },
  {
    id: 4,
    userId: 2,
    username: 'chenjia',
    name: '备份机',
    keyHint: 'sk-hs-ai…m01',
    enabled: false,
    expiresAt: null,
    lastUsedAt: daysAgo(20),
    createdAt: daysAgo(25),
    usage: { calls: 8, units: 10 },
  },
  {
    id: 5,
    userId: 4,
    username: 'wangmohan',
    name: '错题本插件',
    keyHint: 'sk-hs-ai…v8t',
    enabled: true,
    expiresAt: daysFromNow(20),
    lastUsedAt: daysAgo(1),
    createdAt: daysAgo(12),
    usage: { calls: 120, units: 356 },
  },
  {
    id: 6,
    userId: 4,
    username: 'wangmohan',
    name: '手机端',
    keyHint: 'sk-hs-ai…q4w',
    enabled: true,
    expiresAt: null,
    lastUsedAt: null,
    createdAt: daysAgo(2),
    usage: null,
  },
]

function normalizeLimit(limit?: number): number {
  if (limit === undefined) return DEFAULT_LIMIT
  return Math.min(Math.max(Math.trunc(limit), 1), MAX_LIMIT)
}

function parseCursor(cursor?: string): number {
  if (cursor === undefined) return 0
  if (!/^\d+$/.test(cursor)) throw new ApiError('invalid_cursor', '游标格式不正确', 422)
  return Number(cursor)
}

function paginate<T>(items: T[], cursor: string | undefined, limit: number): CursorPage<T> {
  const offset = parseCursor(cursor)
  const page = items.slice(offset, offset + limit)
  const nextOffset = offset + page.length
  return { items: page, nextCursor: nextOffset < items.length ? String(nextOffset) : null }
}

function toAdminModel(m: MockModelRecord, period: string): AdminAiModel {
  const usage = period === currentPeriod() ? m.usage : period === previousPeriod() ? m.prevUsage : null
  return {
    id: m.id,
    name: m.name,
    displayName: m.displayName,
    logoUrl: m.logoUrl,
    rate: m.rate,
    minPlan: m.minPlan,
    enabled: m.enabled,
    updatedBy: m.updatedBy,
    updatedAt: m.updatedAt,
    usage,
  }
}

function toAdminProvider(p: MockProviderRecord): AdminAiProvider {
  const { apiKey: _apiKey, ...rest } = p
  return { ...rest }
}

function findModel(id: number): MockModelRecord {
  const m = models.find((it) => it.id === id)
  if (m === undefined) throw new ApiError('not_found', '模型不存在', 404)
  return m
}

function findProvider(id: number): MockProviderRecord {
  const p = providers.find((it) => it.id === id)
  if (p === undefined) throw new ApiError('not_found', '上游不存在', 404)
  return p
}

function findKey(id: number): AdminAiKey {
  const k = keys.find((it) => it.id === id)
  if (k === undefined) throw new ApiError('not_found', '密钥不存在', 404)
  return k
}

function keyHintOf(apiKey: string): string {
  return `${apiKey.slice(0, 5)}…${apiKey.slice(-4)}`
}

const emptyOverview = (period: string): AdminAiOverview => ({
  period,
  totals: { calls: 0, units: 0 },
  byModel: [],
  byStatus: [],
  byErrorCode: [],
  latency: null,
})

export async function fetchMockAdminAiOverview(period?: string): Promise<AdminAiOverview> {
  await delay()
  const p = period ?? currentPeriod()
  if (p === currentPeriod()) {
    const byModel: AdminAiOverviewModelRow[] = [
      {
        model: 'deepseek-v3',
        calls: 1820,
        units: 1820,
        promptTokens: 1240000,
        completionTokens: 386000,
      },
      {
        model: 'deepseek-r1',
        calls: 412,
        units: 1236,
        promptTokens: 512000,
        completionTokens: 640000,
      },
      {
        model: 'qwen-vl-plus',
        calls: 156,
        units: 312,
        promptTokens: 96000,
        completionTokens: 48000,
      },
    ]
    const byStatus: AdminAiOverviewStatusRow[] = [
      { status: 'ok', calls: 2312 },
      { status: 'rate_limited', calls: 34 },
      { status: 'upstream_error', calls: 42 },
    ]
    const byErrorCode: AdminAiOverviewErrorRow[] = [
      { errorCode: 'rate_limited', calls: 34 },
      { errorCode: 'upstream_5xx', calls: 30 },
      { errorCode: null, calls: 12 },
    ]
    return {
      period: p,
      totals: { calls: 2388, units: 3368 },
      byModel,
      byStatus,
      byErrorCode,
      latency: { avgMs: 1240, p50Ms: 860, p95Ms: 4300 },
    }
  }
  if (p === previousPeriod()) {
    return {
      period: p,
      totals: { calls: 1160, units: 1520 },
      byModel: [
        { model: 'deepseek-v3', calls: 980, units: 980, promptTokens: 642000, completionTokens: 208000 },
        { model: 'deepseek-r1', calls: 180, units: 540, promptTokens: 226000, completionTokens: 290000 },
      ],
      byStatus: [
        { status: 'ok', calls: 1148 },
        { status: 'upstream_error', calls: 12 },
      ],
      byErrorCode: [{ errorCode: 'upstream_5xx', calls: 12 }],
      latency: { avgMs: 980, p50Ms: 720, p95Ms: 3100 },
    }
  }
  return emptyOverview(p)
}

export async function fetchMockAdminAiStatus(): Promise<AdminAiStatus> {
  await delay()
  return {
    upstreamConfigured: providers.length > 0,
    defaultModel: 'deepseek-v3',
    ocrMode: 'ocr',
    ocrEngine: 'qwen-vl-plus',
    providersEnabled: providers.filter((p) => p.enabled).length,
    modelCount: models.length,
    rateLimitStore: 'redis',
    pendingSettlements: 0,
    settlementFailures: 0,
    activeReservations: 3,
    slots: { limit: 8, inUse: 3, waiting: 0 },
  }
}

export async function fetchMockAdminAiModels(period?: string): Promise<CursorPage<AdminAiModel>> {
  await delay()
  return paginate(models.map((m) => toAdminModel(m, period ?? currentPeriod())), undefined, 100)
}

export async function createMockAdminAiModel(input: CreateAdminAiModelInput): Promise<{ model: AdminAiModel }> {
  await delay()
  const name = input.name.trim()
  if (name === '') throw new ApiError('validation_error', '模型名不能为空', 422)
  if (!Number.isFinite(input.rate) || input.rate <= 0) {
    throw new ApiError('validation_error', '倍率必须是正数', 422)
  }
  if (models.some((m) => m.name === name)) {
    throw new ApiError('duplicate_model', '同名模型已存在', 422)
  }
  const record: MockModelRecord = {
    id: nextModelId,
    name,
    displayName: input.displayName?.trim() !== '' ? input.displayName!.trim() : null,
    logoUrl: input.logoUrl != null && input.logoUrl.trim() !== '' ? input.logoUrl.trim() : null,
    rate: input.rate,
    minPlan: input.minPlan ?? null,
    enabled: input.enabled ?? true,
    updatedBy: 1,
    updatedAt: new Date().toISOString(),
    usage: null,
    prevUsage: null,
  }
  nextModelId += 1
  models.unshift(record)
  return { model: toAdminModel(record, currentPeriod()) }
}

export async function updateMockAdminAiModel(id: number, input: UpdateAdminAiModelInput): Promise<{ model: AdminAiModel }> {
  await delay()
  const m = findModel(id)
  if (input.rate !== undefined) {
    if (!Number.isFinite(input.rate) || input.rate <= 0) {
      throw new ApiError('validation_error', '倍率必须是正数', 422)
    }
    m.rate = input.rate
  }
  if (input.minPlan !== undefined) m.minPlan = input.minPlan
  if (input.displayName !== undefined) {
    m.displayName = input.displayName === null ? null : input.displayName.trim() === '' ? null : input.displayName.trim()
  }
  if (input.logoUrl !== undefined) {
    m.logoUrl = input.logoUrl === null ? null : input.logoUrl.trim() === '' ? null : input.logoUrl.trim()
  }
  if (input.enabled !== undefined) m.enabled = input.enabled
  m.updatedBy = 1
  m.updatedAt = new Date().toISOString()
  return { model: toAdminModel(m, currentPeriod()) }
}

export async function fetchMockAdminAiProviders(): Promise<CursorPage<AdminAiProvider>> {
  await delay()
  return paginate(providers.map(toAdminProvider), undefined, 100)
}

export async function createMockAdminAiProvider(
  input: CreateAdminAiProviderInput,
): Promise<{ provider: AdminAiProvider }> {
  await delay()
  const name = input.name.trim()
  const apiKey = input.apiKey.trim()
  if (name === '') throw new ApiError('validation_error', '上游名称不能为空', 422)
  if (apiKey === '') throw new ApiError('validation_error', 'API Key 不能为空', 422)
  let host: string
  try {
    host = new URL(input.baseUrl).host
  } catch {
    throw new ApiError('validation_error', 'Base URL 格式不正确，需要完整 http(s) 地址', 422)
  }
  if (host === '') throw new ApiError('validation_error', 'Base URL 缺少主机名', 422)
  const record: MockProviderRecord = {
    id: nextProviderId,
    name,
    baseUrlHost: host,
    keyHint: keyHintOf(apiKey),
    enabled: true,
    priority: 30,
    lastUsedAt: null,
    lastOkAt: null,
    lastErrorCode: null,
    lastErrorAt: null,
    createdAt: new Date().toISOString(),
    apiKey,
  }
  nextProviderId += 1
  providers.push(record)
  return { provider: toAdminProvider(record) }
}

export async function updateMockAdminAiProvider(
  id: number,
  input: UpdateAdminAiProviderInput,
): Promise<{ provider: AdminAiProvider }> {
  await delay()
  const p = findProvider(id)
  if (input.enabled !== undefined) p.enabled = input.enabled
  if (input.priority !== undefined) p.priority = input.priority
  if (input.name !== undefined && input.name.trim() !== '') p.name = input.name.trim()
  return { provider: toAdminProvider(p) }
}

export async function rotateMockAdminAiProviderKey(
  id: number,
  apiKey: string,
): Promise<{ provider: AdminAiProvider }> {
  await delay()
  const p = findProvider(id)
  const key = apiKey.trim()
  if (key === '') throw new ApiError('validation_error', '新密钥不能为空', 422)
  p.apiKey = key
  p.keyHint = keyHintOf(key)
  return { provider: toAdminProvider(p) }
}

export async function testMockAdminAiProvider(id: number): Promise<AdminAiProviderTestResult> {
  await delay(600)
  const p = findProvider(id)
  if (p.lastErrorCode !== null) {
    return { ok: false, latencyMs: 5000, errorCode: p.lastErrorCode }
  }
  p.lastOkAt = new Date().toISOString()
  return { ok: true, latencyMs: 240 + (p.id * 137) % 420, errorCode: null }
}

export async function deleteMockAdminAiProvider(id: number): Promise<void> {
  await delay()
  const index = providers.findIndex((it) => it.id === id)
  if (index === -1) throw new ApiError('not_found', '上游不存在', 404)
  providers.splice(index, 1)
}

export async function fetchMockAdminAiKeys(query: AdminAiKeysQuery = {}): Promise<CursorPage<AdminAiKey>> {
  await delay()
  const filtered =
    query.userId === undefined ? keys : keys.filter((k) => k.userId === query.userId)
  return paginate(filtered.map((k) => ({ ...k, usage: k.usage ? { ...k.usage } : null })), query.cursor, normalizeLimit(query.limit))
}

export async function updateMockAdminAiKey(id: number, input: UpdateAdminAiKeyInput): Promise<void> {
  await delay()
  const k = findKey(id)
  if (input.enabled !== undefined) k.enabled = input.enabled
  if (input.expiresAt !== undefined) k.expiresAt = input.expiresAt
}

export async function revokeMockAdminAiKey(id: number): Promise<void> {
  await delay()
  const index = keys.findIndex((it) => it.id === id)
  if (index === -1) throw new ApiError('not_found', '密钥不存在', 404)
  keys.splice(index, 1)
}
