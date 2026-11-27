/// <reference types="vite/client" />
import { ApiError, parseApiError, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { createAbortError, readSseStream } from '../lib/sse'
import { compileMathExpression } from '@/lib/math-expression'
import { safeWebUrl } from './web-search'
import type {
  CoachArtifact,
  CoachModelsResponse,
  CoachRole,
  CoachSessionDetail,
  CoachSessionStreamOptions,
  CoachSessionSummary,
  CoachStreamMeta,
  CoachStreamOptions,
  CoachWebSource,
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
  if (value.type === 'web_capture') {
    if (!hasOnlyKeys(value, ['type', 'title', 'captureId', 'url', 'mime', 'sha256', 'textLength', 'extractionStatus', 'truncated'])) return null
    if (typeof value.captureId !== 'number' || !Number.isSafeInteger(value.captureId) || value.captureId <= 0) return null
    const url = value.url === null ? null : safeWebUrl(value.url)
    if (value.url !== null && url === null) return null
    if (typeof value.mime !== 'string' || !/^(?:text\/(?:html|plain|markdown|x-tex|x-latex|latex)|application\/(?:json|pdf|x-tex|x-latex)|image\/(?:png|jpeg|webp))$/.test(value.mime)) return null
    if (typeof value.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(value.sha256)) return null
    if (typeof value.textLength !== 'number' || !Number.isSafeInteger(value.textLength) || value.textLength < 0 || value.textLength > 80000) return null
    if (value.extractionStatus !== 'ready' && value.extractionStatus !== 'needs_ocr' && value.extractionStatus !== 'unavailable') return null
    if (typeof value.truncated !== 'boolean') return null
    return {
      type: 'web_capture', ...(title !== undefined ? { title } : {}),
      captureId: value.captureId, url, mime: value.mime, sha256: value.sha256,
      textLength: value.textLength, extractionStatus: value.extractionStatus, truncated: value.truncated,
    }
  }
  if (value.type === 'math_bank_draft') {
    if (!hasOnlyKeys(value, ['type', 'title', 'draftId', 'recordCount', 'status'])) return null
    if (typeof value.draftId !== 'number' || !Number.isSafeInteger(value.draftId) || value.draftId <= 0) return null
    if (typeof value.recordCount !== 'number' || !Number.isSafeInteger(value.recordCount) || value.recordCount < 1 || value.recordCount > 20) return null
    if (value.status !== 'draft' && value.status !== 'validated' && value.status !== 'conflict' && value.status !== 'applied') return null
    return { type: 'math_bank_draft', ...(title !== undefined ? { title } : {}), draftId: value.draftId, recordCount: value.recordCount, status: value.status }
  }
  if (value.type === 'web_sources') {
    if (!hasOnlyKeys(value, ['type', 'title', 'query', 'results', 'provider', 'searchedAt', 'fetchedAt', 'requestId', 'truncated'])) return null
    if (typeof value.query !== 'string' || !value.query.trim() || value.query.length > 2048) return null
    if (!Array.isArray(value.results) || value.results.length < 1 || value.results.length > 8) return null
    if (value.truncated !== undefined && typeof value.truncated !== 'boolean') return null
    if (value.provider !== undefined && (typeof value.provider !== 'string' || value.provider.length > 40)) return null
    if (value.searchedAt !== undefined && (typeof value.searchedAt !== 'string' || value.searchedAt.length > 40)) return null
    if (value.fetchedAt !== undefined && (typeof value.fetchedAt !== 'string' || value.fetchedAt.length > 40)) return null
    if (value.requestId !== undefined && value.requestId !== null && (typeof value.requestId !== 'string' || value.requestId.length > 128)) return null
    const results: CoachWebSource[] = []
    for (const raw of value.results) {
      if (!isObject(raw) || !hasOnlyKeys(raw, ['title', 'url', 'content', 'truncated', 'publishedDate', 'score'])) return null
      const url = safeWebUrl(raw.url)
      if (url === null) return null
      if (typeof raw.title !== 'string' || !raw.title.trim() || raw.title.length > 300) return null
      if (typeof raw.content !== 'string' || raw.content.length > 4000) return null
      if (raw.truncated !== undefined && typeof raw.truncated !== 'boolean') return null
      if (raw.publishedDate !== null && raw.publishedDate !== undefined && typeof raw.publishedDate !== 'string') return null
      if (raw.score !== null && raw.score !== undefined && (typeof raw.score !== 'number' || !Number.isFinite(raw.score))) return null
      results.push({
        title: raw.title.trim(),
        url,
        content: raw.content,
        truncated: raw.truncated === true,
        publishedDate: typeof raw.publishedDate === 'string' ? raw.publishedDate.slice(0, 40) : null,
        score: typeof raw.score === 'number' ? raw.score : null,
      })
    }
    return {
      type: 'web_sources',
      ...(title !== undefined ? { title } : {}),
      query: value.query.trim(),
      results,
      truncated: value.truncated === true,
      ...(typeof value.provider === 'string' ? { provider: value.provider } : {}),
      ...(typeof value.searchedAt === 'string' ? { searchedAt: value.searchedAt } : {}),
      ...(typeof value.fetchedAt === 'string' ? { fetchedAt: value.fetchedAt } : {}),
      ...(typeof value.requestId === 'string' && value.requestId !== '' ? { requestId: value.requestId } : {}),
    }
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

async function streamLiveChat({ messages, model, reasoningEnabled, reasoningEffort, useSearch, signal, onDelta, onArtifact }: CoachStreamOptions): Promise<void> {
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
        ...(useSearch !== undefined ? { useSearch } : {}),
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
    useSearch,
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
        ...(useSearch !== undefined ? { useSearch } : {}),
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
