import assert from 'node:assert/strict'
import test from 'node:test'
import {
  PLAN_GATE_RANK,
  isPlanGate,
  planGateAllows,
  planGateLabel,
  planRankOf,
} from '../../src/components/coach/planGate.js'

test('教练档位排序：free 0 < premium 1 < ultra 2 < owner 3', () => {
  assert.deepEqual(PLAN_GATE_RANK, { free: 0, premium: 1, ultra: 2, owner: 3 })
  assert.equal(planRankOf('free'), 0)
  assert.equal(planRankOf('premium'), 1)
  assert.equal(planRankOf('ultra'), 2)
  assert.equal(planRankOf('owner'), 3)
  assert.equal(planRankOf(null), 0)
  assert.equal(planRankOf(undefined), 0)
})

test('模型见与不见：Pro 越过 Plus 门，Plus 不得越过 Pro 门', () => {
  assert.equal(planGateAllows('ultra', 'premium'), true)
  assert.equal(planGateAllows('ultra', 'ultra'), true)
  assert.equal(planGateAllows('premium', 'ultra'), false)
  assert.equal(planGateAllows('free', 'premium'), false)
  assert.equal(planGateAllows('owner', 'ultra'), true)
  assert.equal(planGateAllows('premium', 'free'), true)
})

test('模型见与不见：无门或档位未知时不拦截', () => {
  assert.equal(planGateAllows('free', null), true)
  assert.equal(planGateAllows(null, 'ultra'), true)
  assert.equal(planGateAllows(null, null), true)
})

test('档位门文案：Basic/Plus/Pro 三档台阶与 owner 专属', () => {
  assert.equal(planGateLabel('free'), 'Basic 及以上')
  assert.equal(planGateLabel('premium'), 'Plus 及以上')
  assert.equal(planGateLabel('ultra'), 'Pro 及以上')
  assert.equal(planGateLabel('owner'), '仅 owner')
  assert.equal(planGateLabel(null), '不限')
})

test('档位门解析：ultra 合法，pro 别名不认', () => {
  assert.equal(isPlanGate('ultra'), true)
  assert.equal(isPlanGate('pro'), false)
  assert.equal(isPlanGate('Ultra'), false)
  assert.equal(isPlanGate(undefined), false)
})
