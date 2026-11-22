import assert from 'node:assert/strict'
import test from 'node:test'
import { appendOcrJsonText, appendOcrText } from '../../src/lib/ocr-text.js'

test('OCR appends without replacing existing text or adding empty content', () => {
  assert.equal(appendOcrText('原有题干', '\n补充条件\n'), '原有题干\n补充条件')
  assert.equal(appendOcrText('已有换行\n', '补充'), '已有换行\n补充')
  assert.equal(appendOcrText('原文', '  \n'), '原文')
  assert.equal(appendOcrText('', '新题目'), '新题目')
})

test('JSON OCR updates only stem.text and preserves structured fields', () => {
  const stem = { text: '原题', options: ['A', 'B'], image: { id: 7 }, latex: 'x^2' }
  assert.deepEqual(JSON.parse(appendOcrJsonText(JSON.stringify(stem), '补充条件')), {
    ...stem, text: '原题\n补充条件',
  })
  assert.deepEqual(JSON.parse(appendOcrJsonText('null', '新题目')), { text: '新题目' })
})

test('JSON OCR rejects malformed data and nontext targets', () => {
  for (const source of ['{bad', '[]', '42', '{"text":42}', '{"text":{}}']) {
    assert.throws(() => appendOcrJsonText(source, '识别文字'))
  }
})
