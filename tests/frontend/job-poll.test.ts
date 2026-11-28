import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiError } from '../../src/api/client.js'
import { pollJob, type JobWire } from '../../src/lib/job.js'

const originalFetch = globalThis.fetch

test.afterEach(() => {
  globalThis.fetch = originalFetch
})

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>): void {
  globalThis.fetch = handler as typeof fetch
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  })
}

function jobWire(status: JobWire['status'], result: Record<string, unknown> | null = null): JobWire {
  return { id: 7, kind: 'math.grade', status, result }
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function countingSignal(): {
  signal: AbortSignal
  abort: () => void
  counts: () => { added: number; removed: number }
} {
  const controller = new AbortController()
  const signal = controller.signal
  let added = 0
  let removed = 0
  const originalAdd = signal.addEventListener.bind(signal)
  const originalRemove = signal.removeEventListener.bind(signal)
  signal.addEventListener = ((type: string, listener: EventListenerOrEventListenerObject, options?: boolean | AddEventListenerOptions) => {
    if (type === 'abort') added += 1
    return originalAdd(type, listener, options)
  }) as typeof signal.addEventListener
  signal.removeEventListener = ((type: string, listener: EventListenerOrEventListenerObject, options?: boolean | EventListenerOptions) => {
    if (type === 'abort') removed += 1
    return originalRemove(type, listener, options)
  }) as typeof signal.removeEventListener
  return { signal, abort: () => controller.abort(), counts: () => ({ added, removed }) }
}

test('pollJob returns the job wire on done', async () => {
  stubFetch(async () => jsonResponse(jobWire('done', { rows: 2 })))
  const job = await pollJob(7, { timeoutMs: 500 })
  assert.equal(job.status, 'done')
  assert.deepEqual(job.result, { rows: 2 })
})

test('pollJob keeps polling pending jobs and cleans up signal listeners', async () => {
  const tracked = countingSignal()
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse(jobWire(calls < 3 ? 'pending' : 'done'))
  })
  const job = await pollJob(7, { intervalMs: 1, timeoutMs: 2000, signal: tracked.signal })
  assert.equal(job.status, 'done')
  assert.equal(calls, 3)
  const { added, removed } = tracked.counts()
  assert.equal(added, removed, `abort listeners must be removed (added ${added}, removed ${removed})`)
  assert.ok(added > 0)
})

test('pollJob surfaces failed jobs with the wire error code and message', async () => {
  stubFetch(async () => jsonResponse(jobWire('failed', { error: { code: 'AI_UPSTREAM_ERROR', message: 'upstream boom' } })))
  await assert.rejects(pollJob(7, { timeoutMs: 500 }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'AI_UPSTREAM_ERROR')
    assert.equal(error.message, 'upstream boom')
    return true
  })
})

test('a fetch that never settles hard-stops at the deadline with job_timeout', async () => {
  stubFetch(() => new Promise<Response>(() => undefined))
  const started = Date.now()
  await assert.rejects(pollJob(7, { timeoutMs: 40 }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'job_timeout')
    assert.match(error.message, /请勿重复提交/)
    return true
  })
  assert.ok(Date.now() - started < 2000, 'a wedged fetch must not outlive the deadline')
})

test('a response body that never settles hard-stops at the deadline with job_timeout', async () => {
  const hanging = new ReadableStream<Uint8Array>({ start() {} })
  stubFetch(async () => new Response(hanging, { status: 200, headers: { 'content-type': 'application/json' } }))
  await assert.rejects(pollJob(7, { timeoutMs: 40 }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'job_timeout')
    return true
  })
})

test('external abort is distinguishable from the deadline', async () => {
  stubFetch(() => new Promise<Response>(() => undefined))
  const controller = new AbortController()
  void delay(15).then(() => controller.abort())
  await assert.rejects(pollJob(7, { timeoutMs: 5000, signal: controller.signal }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'aborted')
    assert.ok(!/请勿重复提交/.test(error.message))
    return true
  })
})

test('pre-aborted signal rejects up front and never sends a request', async () => {
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse(jobWire('done'))
  })
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(pollJob(7, { timeoutMs: 500, signal: controller.signal }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'aborted')
    return true
  })
  assert.equal(calls, 0, 'a pre-aborted signal must not reach fetch')
})

test('jobs stuck in pending until the deadline raise job_timeout', async () => {
  stubFetch(async () => jsonResponse(jobWire('pending')))
  await assert.rejects(pollJob(7, { intervalMs: 5, timeoutMs: 60 }), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'job_timeout')
    return true
  })
})
