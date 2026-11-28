import assert from 'node:assert/strict'
import test from 'node:test'
import { finalizeLogout, SessionLifecycle } from '../../src/stores/sessionLifecycle'
import type { SessionUser } from '../../src/types/admin'

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function session(id: number): SessionUser {
  return {
    id,
    username: `u${id}`,
    name: `U${id}`,
    role: 'student',
    groups: [],
  }
}

const tick = () => new Promise<void>((resolve) => setImmediate(resolve))

async function until(condition: () => boolean): Promise<void> {
  for (let i = 0; i < 20; i++) {
    if (condition()) return
    await tick()
  }
  throw new Error('condition not reached')
}

function harness() {
  const requests: Array<ReturnType<typeof deferred<SessionUser | null>>> = []
  const applied: Array<number | null> = []
  let current: SessionUser | null = null
  let loading = false
  let loaded = false
  const lifecycle = new SessionLifecycle({
    fetchSession: () => {
      const request = deferred<SessionUser | null>()
      requests.push(request)
      return request.promise
    },
    currentUser: () => current,
    setLoading: (value) => {
      loading = value
    },
    setLoaded: (value) => {
      loaded = value
    },
    applySession: (next) => {
      current = next
      applied.push(next?.id ?? null)
    },
  })
  return {
    lifecycle,
    requests,
    applied,
    get current() {
      return current
    },
    get loading() {
      return loading
    },
    get loaded() {
      return loaded
    },
  }
}

test('force 加载不被旧 pending 吞掉：旧请求结束后仍会再取一次', async () => {
  const h = harness()
  const first = h.lifecycle.load()
  await until(() => h.requests.length === 1)
  const forced = h.lifecycle.load(true)
  assert.equal(h.requests.length, 1)
  assert.notEqual(forced, first)

  h.requests[0].resolve(session(7))
  await first
  await until(() => h.requests.length === 2)

  h.requests[1].resolve(session(8))
  await forced
  assert.deepEqual(h.applied, [7, 8])
  assert.equal(h.current?.id, 8)
  assert.equal(h.loaded, true)
  assert.equal(h.loading, false)
})

test('A→B：invalidategeneration 后旧的会话响应不再写回', async () => {
  const h = harness()
  const first = h.lifecycle.load()
  await until(() => h.requests.length === 1)

  h.lifecycle.invalidate()
  const second = h.lifecycle.load()
  await until(() => h.requests.length === 2)

  h.requests[1].resolve(session(8))
  await second
  h.requests[0].resolve(session(7))
  await first

  assert.deepEqual(h.applied, [8])
  assert.equal(h.current?.id, 8)
  assert.equal(h.loaded, true)
})

test('旧 finally 不能清掉新的 pending：新旧代次交替后仍复用最新在途请求', async () => {
  const h = harness()
  const first = h.lifecycle.load()
  await until(() => h.requests.length === 1)

  h.lifecycle.invalidate()
  const second = h.lifecycle.load()
  await until(() => h.requests.length === 2)

  h.requests[0].resolve(session(7))
  await first
  const reused = h.lifecycle.load()
  assert.equal(h.requests.length, 2)

  h.requests[1].resolve(session(8))
  await second
  await reused
  assert.deepEqual(h.applied, [8])
})

test('invalidategeneration 前排队 force 的请求不会在登出后复活', async () => {
  const h = harness()
  const first = h.lifecycle.load()
  await until(() => h.requests.length === 1)
  const queuedForce = h.lifecycle.load(true)

  h.lifecycle.invalidate()
  h.requests[0].resolve(session(7))
  await first
  await queuedForce

  assert.equal(h.requests.length, 1)
  assert.deepEqual(h.applied, [])
  assert.equal(h.loaded, false)
})

test('logout 不被永不 resolve 的旧 session pending 阻塞', async () => {
  const events: string[] = []
  await finalizeLogout({
    logoutRemote: async () => {
      events.push('remote')
    },
    invalidate: () => {
      events.push('invalidate')
    },
    pending: () => new Promise<void>(() => {}),
    cleanup: async () => {
      events.push('cleanup')
    },
    navigate: () => {
      events.push('navigate')
    },
  })
  assert.deepEqual(events, ['invalidate', 'remote', 'cleanup', 'navigate'])
})

test('远端 logout 挂住时按窄超时继续本地收尾与跳转', async () => {
  const events: string[] = []
  const started = Date.now()
  await finalizeLogout({
    logoutRemote: () => new Promise<void>(() => {}),
    remoteTimeoutMs: 20,
    invalidate: () => {
      events.push('invalidate')
    },
    pending: () => null,
    cleanup: async () => {
      events.push('cleanup')
    },
    navigate: () => {
      events.push('navigate')
    },
  })
  assert.deepEqual(events, ['invalidate', 'cleanup', 'navigate'])
  assert.ok(Date.now() - started >= 15)
})

test('logout 服务端失败仍执行本地清理并跳转', async () => {
  const events: string[] = []
  await finalizeLogout({
    logoutRemote: async () => {
      events.push('remote')
      throw new Error('401 session expired')
    },
    invalidate: () => {
      events.push('invalidate')
    },
    pending: () => {
      events.push('pending')
      return Promise.reject(new Error('network'))
    },
    cleanup: async () => {
      events.push('cleanup')
    },
    navigate: () => {
      events.push('navigate')
    },
  })
  assert.deepEqual(events, ['pending', 'invalidate', 'remote', 'cleanup', 'navigate'])
})

test('logout 的本地清理异常不会吞掉跳转', async () => {
  const events: string[] = []
  await assert.rejects(
    finalizeLogout({
      logoutRemote: async () => {
        events.push('remote')
      },
      invalidate: () => {
        events.push('invalidate')
      },
      pending: () => null,
      cleanup: async () => {
        events.push('cleanup')
        throw new Error('idb unavailable')
      },
      navigate: () => {
        events.push('navigate')
      },
    }),
    /idb unavailable/,
  )
  assert.deepEqual(events, ['invalidate', 'remote', 'cleanup', 'navigate'])
})
