import assert from 'node:assert/strict'
import test from 'node:test'
import { grantsLabel, planLabel, planLabels } from '../../src/components/admin/plan.js'
import type { PlanKey } from '../../src/types/admin.js'

test('运营台档位文案：free→Basic、premium→Plus、ultra→Pro、owner 保持 owner', () => {
  assert.equal(planLabels.free, 'Basic')
  assert.equal(planLabels.premium, 'Plus')
  assert.equal(planLabels.ultra, 'Pro')
  assert.equal(planLabels.owner, 'owner')
  assert.equal(planLabel('free'), 'Basic')
  assert.equal(planLabel('premium'), 'Plus')
  assert.equal(planLabel('ultra'), 'Pro')
  assert.equal(planLabel('owner'), 'owner')
})

test('运营台档位文案：未知键（含旧 pro 键位）回退 Basic', () => {
  assert.equal(planLabel('pro' as unknown as PlanKey), 'Basic')
  assert.equal(planLabel('vip' as unknown as PlanKey), 'Basic')
})

test('授予文案：Pro 档位带天数，AF 与档位同时展示', () => {
  assert.equal(grantsLabel({ plan: 'ultra', planDays: 30 }), '升Pro 30 天')
  assert.equal(grantsLabel({ plan: 'premium' }), '升Plus')
  assert.equal(grantsLabel({ af: 100, plan: 'ultra', planDays: 7 }), 'AF +100，升Pro 7 天')
  assert.equal(grantsLabel({ af: 50 }), 'AF +50')
  assert.equal(grantsLabel({}), '—')
  assert.equal(grantsLabel(null), '—')
})
