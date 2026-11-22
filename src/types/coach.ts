import type { SubjectKey } from 'xiaobo-ui'

export type { SubjectKey }

export type CoachRole = 'user' | 'assistant'

export type CoachMessageStatus = 'pending' | 'streaming' | 'done' | 'error' | 'aborted'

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

export type CoachArtifact = CoachPlotArtifact | CoachMermaidArtifact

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
  signal?: AbortSignal
  onDelta: (delta: string) => void
  onMeta?: (meta: CoachStreamMeta) => void
  onArtifact?: (artifact: CoachArtifact) => void
}
