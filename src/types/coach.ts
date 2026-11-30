import type { SubjectKey } from 'xiaobo-ui'

export type { SubjectKey }

export type CoachRole = 'user' | 'assistant'

export type CoachMessageStatus = 'pending' | 'streaming' | 'done' | 'error' | 'aborted'

export type CoachToolCallStatus = 'running' | 'success' | 'error'

export interface CoachToolEvent {
  id: string
  round: number
  name: string
  description: string
  summary: string
  status: CoachToolCallStatus
  code?: string
  durationMs?: number
}

export type CoachContextRefKind = 'composition_work' | 'word' | 'problem'

export interface CoachPlotFunction {
  expression: string
  label?: string
}

export interface CoachPlotArtifact {
  type: 'plot'
  title?: string
  spec: {
    functions: CoachPlotFunction[]
    xRange: [number, number]
    yRange: [number, number]
  }
}

export interface CoachMermaidArtifact {
  type: 'mermaid'
  title?: string
  source: string
}

export interface CoachWebSource {
  title: string
  url: string
  content: string
  truncated: boolean
  publishedDate: string | null
  score: number | null
}

export interface CoachWebSourcesArtifact {
  type: 'web_sources'
  title?: string
  query: string
  results: CoachWebSource[]
  truncated: boolean
  provider?: string
  searchedAt?: string
  fetchedAt?: string
  requestId?: string
}

export interface CoachWebCaptureArtifact {
  type: 'web_capture'
  title?: string
  captureId: number
  url: string | null
  mime: string
  sha256: string
  textLength: number
  extractionStatus: 'ready' | 'needs_ocr' | 'unavailable'
  truncated: boolean
}

export interface CoachMathBankDraftArtifact {
  type: 'math_bank_draft'
  title?: string
  draftId: number
  recordCount: number
  status: 'draft' | 'validated' | 'conflict' | 'applied'
}

export type CoachArtifact = CoachPlotArtifact | CoachMermaidArtifact | CoachWebSourcesArtifact | CoachWebCaptureArtifact | CoachMathBankDraftArtifact

export interface CoachContextRef {
  kind: CoachContextRefKind
  id: number
}

export interface CoachContext {
  subject: SubjectKey
  title: string
  source?: string
  content?: string
  ref?: CoachContextRef
}

export interface CoachMessage {
  id: string
  role: CoachRole
  content: string
  status: CoachMessageStatus
  createdAt: string
  errorCode?: string
  requestId?: string
  serverId?: number
  memoryCount?: number
  artifacts?: CoachArtifact[]
  toolEvents?: CoachToolEvent[]
  progressPhase?: 'analysis'
}

export interface CoachConversation {
  id: string
  title: string
  context: CoachContext | null
  messages: CoachMessage[]
  createdAt: string
  updatedAt: string
  loaded?: boolean
}

export type CoachChatRole = CoachRole | 'system'

export interface CoachChatMessage {
  role: CoachChatRole
  content: string
}

export interface CoachStreamOptions {
  messages: CoachChatMessage[]
  context?: CoachContext
  model?: string
  reasoningEnabled?: boolean
  reasoningEffort?: string
  useSearch?: boolean
  signal?: AbortSignal
  onDelta: (delta: string) => void
  onArtifact?: (artifact: CoachArtifact) => void
}

export interface CoachStreamMeta {
  promptVersion: string
  requestId: string
  sessionId: number
  userMessageId: number | null
  assistantMessageId: number
  memoryUsed?: boolean
  memoryCount?: number
}

export interface CoachSessionSummary {
  id: number
  title: string
  messageCount: number
  lastMessage: { role: string; content: string } | null
  createdAt: string
  updatedAt: string
  context?: { subject: string; title: string; source?: string } | null
}

export interface CoachSessionMessageOut {
  id: number
  role: CoachRole
  content: string
  meta: Record<string, unknown> | null
  createdAt: string
}

export interface CoachSessionDetail {
  id: number
  title: string
  messages: CoachSessionMessageOut[]
  createdAt: string
  updatedAt: string
}

export interface CoachSessionStreamOptions {
  sessionId: string
  content: string | null
  contextRef?: CoachContextRef
  pageContext?: { subject?: string; title: string; source?: string }
  useMemory?: boolean
  model?: string
  reasoningEnabled?: boolean
  reasoningEffort?: string
  useSearch?: boolean
  libraryItemIds?: string[]
  idempotencyKey?: string
  signal?: AbortSignal
  onDelta: (delta: string) => void
  onMeta?: (meta: CoachStreamMeta) => void
  onArtifact?: (artifact: CoachArtifact) => void
  onToolEvent?: (event: CoachToolEvent) => void
  onPhase?: (phase: 'analysis') => void
}

export interface CoachModelInfo {
  displayName: string | null
  logoUrl?: string | null
  contextWindow: number | null
  maxOutputTokens: number | null
  capabilities: string[]
  reasoningEfforts: string[]
  defaultReasoningEffort: string | null
  modelId?: number | null
  ratingTargetId?: number | null
  providerName?: string | null
  available?: boolean
  unavailableReason?: string | null
  rating?: CoachModelRating
}

export type ModelRatingValue = 'like' | 'dislike'

export interface CoachModelRating {
  likes: number
  dislikes: number
  sample: number
  myRating: ModelRatingValue | null
  canRate: boolean
  reason: string | null
}

export interface ModelRatingResult {
  targetId: number
  myRating: ModelRatingValue | null
  likes: number
  dislikes: number
  sample: number
}

export interface CoachModelsResponse {
  models: string[]
  default: string
  modelGate: Record<string, string>
  modelInfo: Record<string, CoachModelInfo>
}
