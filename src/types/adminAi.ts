export type AdminAiPlanGate = 'free' | 'premium' | 'ultra' | 'owner'
export type AdminAiModelCapability = 'text' | 'vision' | 'reasoning' | 'thinking_toggle'
export type AdminAiModelBindingStatus = 'bound' | 'pending'

export interface AdminAiUsage {
  calls: number
  units: number
}

export interface AdminAiModel {
  id: number
  name: string
  displayName: string | null
  logoUrl?: string | null
  providerId?: number | null
  providerName?: string | null
  upstreamName?: string | null
  bindingStatus?: AdminAiModelBindingStatus
  contextWindow?: number | null
  maxOutputTokens?: number | null
  capabilities?: AdminAiModelCapability[]
  reasoningEfforts?: string[]
  reasoningEffortsKnown?: boolean
  defaultReasoningEffort?: string | null
  rate: number
  minPlan: AdminAiPlanGate | null
  enabled: boolean
  updatedBy: number | null
  updatedAt: string
  usage: AdminAiUsage | null
}

export interface AdminAiDiscoveredModel {
  upstreamName: string
  name: string | null
  contextWindow: number | null
  maxOutputTokens: number | null
  capabilities: AdminAiModelCapability[]
  reasoningEfforts: string[]
  reasoningEffortsKnown?: boolean
  defaultReasoningEffort?: string | null
  rate: number | null
}

export interface AdminAiDiscoveredModels {
  items: AdminAiDiscoveredModel[]
}

export interface AdminAiProvider {
  id: number
  name: string
  baseUrlHost: string
  keyHint: string
  enabled: boolean
  priority: number
  lastUsedAt: string | null
  lastOkAt: string | null
  lastErrorCode: string | null
  lastErrorAt: string | null
  createdAt: string
}

export interface AdminAiKey {
  id: number
  userId: number
  username: string
  name: string
  keyHint: string
  enabled: boolean
  expiresAt: string | null
  lastUsedAt: string | null
  createdAt: string
  usage: AdminAiUsage | null
}

export interface AdminAiOverviewModelRow {
  model: string
  calls: number
  units: number
  promptTokens: number
  completionTokens: number
}

export interface AdminAiOverviewStatusRow {
  status: string
  calls: number
}

export interface AdminAiOverviewErrorRow {
  errorCode: string | null
  calls: number
}

export interface AdminAiLatency {
  avgMs: number
  p50Ms: number
  p95Ms: number
}

export interface AdminAiOverview {
  period: string
  totals: AdminAiUsage
  byModel: AdminAiOverviewModelRow[]
  byStatus: AdminAiOverviewStatusRow[]
  byErrorCode: AdminAiOverviewErrorRow[]
  latency: AdminAiLatency | null
}

export interface AdminAiStatus {
  upstreamConfigured: boolean
  defaultModel: string | null
  ocrMode: string
  ocrEngine: string
  providersEnabled: number
  modelCount: number
  rateLimitStore: 'redis' | 'memory'
  pendingSettlements?: number
  settlementFailures?: number
  activeReservations?: number
  slots: { limit: number; inUse: number; waiting: number }
}

export interface AdminAiProviderTestResult {
  ok: boolean
  latencyMs: number
  errorCode: string | null
}
