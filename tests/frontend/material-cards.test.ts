import assert from 'node:assert/strict'
import test from 'node:test'
import {
  collectedCardIds,
  compactQuote,
  isCardCollected,
  personalMaterialQuote,
  wenshuCardQuote,
  wenshuCollectDraft,
} from '../../src/views/chinese/materialCards'
import type { WenshuMaterial } from '../../src/views/chinese/wenshuTypes'

const card: WenshuMaterial = {
  id: 'm01',
  type: 'person',
  title: '苏轼：旷达与自持',
  themes: ['旷达', '逆境'],
  text: '苏轼在黄州写下《赤壁赋》，以旷达化解困顿。',
  quote: '一蓑烟雨任平生。',
  usage: '逆境中的精神自由',
  source: '《苏东坡传》',
}

test('折叠卡片只取一条短金句并保留省略号', () => {
  assert.equal(compactQuote('  第一句。第二句。 '), '第一句。')
  assert.equal(compactQuote('没有句号但很长的文字'.repeat(8), 6), '没有句号但…')
  assert.equal(compactQuote(''), '')
  assert.equal(wenshuCardQuote(card), '一蓑烟雨任平生。')
  assert.equal(wenshuCardQuote({ ...card, quote: undefined, text: '没有金句时取正文首句。' }), '没有金句时取正文首句。')
})

test('个人素材优先展示旧版收藏写入的金句行', () => {
  const content = '苏轼在黄州写下《赤壁赋》。\n金句：「一蓑烟雨任平生。」'
  assert.equal(personalMaterialQuote({ content }), '「一蓑烟雨任平生。」')
  assert.equal(personalMaterialQuote({ content: '第一句。第二句。' }), '第一句。')
})

test('收藏草稿沿用旧版「存到个人素材库」的正文格式', () => {
  const draft = wenshuCollectDraft(card)
  assert.deepEqual(draft, {
    cardId: 'm01',
    kind: 'person',
    title: '苏轼：旷达与自持',
    content: '苏轼在黄州写下《赤壁赋》，以旷达化解困顿。\n金句：「一蓑烟雨任平生。」',
    themes: ['旷达', '逆境'],
    angles: [],
    source: '《苏东坡传》',
    note: '适用：逆境中的精神自由',
  })
  const quoteCard: WenshuMaterial = { ...card, id: 'q01', type: 'quote', quote: undefined }
  assert.equal(wenshuCollectDraft(quoteCard).kind, 'quote')
  const theoryCard: WenshuMaterial = { ...card, type: 'theory' }
  assert.equal(wenshuCollectDraft(theoryCard).kind, 'expression')
})

test('收藏态兼容服务端关联素材与旧版 fav，且不重复', () => {
  const ids = collectedCardIds(
    [{ wenshuCardId: 'm01' }, { wenshuCardId: 'm02' }, { wenshuCardId: null }],
    ['m02', 'm03', 'm03'],
  )
  assert.deepEqual([...ids].sort(), ['m01', 'm02', 'm03'])
  assert.equal(isCardCollected('m03', ids, ['m03']), true)
  assert.equal(isCardCollected('m04', ids, ['m03']), false)
})
