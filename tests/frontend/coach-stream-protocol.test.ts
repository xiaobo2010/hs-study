import assert from 'node:assert/strict'
import test from 'node:test'
import { streamCoachChat, streamCoachSessionChat } from '../../src/api/coach.js'
import { ApiError } from '../../src/api/client.js'
import { isAbortError } from '../../src/lib/sse.js'
import type { CoachSessionStreamOptions, CoachStreamOptions, CoachStreamMeta } from '../../src/types/coach.js'

const originalFetch = globalThis.fetch

test.afterEach(() => {
  globalThis.fetch = originalFetch
})

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>): void {
  globalThis.fetch = handler as typeof fetch
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function withTimeout<T>(promise: Promise<T>, ms: number, label: string): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const guard = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error(`${label} did not settle within ${ms}ms`)), ms)
  })
  try {
    return await Promise.race([promise, guard])
  } finally {
    if (timer !== undefined) clearTimeout(timer)
  }
}

function pushStream(): {
  stream: ReadableStream<Uint8Array>
  push: (text: string) => void
  close: () => void
} {
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
  })
  return {
    stream,
    push: (text: string) => controller.enqueue(new TextEncoder().encode(text)),
    close: () => controller.close(),
  }
}

function sseResponse(source: ReturnType<typeof pushStream>): Response {
  return new Response(source.stream, {
    status: 200,
    headers: { 'content-type': 'text/event-stream', 'X-AI-Request-Id': 'req-1' },
  })
}

function frame(payload: unknown): string {
  return `data: ${JSON.stringify(payload)}\n\n`
}

const DONE = 'data: [DONE]\n\n'
const META = {
  type: 'coach_meta',
  promptVersion: 'v1',
  requestId: 'req-1',
  sessionId: 1,
  userMessageId: 2,
  assistantMessageId: 3,
}

function deltaFrame(text: string): string {
  return frame({ choices: [{ delta: { content: text } }] })
}

function sessionOptions(overrides: Partial<CoachSessionStreamOptions> = {}): CoachSessionStreamOptions {
  return { sessionId: '1', content: '题目', onDelta: () => undefined, ...overrides }
}

function chatOptions(overrides: Partial<CoachStreamOptions> = {}): CoachStreamOptions {
  return { messages: [{ role: 'user', content: '题目' }], onDelta: () => undefined, ...overrides }
}

const SAFE_TUNING = { idleMs: 5000, headersTimeoutMs: 5000 }

test('session stream ends at [DONE] without waiting for EOF', async () => {
  const source = pushStream()
  const deltas: string[] = []
  const metas: CoachStreamMeta[] = []
  stubFetch(async () => sseResponse(source))
  source.push(frame(META))
  source.push(deltaFrame('你好'))
  source.push(DONE)
  await withTimeout(
    streamCoachSessionChat(
      sessionOptions({ onDelta: (d) => deltas.push(d), onMeta: (m) => metas.push(m) }),
      SAFE_TUNING,
    ),
    1000,
    'session stream with [DONE]',
  )
  assert.deepEqual(deltas, ['你好'])
  assert.equal(metas.length, 1)
  assert.equal(metas[0]?.assistantMessageId, 3)
})

test('session stream delivers analysis phase and tool progress events', async () => {
  const source = pushStream()
  const phases: string[] = []
  const tools: unknown[] = []
  stubFetch(async () => sseResponse(source))
  source.push(frame(META))
  source.push(frame({ type: 'coach_phase', phase: 'analysis' }))
  source.push(frame({ type: 'coach_tool', event: {
    id: '1-1', round: 1, name: 'search_references', description: '检索资料',
    summary: '检索词：作文结构', status: 'running', code: 'running',
  } }))
  source.push(frame({ type: 'coach_tool', event: {
    id: '1-1', round: 1, name: 'search_references', description: '检索资料',
    summary: '检索词：作文结构', status: 'success', code: 'success', durationMs: 42,
  } }))
  source.push(DONE)
  await streamCoachSessionChat(sessionOptions({
    onPhase: (phase) => phases.push(phase),
    onToolEvent: (event) => tools.push(event),
  }), SAFE_TUNING)
  assert.deepEqual(phases, ['analysis'])
  assert.deepEqual(tools.map((event) => (event as { status: string }).status), ['running', 'success'])
  assert.equal((tools[1] as { durationMs: number }).durationMs, 42)
})

test('session stream EOF without [DONE] is stream_truncated', async () => {
  const source = pushStream()
  const deltas: string[] = []
  stubFetch(async () => sseResponse(source))
  source.push(frame(META))
  source.push(deltaFrame('半截'))
  source.close()
  await assert.rejects(
    streamCoachSessionChat(sessionOptions({ onDelta: (d) => deltas.push(d) }), SAFE_TUNING),
    (error: unknown) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.code, 'stream_truncated')
      assert.ok(!isAbortError(error))
      return true
    },
  )
  assert.deepEqual(deltas, ['半截'])
})

test('session stream silence maps to stream_idle_timeout', async () => {
  const source = pushStream()
  stubFetch(async () => sseResponse(source))
  source.push(frame(META))
  await assert.rejects(
    streamCoachSessionChat(sessionOptions(), { idleMs: 40, headersTimeoutMs: 5000 }),
    (error: unknown) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.code, 'stream_idle_timeout')
      assert.ok(!isAbortError(error))
      return true
    },
  )
})

test('live chat stream also requires the terminal frame', async () => {
  const source = pushStream()
  stubFetch(async () => sseResponse(source))
  source.push(deltaFrame('半截'))
  source.close()
  await assert.rejects(streamCoachChat(chatOptions(), SAFE_TUNING), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'stream_truncated')
    return true
  })
})

test('live chat stream ends at [DONE] without waiting for EOF', async () => {
  const source = pushStream()
  const deltas: string[] = []
  stubFetch(async () => sseResponse(source))
  source.push(deltaFrame('完成'))
  source.push(DONE)
  await withTimeout(streamCoachChat(chatOptions({ onDelta: (d) => deltas.push(d) }), SAFE_TUNING), 1000, 'live stream with [DONE]')
  assert.deepEqual(deltas, ['完成'])
})

test('hanging response headers map to stream_headers_timeout', async () => {
  stubFetch(() => new Promise<Response>(() => undefined))
  await assert.rejects(
    streamCoachSessionChat(sessionOptions(), { headersTimeoutMs: 30, idleMs: 5000 }),
    (error: unknown) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.code, 'stream_headers_timeout')
      assert.ok(!isAbortError(error))
      return true
    },
  )
})

test('pre-aborted signal rejects up front and never sends a request', async () => {
  let calls = 0
  stubFetch(() => {
    calls += 1
    return new Promise<Response>(() => undefined)
  })
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(
    streamCoachSessionChat(sessionOptions({ signal: controller.signal }), SAFE_TUNING),
    (error: unknown) => {
      assert.ok(isAbortError(error))
      assert.ok(!(error instanceof ApiError))
      return true
    },
  )
  assert.equal(calls, 0, 'a pre-aborted signal must not reach fetch')
})

test('external abort during hanging headers is an abort, not a timeout', async () => {
  stubFetch(() => new Promise<Response>(() => undefined))
  const controller = new AbortController()
  void delay(15).then(() => controller.abort())
  await assert.rejects(
    streamCoachSessionChat(sessionOptions({ signal: controller.signal }), { headersTimeoutMs: 5000, idleMs: 5000 }),
    (error: unknown) => {
      assert.ok(isAbortError(error))
      assert.ok(!(error instanceof ApiError))
      return true
    },
  )
})

test('external abort during a pending body read is an abort, not an idle timeout', async () => {
  const source = pushStream()
  stubFetch(async () => sseResponse(source))
  source.push(frame(META))
  const controller = new AbortController()
  void delay(20).then(() => controller.abort())
  await assert.rejects(
    streamCoachSessionChat(sessionOptions({ signal: controller.signal }), { idleMs: 5000, headersTimeoutMs: 5000 }),
    (error: unknown) => {
      assert.ok(isAbortError(error))
      assert.ok(!(error instanceof ApiError))
      return true
    },
  )
})

test('error frames keep the backend code and request id', async () => {
  const source = pushStream()
  stubFetch(async () => sseResponse(source))
  source.push(frame({ error: { code: 'rate_limited', message: 'slow down', request_id: 'r9' } }))
  source.close()
  await assert.rejects(streamCoachSessionChat(sessionOptions(), SAFE_TUNING), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'rate_limited')
    assert.equal(error.message, 'slow down')
    assert.equal(error.requestId, 'r9')
    return true
  })
})
