import assert from 'node:assert/strict'
import test from 'node:test'
import { memoryLimitFor, memoryQuotaFacts } from '../../src/lib/memoryQuota.js'

test('记忆条目额度按当前档位：Basic 200、Plus 5000、Pro 10000、owner 不限', () => {
  assert.equal(memoryLimitFor('free'), 200)
  assert.equal(memoryLimitFor('premium'), 5000)
  assert.equal(memoryLimitFor('ultra'), 10000)
  assert.equal(memoryLimitFor('owner'), null)
})

test('记忆额度契约：used 取实际条目数，free 未满是 canCreate', () => {
  const quota = memoryQuotaFacts('free', 3)
  assert.deepEqual(quota, { plan: 'free', used: 3, limit: 200, remaining: 197, canCreate: true })
})

test('记忆额度契约：达到上限后 remaining 归零且不可再建，超限不出现负数', () => {
  assert.deepEqual(memoryQuotaFacts('premium', 5000), {
    plan: 'premium',
    used: 5000,
    limit: 5000,
    remaining: 0,
    canCreate: false,
  })
  assert.deepEqual(memoryQuotaFacts('ultra', 10012), {
    plan: 'ultra',
    used: 10012,
    limit: 10000,
    remaining: 0,
    canCreate: false,
  })
})

test('记忆额度契约：owner 不限，remaining 为 null 且始终可建', () => {
  assert.deepEqual(memoryQuotaFacts('owner', 999999), {
    plan: 'owner',
    used: 999999,
    limit: null,
    remaining: null,
    canCreate: true,
  })
})

test('记忆额度契约：未知档位按 Basic 额度兜底，不抛错', () => {
  assert.equal(memoryLimitFor('something'), 200)
  assert.equal(memoryQuotaFacts('something', 0).limit, 200)
})
