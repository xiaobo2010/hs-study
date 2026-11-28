import assert from 'node:assert/strict'
import test from 'node:test'
import {
  CACHE_SCHEMA_VERSION,
  bumpCacheGeneration,
  cacheScopeStatus,
  captureCacheScope,
  clearLocalCache,
  dropCacheScope,
  isCacheScopeCurrent,
  localCacheKey,
  localCacheKeyFor,
  pruneCacheScope,
  readLocalCacheAt,
  setCacheScope,
  writeLocalCacheAt,
} from '../../src/lib/local-cache'
import { idbGet, idbKeys, idbSet } from '../../src/lib/idb'

test.beforeEach(async () => {
  setCacheScope('anonymous')
  await clearLocalCache()
})

test('本地缓存按账号隔离键', () => {
  setCacheScope('user:7')
  assert.equal(localCacheKey('/api/v1/today/tasks'), 'user:7::/api/v1/today/tasks')
  setCacheScope('user:8')
  assert.notEqual(localCacheKey('/api/v1/today/tasks'), 'user:7::/api/v1/today/tasks')
})

test('未登录时使用匿名命名空间', () => {
  setCacheScope('')
  assert.equal(localCacheKey('/api/v1/today/tasks'), 'anonymous::/api/v1/today/tasks')
})

test('scope 令牌只在同一代内有效，同名账号重新登录也会换 epoch', () => {
  setCacheScope('user:g1')
  const token = captureCacheScope()
  assert.equal(isCacheScopeCurrent(token), true)
  assert.equal(cacheScopeStatus(token), 'current')

  setCacheScope('anonymous')
  assert.equal(isCacheScopeCurrent(token), false)

  setCacheScope('user:g1')
  assert.equal(isCacheScopeCurrent(token), false)
  assert.equal(cacheScopeStatus(token), 'stale')

  const fresh = captureCacheScope()
  setCacheScope('user:g1')
  assert.equal(isCacheScopeCurrent(fresh), true)
})

test('匿名升级为登录态标记为 promotion，后续变化与手动换 epoch 均为 stale', () => {
  setCacheScope('anonymous')
  const anonymous = captureCacheScope()
  setCacheScope('user:epoch')
  assert.equal(isCacheScopeCurrent(anonymous), false)
  assert.equal(cacheScopeStatus(anonymous), 'promoted')

  const user = captureCacheScope()
  setCacheScope('anonymous')
  const anonymous2 = captureCacheScope()
  assert.equal(cacheScopeStatus(anonymous), 'stale')
  assert.equal(cacheScopeStatus(user), 'stale')

  setCacheScope('user:epoch')
  assert.equal(cacheScopeStatus(anonymous2), 'promoted')
  assert.equal(cacheScopeStatus(user), 'stale')
  bumpCacheGeneration()
  assert.equal(cacheScopeStatus(anonymous2), 'stale')
})

test('bumpCacheGeneration 让同 scope 旧条目失效并按新 epoch 写入', async () => {
  setCacheScope('user:epoch')
  const key = localCacheKeyFor('user:epoch', '/api/v1/math/daily')
  await writeLocalCacheAt(key, 'old')
  assert.equal((await readLocalCacheAt(key))?.value, 'old')

  bumpCacheGeneration()
  assert.equal(await readLocalCacheAt(key), undefined)

  await writeLocalCacheAt(key, 'new')
  assert.equal((await readLocalCacheAt(key))?.value, 'new')
})

test('令牌失效后 IDB 层拒绝写入旧响应', async () => {
  setCacheScope('user:guard')
  const token = captureCacheScope()
  const key = localCacheKeyFor('user:guard', '/api/v1/today/tasks')
  setCacheScope('user:other')
  await writeLocalCacheAt(key, { secret: 'old' }, token)
  assert.equal(await idbGet(key), undefined)
})

test('清理会等待在途写入，避免清理后旧写复活', async () => {
  setCacheScope('user:clear')
  const key = localCacheKeyFor('user:clear', '/api/v1/today/tasks')
  const write = writeLocalCacheAt(key, { secret: 'old' })
  await clearLocalCache()
  await write
  assert.equal(await idbGet(key), undefined)
})

test('写入的条目带 schema 版本', async () => {
  const key = localCacheKeyFor('user:1', '/api/v1/math/daily')
  await writeLocalCacheAt(key, { ok: true })
  const raw = await idbGet<{ version: number; value: unknown }>(key)
  assert.equal(raw?.version, CACHE_SCHEMA_VERSION)
  assert.deepEqual(raw?.value, { ok: true })
})

test('旧 schema 条目视为未命中并删除', async () => {
  const key = localCacheKeyFor('user:1', '/api/v1/math/daily')
  await idbSet(key, { value: { legacy: true }, storedAt: Date.now() })
  assert.equal(await readLocalCacheAt(key), undefined)
  assert.equal(await idbGet(key), undefined)
})

test('拒绝非 finite 或来自未来的时间戳', async () => {
  const key = localCacheKeyFor('user:1', '/api/v1/math/daily')
  for (const storedAt of [Number.NaN, Number.POSITIVE_INFINITY, Date.now() + 10 * 60 * 1000]) {
    await idbSet(key, { value: 'bad', storedAt, version: CACHE_SCHEMA_VERSION })
    assert.equal(await readLocalCacheAt(key), undefined)
    assert.equal(await idbGet(key), undefined)
  }
})

test('读取时按 maxAge 清理过期条目，保留仍有效条目', async () => {
  const key = localCacheKeyFor('user:1', '/api/v1/math/daily')
  await idbSet(key, { value: 'fresh', storedAt: Date.now() - 1_000, version: CACHE_SCHEMA_VERSION })
  assert.equal((await readLocalCacheAt(key, { maxAgeMs: 5_000 }))?.value, 'fresh')

  await idbSet(key, { value: 'stale', storedAt: Date.now() - 10_000, version: CACHE_SCHEMA_VERSION })
  assert.equal(await readLocalCacheAt(key, { maxAgeMs: 5_000 }), undefined)
  assert.equal(await idbGet(key), undefined)
})

test('按 scope 前缀清理，不影响其他账号与匿名区', async () => {
  await writeLocalCacheAt(localCacheKeyFor('user:1', '/a'), 1)
  await writeLocalCacheAt(localCacheKeyFor('user:2', '/a'), 2)
  await writeLocalCacheAt(localCacheKeyFor('user:1', '/b'), 3)
  await dropCacheScope('user:1')
  assert.deepEqual(await idbKeys(), [localCacheKeyFor('user:2', '/a')])
})

test('清理按 scope 限制条目数并优先淘汰最旧条目', async () => {
  const base = 1_700_000_000_000
  const keys = ['a', 'b', 'c'].map((name) => localCacheKeyFor('user:p', `/${name}`))
  for (const [index, key] of keys.entries()) {
    await idbSet(key, { value: key, storedAt: base + index * 1_000, version: CACHE_SCHEMA_VERSION })
  }
  await idbSet(localCacheKeyFor('user:q', '/keep'), {
    value: 'keep',
    storedAt: base,
    version: CACHE_SCHEMA_VERSION,
  })

  const removed = await pruneCacheScope('user:p', { now: base + 3_000, maxAgeMs: 60_000, maxEntries: 2 })
  assert.equal(removed, 1)
  assert.deepEqual((await idbKeys()).sort(), [keys[1], keys[2], localCacheKeyFor('user:q', '/keep')].sort())
})
