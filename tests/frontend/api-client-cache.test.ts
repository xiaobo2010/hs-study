import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiError, isAbortError, requestJsonCached } from '../../src/api/client'
import {
  CACHE_SCHEMA_VERSION,
  clearLocalCache,
  localCacheKeyFor,
  readLocalCacheAt,
  setCacheScope,
  writeLocalCacheAt,
} from '../../src/lib/local-cache'
import { idbGet, idbSet } from '../../src/lib/idb'

const PATH = '/api/v1/today/tasks'
const originalFetch = globalThis.fetch

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  })
}

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (error: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>): void {
  globalThis.fetch = handler as typeof fetch
}

function flush(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, 0))
}

function setOnline(value: boolean): void {
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: value } })
}

test.beforeEach(async () => {
  await clearLocalCache()
  setCacheScope('anonymous')
})

test.afterEach(() => {
  globalThis.fetch = originalFetch
  Reflect.deleteProperty(globalThis, 'navigator')
})

test('换账号后旧账号在途响应既不返回调用方也不写入新账号', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)

  const pending = requestJsonCached<{ secret: string }>(PATH, { ttlMs: 60_000 })
  await flush()
  setCacheScope('user:B')
  gate.resolve(jsonResponse({ secret: 'A' }))

  await assert.rejects(pending, (error: unknown) => isAbortError(error))
  assert.equal(await readLocalCacheAt(localCacheKeyFor('user:B', PATH)), undefined)
  assert.equal(await readLocalCacheAt(localCacheKeyFor('user:A', PATH)), undefined)
})

test('A → 匿名 → A 重新登录后，旧 A 响应不会回填', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)

  const pending = requestJsonCached<{ secret: string }>(PATH, { ttlMs: 60_000 })
  await flush()
  setCacheScope('anonymous')
  setCacheScope('user:A')
  gate.resolve(jsonResponse({ secret: 'A' }))

  await assert.rejects(pending, (error: unknown) => isAbortError(error))
  assert.equal(await readLocalCacheAt(localCacheKeyFor('user:A', PATH)), undefined)
})

test('匿名→登录提升丢弃旧匿名响应并在新身份下重发', async () => {
  setCacheScope('anonymous')
  let calls = 0
  const gate = deferred<Response>()
  stubFetch(() => {
    calls += 1
    return calls === 1 ? gate.promise : Promise.resolve(jsonResponse({ secret: 'B safe' }))
  })
  const pending = requestJsonCached<{ secret: string }>(PATH, { ttlMs: 60_000 })
  await flush()
  setCacheScope('user:B')
  gate.resolve(jsonResponse({ secret: 'A secret' }))

  assert.deepEqual(await pending, { secret: 'B safe' })
  assert.equal(calls, 2)
  assert.deepEqual((await readLocalCacheAt(localCacheKeyFor('user:B', PATH)))?.value, { secret: 'B safe' })
  assert.equal(await readLocalCacheAt(localCacheKeyFor('anonymous', PATH)), undefined)
})

test('提升后的重发保留原 init（headers 与 signal）', async () => {
  setCacheScope('anonymous')
  const headers: Array<string | null> = []
  const signals: Array<AbortSignal | null> = []
  const gates: Deferred<Response>[] = []
  stubFetch((_input, init) => {
    headers.push(new Headers(init?.headers).get('X-Test'))
    signals.push(init?.signal ?? null)
    const gate = deferred<Response>()
    gates.push(gate)
    return gate.promise
  })
  const controller = new AbortController()
  const pending = requestJsonCached<{ secret: string }>(
    PATH,
    { ttlMs: 60_000 },
    { headers: { 'X-Test': 'keep' }, signal: controller.signal },
  )
  await flush()
  setCacheScope('user:B')
  gates[0].resolve(jsonResponse({ secret: 'A secret' }))
  await flush()

  assert.equal(gates.length, 2)
  assert.equal(headers[1], 'keep')
  assert.equal(signals[1], controller.signal)
  gates[1].resolve(jsonResponse({ secret: 'B safe' }))
  assert.deepEqual(await pending, { secret: 'B safe' })
})

test('提升重发失败时不会回退到旧匿名缓存', async () => {
  setOnline(false)
  setCacheScope('anonymous')
  await idbSet(localCacheKeyFor('anonymous', PATH), {
    value: { secret: 'anon' },
    storedAt: Date.now() - 2_000,
    version: CACHE_SCHEMA_VERSION,
  })
  let calls = 0
  const gate = deferred<Response>()
  stubFetch(() => {
    calls += 1
    return calls === 1 ? gate.promise : Promise.reject(new TypeError('Failed to fetch'))
  })
  const pending = requestJsonCached(PATH, { ttlMs: 1, fallbackToCache: true })
  await flush()
  setCacheScope('user:B')
  gate.reject(new TypeError('Failed to fetch'))

  await assert.rejects(pending, (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'network_error')
    return true
  })
  assert.equal(calls, 2)
})

test('缓存命中不会跨 scope 复用其他账号数据', async () => {
  await writeLocalCacheAt(localCacheKeyFor('user:A', PATH), { owner: 'A' })
  setCacheScope('user:B')
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse({ owner: 'B' })
  })

  assert.deepEqual(await requestJsonCached(PATH, { ttlMs: 60_000 }), { owner: 'B' })
  assert.equal(calls, 1)
})

test('离线回退前换账号时丢弃旧账号缓存', async () => {
  setOnline(false)
  await idbSet(localCacheKeyFor('user:A', PATH), {
    value: { secret: 'A' },
    storedAt: Date.now() - 2_000,
    version: CACHE_SCHEMA_VERSION,
  })
  setCacheScope('user:A')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)
  let fallbackCalled = false

  const pending = requestJsonCached(PATH, {
    ttlMs: 1,
    fallbackToCache: true,
    onCacheFallback: () => {
      fallbackCalled = true
    },
  })
  await flush()
  setCacheScope('user:B')
  gate.reject(new TypeError('Failed to fetch'))

  await assert.rejects(pending, (error: unknown) => isAbortError(error))
  assert.equal(fallbackCalled, false)
  assert.equal(await readLocalCacheAt(localCacheKeyFor('user:B', PATH)), undefined)
})

test('同一 scope 内离线仍可回退到本账号旧缓存', async () => {
  setOnline(false)
  const key = localCacheKeyFor('user:A', PATH)
  await idbSet(key, {
    value: { secret: 'A' },
    storedAt: Date.now() - 2_000,
    version: CACHE_SCHEMA_VERSION,
  })
  setCacheScope('user:A')
  stubFetch(async () => {
    throw new TypeError('Failed to fetch')
  })
  let reason = ''

  const value = await requestJsonCached<{ secret: string }>(PATH, {
    ttlMs: 1,
    fallbackToCache: true,
    onCacheFallback: (info) => {
      reason = info.reason
    },
  })
  assert.deepEqual(value, { secret: 'A' })
  assert.equal(reason, 'offline')
})

test('旧 schema 缓存视为未命中并刷新为新 schema', async () => {
  setCacheScope('user:A')
  const key = localCacheKeyFor('user:A', PATH)
  await idbSet(key, { value: { legacy: true }, storedAt: Date.now() })
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse({ fresh: true })
  })

  assert.deepEqual(await requestJsonCached(PATH, { ttlMs: 60_000 }), { fresh: true })
  assert.equal(calls, 1)
  const raw = await idbGet<{ version: number }>(key)
  assert.equal(raw?.version, CACHE_SCHEMA_VERSION)
})

test('异常时钟（未来时间戳）缓存视为未命中', async () => {
  setCacheScope('user:A')
  await idbSet(localCacheKeyFor('user:A', PATH), {
    value: { from: 'future' },
    storedAt: Date.now() + 60 * 60 * 1000,
    version: CACHE_SCHEMA_VERSION,
  })
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse({ from: 'server' })
  })

  assert.deepEqual(await requestJsonCached(PATH, { ttlMs: 60_000 }), { from: 'server' })
  assert.equal(calls, 1)
})

test('并发的相同安全 GET 只发一次请求', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  let calls = 0
  stubFetch(() => {
    calls += 1
    return gate.promise
  })

  const first = requestJsonCached<{ value: number }>(PATH, { ttlMs: 60_000 })
  const second = requestJsonCached<{ value: number }>(PATH, { ttlMs: 60_000 })
  await flush()
  assert.equal(calls, 1)

  gate.resolve(jsonResponse({ value: 1 }))
  const [a, b] = await Promise.all([first, second])
  assert.deepEqual(a, { value: 1 })
  assert.deepEqual(b, { value: 1 })
})

test('自定义 headers 的 GET 不合并，避免响应错配', async () => {
  setCacheScope('user:A')
  const gates: Deferred<Response>[] = []
  stubFetch(() => {
    const gate = deferred<Response>()
    gates.push(gate)
    return gate.promise
  })

  const first = requestJsonCached<{ from: number }>(PATH, { ttlMs: 60_000 }, { headers: { 'X-Test': '1' } })
  const second = requestJsonCached<{ from: number }>(PATH, { ttlMs: 60_000 }, { headers: { 'X-Test': '2' } })
  await flush()
  assert.equal(gates.length, 2)

  gates[0].resolve(jsonResponse({ from: 1 }))
  gates[1].resolve(jsonResponse({ from: 2 }))
  assert.deepEqual(await first, { from: 1 })
  assert.deepEqual(await second, { from: 2 })
})

test('自定义 init（cache/credentials）的 GET 不合并', async () => {
  setCacheScope('user:A')
  const gates: Deferred<Response>[] = []
  stubFetch(() => {
    const gate = deferred<Response>()
    gates.push(gate)
    return gate.promise
  })

  const first = requestJsonCached<{ from: string }>(PATH, { ttlMs: 60_000 }, { cache: 'no-store' })
  const second = requestJsonCached<{ from: string }>(PATH, { ttlMs: 60_000 }, { credentials: 'omit' })
  await flush()
  assert.equal(gates.length, 2)

  gates[0].resolve(jsonResponse({ from: 'first' }))
  gates[1].resolve(jsonResponse({ from: 'second' }))
  assert.deepEqual(await first, { from: 'first' })
  assert.deepEqual(await second, { from: 'second' })
})

test('带 signal 的请求不与他人共享，取消一个不影响另一个', async () => {  setCacheScope('user:A')
  const controller = new AbortController()
  const gates: Deferred<Response>[] = []
  stubFetch((_input, init) => {
    const gate = deferred<Response>()
    gates.push(gate)
    const signal = init?.signal
    if (signal) {
      signal.addEventListener('abort', () => gate.reject(new DOMException('aborted', 'AbortError')), {
        once: true,
      })
    }
    return gate.promise
  })

  const cancellable = requestJsonCached<{ value: number }>(PATH, { ttlMs: 60_000 }, { signal: controller.signal })
  const subscriber = requestJsonCached<{ value: number }>(PATH, { ttlMs: 60_000 })
  await flush()
  assert.equal(gates.length, 2)

  controller.abort()
  await assert.rejects(cancellable, (error: unknown) => isAbortError(error))
  gates[1].resolve(jsonResponse({ value: 2 }))
  assert.deepEqual(await subscriber, { value: 2 })
})
