import assert from 'node:assert/strict'
import test from 'node:test'
import { decidePassageSave, normalizePassageSource } from '../../src/components/library/passageSave'

const base = { text: '原文', source: '我写的' }

test('条目已被删除时不复活', () => {
  assert.equal(decidePassageSave({ entry: null, baseline: base, desired: { text: '改后', source: '我写的' } }), 'missing')
})

test('只改了出处也走冲突，不静默覆盖', () => {
  const entry = { text: '原文', source: '2024 全国甲卷' }
  const desired = { text: '原文', source: '我写的' }
  assert.equal(decidePassageSave({ entry, baseline: base, desired }), 'conflict')
})

test('远端改动与我要写入完全一致时放行', () => {
  const entry = { text: '改后', source: '新的出处' }
  const desired = { text: '改后', source: '新的出处' }
  assert.equal(decidePassageSave({ entry, baseline: base, desired }), 'ok')
})

test('远端未动正常保存放行', () => {
  const entry = { text: '原文', source: '我写的' }
  assert.equal(decidePassageSave({ entry, baseline: base, desired: { text: '我的新稿', source: '我写的' } }), 'ok')
})

test('正文与出处都被远端改过会冲突', () => {
  const entry = { text: '远端稿', source: '远端出处' }
  assert.equal(decidePassageSave({ entry, baseline: base, desired: { text: '我的新稿', source: '我写的' } }), 'conflict')
})

test('出处归一化：清空等价于默认值', () => {
  assert.equal(normalizePassageSource('  '), '我写的')
  assert.equal(normalizePassageSource(null), '我写的')
  assert.equal(normalizePassageSource(' 2024 卷 '), '2024 卷')
  const entry = { text: '原文', source: '' }
  assert.equal(decidePassageSave({ entry, baseline: { text: '原文', source: '' }, desired: { text: '原文', source: '我写的' } }), 'ok')
})
