/// <reference types="vite/client" />
import { ApiError, parseApiError, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { createAbortError, readSseStream, SseIdleTimeoutError, SseMissingTerminalError } from '../lib/sse'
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
  CoachToolEvent,
  CoachWebSource,
  ModelRatingResult,
  ModelRatingValue,
} from '../types/coach'

const CHAT_COMPLETIONS_PATH = '/api/v1/ai/chat/completions'
const MODELS_PATH = '/api/v1/ai/models'
const COACH_PATH = '/api/v1/coach'

const COACH_HEADERS_TIMEOUT_MS = 900_000
const COACH_STREAM_IDLE_MS = 180_000
const DONE_DATA = '[DONE]'
const HEADERS_TIMEOUT_MESSAGE = '等待 AI 服务响应超时，请稍后重试'
const IDLE_TIMEOUT_MESSAGE = 'AI 长时间没有返回内容，已停止等待，请重试'
const TRUNCATED_MESSAGE = '连接提前断开，回复不完整，请重试'

export interface CoachStreamTuning {
  headersTimeoutMs?: number
  idleMs?: number
}

interface SsePost {
  response: Response
  cleanup: () => void
}

async function postSse(
  url: string,
  init: RequestInit,
  signal: AbortSignal | undefined,
  tuning: CoachStreamTuning | undefined,
): Promise<SsePost> {
  if (signal?.aborted) throw createAbortError()
  const controller = new AbortController()
  let headersTimedOut = false
  const timer = setTimeout(() => {
    headersTimedOut = true
    controller.abort()
  }, tuning?.headersTimeoutMs ?? COACH_HEADERS_TIMEOUT_MS)
  const onUserAbort = (): void => controller.abort()
  signal?.addEventListener('abort', onUserAbort)
  let rejectGuard: ((error: unknown) => void) | null = null
  const guard = new Promise<Response>((_resolve, reject) => {
    rejectGuard = reject
  })
  const onGuardAbort = (): void => {
    const reject = rejectGuard
    rejectGuard = null
    if (reject === null) return
    if (signal?.aborted) reject(createAbortError())
    else if (headersTimedOut) reject(new ApiError('stream_headers_timeout', HEADERS_TIMEOUT_MESSAGE, 0))
    else reject(createAbortError())
  }
  controller.signal.addEventListener('abort', onGuardAbort)
  const cleanup = (): void => {
    clearTimeout(timer)
    signal?.removeEventListener('abort', onUserAbort)
    controller.signal.removeEventListener('abort', onGuardAbort)
  }
  let response: Response
  try {
    const request = fetch(url, { ...init, signal: controller.signal })
    response = await Promise.race([request, guard])
    clearTimeout(timer)
  } catch (err) {
    cleanup()
    if (err instanceof ApiError) throw err
    if (signal?.aborted) throw createAbortError()
    if (headersTimedOut) throw new ApiError('stream_headers_timeout', HEADERS_TIMEOUT_MESSAGE, 0)
    if (err instanceof TypeError) {
      throw new ApiError('network_error', '网络异常，请检查连接后重试', 0)
    }
    throw err
  }
  return { response, cleanup }
}

function readCoachEvents(
  body: ReadableStream<Uint8Array>,
  onEvent: (data: string) => void,
  signal: AbortSignal | undefined,
  tuning: CoachStreamTuning | undefined,
): Promise<void> {
  return readSseStream(body, onEvent, signal, {
    idleMs: tuning?.idleMs ?? COACH_STREAM_IDLE_MS,
    isTerminal: (data) => data === DONE_DATA,
    requireTerminal: true,
  }).catch((err: unknown) => {
    if (err instanceof SseIdleTimeoutError) throw new ApiError('stream_idle_timeout', IDLE_TIMEOUT_MESSAGE, 0)
    if (err instanceof SseMissingTerminalError) throw new ApiError('stream_truncated', TRUNCATED_MESSAGE, 0)
    throw err
  })
}

export function fetchCoachModels(): Promise<CoachModelsResponse> {
  return requestJson<CoachModelsResponse>(MODELS_PATH)
}

function ratingPath(targetId: number): string {
  if (!Number.isSafeInteger(targetId) || targetId <= 0) throw new RangeError('invalid rating target')
  return `/api/v1/ai/rating-targets/${targetId}/rating`
}

export function rateCoachModel(targetId: number, value: ModelRatingValue): Promise<ModelRatingResult> {
  return requestJson<ModelRatingResult>(ratingPath(targetId), {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ value }),
  })
}

export function withdrawCoachModelRating(targetId: number): Promise<void> {
  return requestJson<void>(ratingPath(targetId), { method: 'DELETE' })
}

export async function streamCoachChat(options: CoachStreamOptions, tuning?: CoachStreamTuning): Promise<void> {
  if (useMock) {
    const { streamMockCoachChat } = await import('../mock/coach')
    return streamMockCoachChat(options)
  }
  return streamLiveChat(options, tuning)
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
  phase?: unknown
  event?: unknown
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

function parseToolEvent(value: unknown): CoachToolEvent | null {
  if (value === null || typeof value !== 'object') return null
  const raw = value as Record<string, unknown>
  if (typeof raw.id !== 'string' || typeof raw.name !== 'string'
    || typeof raw.description !== 'string' || typeof raw.summary !== 'string'
    || (raw.status !== 'running' && raw.status !== 'success' && raw.status !== 'error')
    || typeof raw.round !== 'number' || !Number.isSafeInteger(raw.round) || raw.round < 1) return null
  return {
    id: raw.id.slice(0, 80),
    round: raw.round,
    name: raw.name.slice(0, 80),
    description: raw.description.slice(0, 300),
    summary: raw.summary.slice(0, 500),
    status: raw.status,
    ...(typeof raw.code === 'string' ? { code: raw.code.slice(0, 120) } : {}),
    ...(typeof raw.durationMs === 'number' && Number.isFinite(raw.durationMs)
      ? { durationMs: Math.max(0, Math.round(raw.durationMs)) } : {}),
  }
}

async function streamLiveChat(
  { messages, model, reasoningEnabled, reasoningEffort, useSearch, signal, onDelta, onArtifact }: CoachStreamOptions,
  tuning?: CoachStreamTuning,
): Promise<void> {
  const { response, cleanup } = await postSse(
    CHAT_COMPLETIONS_PATH,
    {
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
    },
    signal,
    tuning,
  )
  try {
    if (!response.ok) throw await parseApiError(response)
    if (!response.body) throw new ApiError('stream_unavailable', '响应不包含可读流', response.status)
    const headerRequestId = response.headers.get('X-AI-Request-Id') ?? undefined
    const seenArtifacts = new Set<string>()
    await readCoachEvents(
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
      tuning,
    )
  } finally {
    cleanup()
  }
}

export async function streamCoachSessionChat(
  options: CoachSessionStreamOptions,
  tuning?: CoachStreamTuning,
): Promise<void> {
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
    idempotencyKey,
    signal,
    onDelta,
    onMeta,
    onArtifact,
    onToolEvent,
    onPhase,
  } = options
  const { response, cleanup } = await postSse(
    `${COACH_PATH}/sessions/${sessionId}/chat`,
    {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
      },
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
    },
    signal,
    tuning,
  )
  try {
    if (!response.ok) throw await parseApiError(response)
    if (!response.body) throw new ApiError('stream_unavailable', '响应不包含可读流', response.status)
    const headerRequestId = response.headers.get('X-AI-Request-Id') ?? undefined
    const seenArtifacts = new Set<string>()
    await readCoachEvents(
      response.body,
      (raw) => {
        const frame = parseFrame(raw)
        if (frame === null) return
        if (frame.type === 'coach_phase') {
          if (frame.phase === 'analysis') onPhase?.('analysis')
          return
        }
        if (frame.type === 'coach_tool') {
          const event = parseToolEvent(frame.event)
          if (event) onToolEvent?.(event)
          return
        }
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
      tuning,
    )
  } finally {
    cleanup()
  }
}
