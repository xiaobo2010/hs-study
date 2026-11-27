import assert from 'node:assert/strict'
import test from 'node:test'
import { addAfToFuel, applyPlanToFuel, planDailyLimit, planMonthlyLimit } from '../../src/mock/sponsorPlan.js'
import type { AdminUserFuel } from '../../src/types/admin.js'

function freeFuel(): AdminUserFuel {
  return {
    period: '202611',
    used: 137,
    limit: 500,
    plan: 'free',
    source: 'plan_default',
    daily: { period: '20261127', used: 12, limit: 50 },
  }
}

test('档位默认额度：Basic 500/50、Plus 3000/200、Pro 6000/400', () => {
  assert.equal(planMonthlyLimit('free'), 500)
  assert.equal(planMonthlyLimit('premium'), 3000)
  assert.equal(planMonthlyLimit('ultra'), 6000)
  assert.deepEqual(planDailyLimit('free', 12), { used: 12, limit: 50 })
  assert.deepEqual(planDailyLimit('premium', 12), { used: 12, limit: 200 })
  assert.deepEqual(planDailyLimit('ultra', 12), { used: 12, limit: 400 })
  assert.equal(planDailyLimit('owner', 12), undefined)
})

test('升 Pro：plan_default 下换成 Pro 新基准，日额度同步 400', () => {
  const next = applyPlanToFuel(freeFuel(), 'ultra', '20261127')
  assert.equal(next.plan, 'ultra')
  assert.equal(next.limit, 6000)
  assert.deepEqual(next.daily, { period: '20261127', used: 12, limit: 400 })
  assert.equal(next.source, 'plan_default')
})

test('AF + 升 Pro：先换新基准再加 AF（与后端先 sync_plan_budget 再累加一致）', () => {
  const next = addAfToFuel(applyPlanToFuel(freeFuel(), 'ultra', '20261127'), 500)
  assert.equal(next.limit, 6500)
  assert.equal(next.source, 'override')
  const reversed = applyPlanToFuel(addAfToFuel(freeFuel(), 500), 'ultra', '20261127')
  assert.equal(reversed.limit, 1000)
})

test('已有 override 额度时升档不覆盖自定义额度，AF 只做累加', () => {
  const override: AdminUserFuel = { ...freeFuel(), limit: 800, source: 'override' }
  const planned = applyPlanToFuel(override, 'ultra', '20261127')
  assert.equal(planned.limit, 800)
  assert.equal(planned.plan, 'ultra')
  assert.equal(addAfToFuel(planned, 100).limit, 900)
})

test('free 不是可授予档位：applyPlanToFuel 原样返回', () => {
  const fuel = freeFuel()
  assert.equal(applyPlanToFuel(fuel, 'free', '20261127'), fuel)
})
