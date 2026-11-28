import assert from 'node:assert/strict'
import test from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { isAbortError } from '../../src/api/client'
import type { ProfilePayload } from '../../src/api/profile'
import { clearLocalCache, getCacheGeneration, setCacheScope } from '../../src/lib/local-cache'
import { ProfileNotLoadedError, useUserStore } from '../../src/stores/user'

const originalFetch = globalThis.fetch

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

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  })
}

function profile(overrides: Partial<ProfilePayload> = {}): ProfilePayload {
  return {
    nickname: '小明',
    avatarUrl: '',
    grade: '高二',
    province: '江苏',
    textbook: '人教版',
    dailyMinutes: 45,
    examDate: null,
    subjectScopes: null,
    ...overrides,
  }
}

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>): void {
  globalThis.fetch = handler as typeof fetch
}

function flush(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, 0))
}

test.beforeEach(async () => {
  setActivePinia(createPinia())
  await clearLocalCache()
  setCacheScope('anonymous')
})

test.afterEach(() => {
  globalThis.fetch = originalFetch
})

test('加载成功后记录已加载与身份令牌', async () => {
  setCacheScope('user:1')
  stubFetch(async () => jsonResponse(profile()))
  const store = useUserStore()

  await store.loadProfile()

  assert.equal(store.profileLoaded, true)
  assert.equal(store.loadingProfile, false)
  assert.equal(store.profile.nickname, '小明')
  assert.equal(store.profileComplete, true)
  assert.deepEqual(store.profileIdentity, { scope: 'user:1', generation: getCacheGeneration() })
})

test('未加载时保存被拒绝且不发请求', async () => {
  setCacheScope('user:1')
  let calls = 0
  stubFetch(async () => {
    calls += 1
    return jsonResponse(profile())
  })
  const store = useUserStore()

  await assert.rejects(store.saveProfile(), (error: unknown) => {
    assert.ok(error instanceof ProfileNotLoadedError)
    assert.equal(error.code, 'profile_not_loaded')
    return true
  })
  assert.equal(calls, 0)
})

test('保存只提交相对服务端的差异字段', async () => {
  setCacheScope('user:1')
  let putBody: unknown = null
  let putCalls = 0
  stubFetch(async (_input, init) => {
    if ((init?.method ?? 'GET').toUpperCase() === 'PUT') {
      putCalls += 1
      putBody = JSON.parse(String(init?.body))
      return jsonResponse(profile({ grade: '高三' }))
    }
    return jsonResponse(profile())
  })
  const store = useUserStore()
  await store.loadProfile()

  store.profile.grade = '高三'
  await store.saveProfile()

  assert.equal(putCalls, 1)
  assert.deepEqual(putBody, { grade: '高三' })
  assert.equal(store.profile.grade, '高三')
  assert.equal(store.serverProfile?.grade, '高三')
})

test('没有真实变更时不发 PUT', async () => {
  setCacheScope('user:1')
  let putCalls = 0
  stubFetch(async (_input, init) => {
    if ((init?.method ?? 'GET').toUpperCase() === 'PUT') {
      putCalls += 1
      return jsonResponse(profile())
    }
    return jsonResponse(profile())
  })
  const store = useUserStore()
  await store.loadProfile()

  await store.saveProfile()
  assert.equal(putCalls, 0)
})

test('加载失败不标记为已加载', async () => {
  setCacheScope('user:1')
  stubFetch(async () => jsonResponse({ error: { code: 'gateway_unavailable' } }, 502))
  const store = useUserStore()

  await assert.rejects(store.loadProfile())
  assert.equal(store.profileLoaded, false)
  assert.equal(store.loadingProfile, false)
  assert.equal(store.serverProfile, null)
  await assert.rejects(store.saveProfile(), (error: unknown) => error instanceof ProfileNotLoadedError)
})

test('加载途中换账号，旧响应不回写', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)
  const store = useUserStore()

  const loading = store.loadProfile()
  await flush()
  setCacheScope('user:B')
  gate.resolve(jsonResponse(profile({ nickname: 'A' })))
  await loading

  assert.equal(store.profileLoaded, false)
  assert.equal(store.serverProfile, null)
  assert.equal(store.profile.nickname, '')
  assert.equal(store.loadingProfile, false)

  stubFetch(async () => jsonResponse(profile({ nickname: 'B', grade: '高一' })))
  await store.loadProfile()
  assert.equal(store.profile.nickname, 'B')
  assert.equal(store.profileLoaded, true)
})

test('A → 匿名 → A 重新登录，旧 A 加载结果不回写', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)
  const store = useUserStore()

  const loading = store.loadProfile()
  await flush()
  setCacheScope('anonymous')
  setCacheScope('user:A')
  gate.resolve(jsonResponse(profile({ nickname: 'A' })))
  await loading

  assert.equal(store.profileLoaded, false)
  assert.equal(store.profile.nickname, '')
  assert.equal(store.serverProfile, null)
})

test('保存途中换账号：旧响应不落地，且新身份保存被 store 拒绝', async () => {
  setCacheScope('user:A')
  stubFetch(async () => jsonResponse(profile({ nickname: 'A' })))
  const store = useUserStore()
  await store.loadProfile()

  const gate = deferred<Response>()
  stubFetch(() => gate.promise)
  store.profile.grade = '高三'
  const saving = store.saveProfile()
  await flush()
  setCacheScope('user:B')
  gate.resolve(jsonResponse(profile({ nickname: 'A', grade: '高三' })))

  await assert.rejects(saving, (error: unknown) => isAbortError(error))
  assert.equal(store.serverProfile?.grade, '高二')
  await assert.rejects(store.saveProfile(), (error: unknown) => error instanceof ProfileNotLoadedError)
})

test('$reset 后旧加载不能回写，新加载不会被旧请求去重', async () => {
  setCacheScope('user:A')
  const gate = deferred<Response>()
  let calls = 0
  stubFetch(() => {
    calls += 1
    return gate.promise
  })
  const store = useUserStore()

  const stale = store.loadProfile()
  await flush()
  store.$reset()
  assert.equal(store.profileLoaded, false)

  stubFetch(async () => {
    calls += 1
    return jsonResponse(profile({ nickname: 'fresh', grade: '高三' }))
  })
  await store.loadProfile()
  gate.resolve(jsonResponse(profile({ nickname: 'stale' })))
  await stale

  assert.equal(calls, 2)
  assert.equal(store.profile.nickname, 'fresh')
  assert.equal(store.profileLoaded, true)
})

test('resetProfile 清空档案并重新要求加载', async () => {
  setCacheScope('user:1')
  stubFetch(async () => jsonResponse(profile()))
  const store = useUserStore()
  await store.loadProfile()

  store.resetProfile()
  assert.equal(store.profileLoaded, false)
  assert.equal(store.serverProfile, null)
  assert.equal(store.profileIdentity, null)
  assert.equal(store.profile.nickname, '')
  await assert.rejects(store.saveProfile(), (error: unknown) => error instanceof ProfileNotLoadedError)
})

test('加载期间的用户编辑在合并时保留 province/textbook', async () => {
  setCacheScope('user:1')
  const gate = deferred<Response>()
  stubFetch(() => gate.promise)
  const store = useUserStore()

  const loading = store.loadProfile()
  await flush()
  store.profile.province = '浙江'
  store.profile.textbook = '苏教版'
  gate.resolve(jsonResponse(profile({ province: '江苏', textbook: '人教版' })))
  await loading

  assert.equal(store.profile.province, '浙江')
  assert.equal(store.profile.textbook, '苏教版')
  assert.equal(store.profile.nickname, '小明')
})

test('首次匿名加载遇到登录提升会丢弃旧结果并按新身份重新加载', async () => {
  setCacheScope('anonymous')
  let calls = 0
  const gate = deferred<Response>()
  stubFetch(() => {
    calls += 1
    return calls === 1
      ? gate.promise
      : Promise.resolve(jsonResponse(profile({ nickname: 'fresh user', grade: '高三' })))
  })
  const store = useUserStore()

  const loading = store.loadProfile()
  await flush()
  setCacheScope('user:A')
  gate.resolve(jsonResponse(profile({ nickname: 'stale anonymous' })))
  await loading

  assert.equal(calls, 2)
  assert.equal(store.profileLoaded, true)
  assert.equal(store.profile.nickname, 'fresh user')
  assert.equal(store.profileIdentity?.scope, 'user:A')
})

test('此前已加载但重试加载进行中仍拒绝保存且不发 PUT', async () => {
  setCacheScope('user:1')
  stubFetch(async () => jsonResponse(profile()))
  const store = useUserStore()
  await store.loadProfile()

  const gate = deferred<Response>()
  let putCalls = 0
  stubFetch(async (_input, init) => {
    if ((init?.method ?? 'GET').toUpperCase() === 'PUT') {
      putCalls += 1
      return jsonResponse(profile())
    }
    return gate.promise
  })
  store.profile.grade = '高三'
  const reloading = store.loadProfile()
  await flush()
  assert.equal(store.loadingProfile, true)

  await assert.rejects(store.saveProfile(), (error: unknown) => error instanceof ProfileNotLoadedError)
  assert.equal(putCalls, 0)

  gate.resolve(jsonResponse(profile({ grade: '高二' })))
  await reloading
  assert.equal(store.loadingProfile, false)
  await store.saveProfile()
  assert.equal(putCalls, 1)
})

test('匿名期间加载的档案在登录后保存前自动按新身份刷新', async () => {
  setCacheScope('anonymous')
  let getCalls = 0
  let putBody: unknown = null
  stubFetch(async (_input, init) => {
    if ((init?.method ?? 'GET').toUpperCase() === 'PUT') {
      putBody = JSON.parse(String(init?.body))
      return jsonResponse(profile({ nickname: 'A', grade: '高三' }))
    }
    getCalls += 1
    return jsonResponse(profile({ nickname: 'A', grade: '高二' }))
  })
  const store = useUserStore()
  await store.loadProfile()
  assert.equal(store.profileIdentity?.scope, 'anonymous')
  assert.equal(store.profileLoaded, true)

  setCacheScope('user:A')
  store.profile.grade = '高三'
  await store.saveProfile()

  assert.equal(getCalls, 2)
  assert.deepEqual(putBody, { grade: '高三' })
  assert.equal(store.profileIdentity?.scope, 'user:A')
})

test('同一身份并发加载复用同一请求', async () => {
  setCacheScope('user:1')
  const gate = deferred<Response>()
  let calls = 0
  stubFetch(() => {
    calls += 1
    return gate.promise
  })
  const store = useUserStore()

  const first = store.loadProfile()
  const second = store.loadProfile()
  await flush()
  assert.equal(calls, 1)
  gate.resolve(jsonResponse(profile()))
  await Promise.all([first, second])
  assert.equal(store.profileLoaded, true)
})
