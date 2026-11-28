import assert from 'node:assert/strict'
import test from 'node:test'
import {
  adoptRecapText,
  mergeRecapText,
  RECAP_TEXT_MAX,
  setRecapText,
} from '../../src/views/chinese/recapDraft.js'

test('setRecapText 超上限时截断并明确报告，不再静默丢', () => {
  const ok = setRecapText('正常草稿')
  assert.deepEqual(ok, { text: '正常草稿', truncated: false })
  const over = setRecapText('字'.repeat(RECAP_TEXT_MAX + 10))
  assert.equal(over.truncated, true)
  assert.equal(over.text.length, RECAP_TEXT_MAX)
})

test('mergeRecapText 合并旧草稿：合得下才合，合不下明确拒绝且两份都保留', () => {
  const merged = mergeRecapText('现有草稿。', '旧结构分析草稿。')
  assert.equal(merged.ok, true)
  assert.ok(merged.ok && merged.text.includes('现有草稿。') && merged.text.includes('旧结构分析草稿。'))
  const over = mergeRecapText('字'.repeat(RECAP_TEXT_MAX - 5), '旧'.repeat(20))
  assert.equal(over.ok, false)
  assert.ok(!over.ok && /没有合并/.test(over.reason))
  assert.ok(!over.ok && /保留/.test(over.reason))
})

test('adoptRecapText 装入超长内容时拒绝并说明来源内容原样保留', () => {
  const ok = adoptRecapText('送评正文。')
  assert.equal(ok.ok, true)
  const over = adoptRecapText('字'.repeat(RECAP_TEXT_MAX + 1))
  assert.equal(over.ok, false)
  assert.ok(!over.ok && /原样保留/.test(over.reason))
  assert.ok(!over.ok && /没有装入/.test(over.reason))
})
