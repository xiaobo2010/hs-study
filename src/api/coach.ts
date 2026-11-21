/// <reference types="vite/client" />
import { ApiError, parseApiError, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { createAbortError, readSseStream } from '../lib/sse'
import type {
  CoachRole,
  CoachSessionDetail,
  CoachSessionStreamOptions,
  CoachSessionSummary,
  CoachStreamMeta,
  CoachStreamOptions,
} from '../types/coach'

const CHAT_COMPLETIONS_PATH = '/api/v1/ai/chat/completions'
const COACH_PATH = '/api/v1/coach'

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

async function streamLiveChat({ messages, signal, onDelta }: CoachStreamOptions): Promise<void> {
  let response: Response
  try {
    response = await fetch(CHAT_COMPLETIONS_PATH, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages, stream: true }),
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
  await readSseStream(
    response.body,
    (raw) => {
      const frame = parseFrame(raw)
      if (frame === null) return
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
  const { sessionId, content, contextRef, pageContext, useMemory, signal, onDelta, onMeta } = options
  let response: Response
  try {
    response = await fetch(`${COACH_PATH}/sessions/${sessionId}/chat`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, contextRef, pageContext, useMemory }),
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
  await readSseStream(
    response.body,
    (raw) => {
      const frame = parseFrame(raw)
      if (frame === null) return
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
