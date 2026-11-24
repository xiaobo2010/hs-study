/// <reference types="vite/client" />
import { ApiError, parseApiError, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { createAbortError, readSseStream } from '../lib/sse'
import { compileMathExpression } from '@/lib/math-expression'
import type {
  CoachArtifact,
  CoachModelsResponse,
  CoachRole,
  CoachSessionDetail,
  CoachSessionStreamOptions,
  CoachSessionSummary,
  CoachStreamMeta,
  CoachStreamOptions,
} from '../types/coach'

const CHAT_COMPLETIONS_PATH = '/api/v1/ai/chat/completions'
const MODELS_PATH = '/api/v1/ai/models'
const COACH_PATH = '/api/v1/coach'

export function fetchCoachModels(): Promise<CoachModelsResponse> {
  return requestJson<CoachModelsResponse>(MODELS_PATH)
}

export async function streamCoachChat(options: CoachStreamOptions): Promise<void> {
  if (useMock) {
    const { streamMockCoachChat } = await import('../mock/coach')
    return streamMockCoachChat(options)
  }
  return streamLiveChat(options)
}

export function fetchCoachSessions(params?: { cursor?: string; limit?: number }): Promise<CoachSessionSummary[]> {
  const search = new URLSearchParams()
  if (params?.cursor) search.set('cursor', params.cursor)
  if (params?.limit) search.set('limit', String(params.limit))
  const query = search.size > 0 ? `?${search.toString()}` : ''
  return requestJson<CoachSessionSummary[]>(`${COACH_PATH}/sessions${query}`)
}

export function createCoachSession(input: {
  title?: string
  messages?: Array<{ role: CoachRole; content: string }>
}): Promise<CoachSessionDetail> {
  return requestJson<CoachSessionDetail>(`${COACH_PATH}/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function fetchCoachSession(id: string): Promise<CoachSessionDetail> {
  return requestJson<CoachSessionDetail>(`${COACH_PATH}/sessions/${id}`)
}

export function patchCoachSession(id: string, input: { title: string }): Promise<CoachSessionSummary> {
  return requestJson<CoachSessionSummary>(`${COACH_PATH}/sessions/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function deleteCoachSession(id: string): Promise<void> {
  return requestJson<void>(`${COACH_PATH}/sessions/${id}`, { method: 'DELETE' })
}

export function clearCoachSessionMessages(id: string): Promise<void> {
  return requestJson<void>(`${COACH_PATH}/sessions/${id}/messages`, { method: 'DELETE' })
}

export function deleteCoachMessage(messageId: number): Promise<void> {
  return requestJson<void>(`${COACH_PATH}/messages/${messageId}`, { method: 'DELETE' })
}

interface StreamChoice {
  delta?: { content?: unknown }
  message?: { content?: unknown }
}

interface StreamFrame {
  type?: unknown
  promptVersion?: unknown
  requestId?: unknown
  sessionId?: unknown
  userMessageId?: unknown
  assistantMessageId?: unknown
  memoryUsed?: unknown
  memoryCount?: unknown
  error?: { code?: unknown; message?: unknown; request_id?: unknown }
  choices?: unknown
  artifact?: unknown
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function hasOnlyKeys(value: Record<string, unknown>, keys: string[]): boolean {
  return Object.keys(value).every((key) => keys.includes(key))
}

function parseRange(value: unknown): [number, number] | null {
  if (!Array.isArray(value) || value.length !== 2) return null
  const [min, max] = value
  if (typeof min !== 'number' || typeof max !== 'number' || !Number.isFinite(min) || !Number.isFinite(max)) return null
  if (min >= max || !Number.isFinite(max - min) || max - min < 1e-10 || Math.max(Math.abs(min), Math.abs(max)) > 1e12) return null
  return [min, max]
}

export function isSafeMermaidSource(source: string): boolean {
  if (source.length > 20000 || /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(source) || !/^(?:flowchart\s+(?:TB|TD|BT|RL|LR)\b|mindmap\b)/.test(source.trim())) return false
  return !/(?:%%\s*\{|%%\s*init|\bclick\b|<\s*\/?\s*[a-z!]|&(?:lt|gt|#\d+|#x[\da-f]+);|#(?:\d+|x[\da-f]+);|(?:https?|javascript|vbscript|data|file):|\b(?:href|src|on\w+)\s*=|::\s*(?:icon|image)|!\s*\[|@\s*\{|\b(?:url\s*\(|classDef\b|linkStyle\b|style\b)|@import|\\|^\s*---)/im.test(source)
}

export function parseCoachArtifact(value: unknown): CoachArtifact | null {
  if (!isObject(value)) return null
  if (value.title !== undefined && (typeof value.title !== 'string' || value.title.length > 160)) return null
  const title = typeof value.title === 'string' ? value.title : undefined
  if (value.type === 'plot') {
    if (!hasOnlyKeys(value, ['type', 'title', 'spec']) || !isObject(value.spec)) return null
    const spec = value.spec
    if (!hasOnlyKeys(spec, ['functions', 'xRange', 'yRange'])) return null
    const xRange = parseRange(spec.xRange)
    const yRange = parseRange(spec.yRange)
    if (!xRange || !yRange || !Array.isArray(spec.functions) || spec.functions.length < 1 || spec.functions.length > 8) return null
    const functions: Array<{ expression: string; label?: string }> = []
    for (const fn of spec.functions) {
      if (!isObject(fn) || !hasOnlyKeys(fn, ['expression', 'label']) || typeof fn.expression !== 'string' || fn.expression.length > 160 || !fn.expression.trim()) return null
      if (fn.label !== undefined && (typeof fn.label !== 'string' || fn.label.length > 80)) return null
      try {
        compileMathExpression(fn.expression)
      } catch {
        return null
      }
      functions.push({ expression: fn.expression, ...(typeof fn.label === 'string' ? { label: fn.label } : {}) })
    }
    return { type: 'plot', ...(title !== undefined ? { title } : {}), spec: { functions, xRange, yRange } }
  }
  if (value.type === 'mermaid') {
    if (!hasOnlyKeys(value, ['type', 'title', 'source']) || typeof value.source !== 'string' || !isSafeMermaidSource(value.source)) return null
    return { type: 'mermaid', ...(title !== undefined ? { title } : {}), source: value.source }
  }
  return null
}

export function parseCoachArtifacts(value: unknown): CoachArtifact[] {
  if (!Array.isArray(value)) return []
  const artifacts: CoachArtifact[] = []
  const seen = new Set<string>()
  for (const raw of value.slice(0, 12)) {
    const artifact = parseCoachArtifact(raw)
    if (!artifact) continue
    const key = JSON.stringify(artifact)
    if (seen.has(key)) continue
    seen.add(key)
    artifacts.push(artifact)
  }
  return artifacts
}

function parseFrame(raw: string): StreamFrame | null {
  if (raw === '[DONE]') return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (parsed !== null && typeof parsed === 'object') return parsed as StreamFrame
    return null
  } catch {
    return null
  }
}

function extractContent(frame: StreamFrame): string {
  if (!Array.isArray(frame.choices)) return ''
  const choice = frame.choices[0] as StreamChoice | undefined
  if (choice === null || typeof choice !== 'object') return ''
  if (choice.delta && typeof choice.delta.content === 'string') return choice.delta.content
  if (choice.message && typeof choice.message.content === 'string') return choice.message.content
  return ''
}

function extractMeta(frame: StreamFrame, headerRequestId: string | undefined): CoachStreamMeta | null {
  if (frame.type !== 'coach_meta') return null
  if (
    typeof frame.promptVersion !== 'string' ||
    typeof frame.assistantMessageId !== 'number' ||
    typeof frame.sessionId !== 'number'
  ) {
    return null
  }
  const requestId =
    typeof frame.requestId === 'string' && frame.requestId !== '' ? frame.requestId : headerRequestId ?? ''
  return {
    promptVersion: frame.promptVersion,
    requestId,
    sessionId: frame.sessionId,
    userMessageId: typeof frame.userMessageId === 'number' ? frame.userMessageId : null,
    assistantMessageId: frame.assistantMessageId,
    memoryUsed: typeof frame.memoryUsed === 'boolean' ? frame.memoryUsed : undefined,
    memoryCount: typeof frame.memoryCount === 'number' ? frame.memoryCount : undefined,
  }
}

async function streamLiveChat({ messages, model, reasoningEnabled, reasoningEffort, signal, onDelta, onArtifact }: CoachStreamOptions): Promise<void> {
  let response: Response
  try {
    response = await fetch(CHAT_COMPLETIONS_PATH, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages,
        stream: true,
        ...(model ? { model } : {}),
        ...(reasoningEnabled !== undefined ? { reasoningEnabled } : {}),
        ...(reasoningEffort ? { reasoningEffort } : {}),
      }),
      signal,
    })
  } catch (err) {
    if (signal?.aborted) throw createAbortError()
    if (err instanceof TypeError) {
      throw new ApiError('network_error', '网络异常，请检查连接后重试', 0)
    }
    throw err
  }
  if (!response.ok) throw await parseApiError(response)
  if (!response.body) throw new ApiError('stream_unavailable', '响应不包含可读流', response.status)
  const headerRequestId = response.headers.get('X-AI-Request-Id') ?? undefined
  const seenArtifacts = new Set<string>()
  await readSseStream(
    response.body,
    (raw) => {
      const frame = parseFrame(raw)
      if (frame === null) return
      if (frame.type === 'coach_artifact') {
        const artifact = parseCoachArtifact(frame.artifact)
        if (artifact && !seenArtifacts.has(JSON.stringify(artifact)) && seenArtifacts.size < 12) {
          seenArtifacts.add(JSON.stringify(artifact))
          onArtifact?.(artifact)
        }
        return
      }
      if (frame.error && typeof frame.error === 'object') {
        const code = typeof frame.error.code === 'string' && frame.error.code !== '' ? frame.error.code : 'stream_error'
        const message =
          typeof frame.error.message === 'string' && frame.error.message !== ''
            ? frame.error.message
            : '服务在流式响应中返回错误'
        const requestId =
          typeof frame.error.request_id === 'string' && frame.error.request_id !== ''
            ? frame.error.request_id
            : headerRequestId
        throw new ApiError(code, message, response.status, requestId)
      }
      const delta = extractContent(frame)
      if (delta !== '') onDelta(delta)
    },
    signal,
  )
}

export async function streamCoachSessionChat(options: CoachSessionStreamOptions): Promise<void> {
  const {
    sessionId,
    content,
    contextRef,
    pageContext,
    useMemory,
    model,
    reasoningEnabled,
    reasoningEffort,
    libraryItemIds,
    signal,
    onDelta,
    onMeta,
    onArtifact,
  } = options
  let response: Response
  try {
    response = await fetch(`${COACH_PATH}/sessions/${sessionId}/chat`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        content,
        contextRef,
        pageContext,
        useMemory,
        ...(model ? { model } : {}),
        ...(reasoningEnabled !== undefined ? { reasoningEnabled } : {}),
        ...(reasoningEffort ? { reasoningEffort } : {}),
        ...(libraryItemIds && libraryItemIds.length > 0 ? { libraryItemIds } : {}),
      }),
      signal,
    })
  } catch (err) {
    if (signal?.aborted) throw createAbortError()
    if (err instanceof TypeError) {
      throw new ApiError('network_error', '网络异常，请检查连接后重试', 0)
    }
    throw err
  }
  if (!response.ok) throw await parseApiError(response)
  if (!response.body) throw new ApiError('stream_unavailable', '响应不包含可读流', response.status)
  const headerRequestId = response.headers.get('X-AI-Request-Id') ?? undefined
  const seenArtifacts = new Set<string>()
  await readSseStream(
    response.body,
    (raw) => {
      const frame = parseFrame(raw)
      if (frame === null) return
      if (frame.type === 'coach_artifact') {
        const artifact = parseCoachArtifact(frame.artifact)
        if (artifact && !seenArtifacts.has(JSON.stringify(artifact)) && seenArtifacts.size < 12) {
          seenArtifacts.add(JSON.stringify(artifact))
          onArtifact?.(artifact)
        }
        return
      }
      const meta = extractMeta(frame, headerRequestId)
      if (meta !== null) {
        onMeta?.(meta)
        return
      }
      if (frame.error && typeof frame.error === 'object') {
        const code = typeof frame.error.code === 'string' && frame.error.code !== '' ? frame.error.code : 'stream_error'
        const message =
          typeof frame.error.message === 'string' && frame.error.message !== ''
            ? frame.error.message
            : '服务在流式响应中返回错误'
        const requestId =
          typeof frame.error.request_id === 'string' && frame.error.request_id !== ''
            ? frame.error.request_id
            : headerRequestId
        throw new ApiError(code, message, response.status, requestId)
      }
      const delta = extractContent(frame)
      if (delta !== '') onDelta(delta)
    },
    signal,
  )
}
