import assert from 'node:assert/strict'
import test from 'node:test'
import { asPlanKey, PLAN_KEYS } from '../../src/api/planKey.js'

test('兑换响应解析：接受 free/premium/ultra/owner 四个规范键', () => {
  assert.equal(asPlanKey('free'), 'free')
  assert.equal(asPlanKey('premium'), 'premium')
  assert.equal(asPlanKey('ultra'), 'ultra')
  assert.equal(asPlanKey('owner'), 'owner')
  assert.deepEqual([...PLAN_KEYS], ['free', 'premium', 'ultra', 'owner'])
})

test('兑换响应解析：pro 别名与大小写变体一律丢弃', () => {
  assert.equal(asPlanKey('pro'), undefined)
  assert.equal(asPlanKey('Premium'), undefined)
  assert.equal(asPlanKey('ULTRA'), undefined)
  assert.equal(asPlanKey(''), undefined)
  assert.equal(asPlanKey(null), undefined)
  assert.equal(asPlanKey(undefined), undefined)
  assert.equal(asPlanKey(2), undefined)
  assert.equal(asPlanKey({ plan: 'ultra' }), undefined)
})
