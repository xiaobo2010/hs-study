import assert from 'node:assert/strict'
import test from 'node:test'
import { getCacheScope, localCacheKey, setCacheScope } from '../../src/lib/local-cache'

test('本地缓存按账号隔离键', () => {
  setCacheScope('user:7')
  assert.equal(getCacheScope(), 'user:7')
  assert.equal(localCacheKey('/api/v1/today/tasks'), 'user:7::/api/v1/today/tasks')
  setCacheScope('user:8')
  assert.notEqual(localCacheKey('/api/v1/today/tasks'), 'user:7::/api/v1/today/tasks')
})

test('未登录时使用匿名命名空间', () => {
  setCacheScope('')
  assert.equal(getCacheScope(), 'anonymous')
  assert.equal(localCacheKey('/api/v1/today/tasks'), 'anonymous::/api/v1/today/tasks')
})
