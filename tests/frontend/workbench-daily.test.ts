import assert from 'node:assert/strict'
import test from 'node:test'
import {
  dailyText,
  dailyTextClipped,
  DAILY_NOTE_MAX,
  DAILY_TEXT_MAX,
} from '../../src/views/chinese/workbenchDaily.js'

test('每日一句与今日素材共用同一预览长度：超长截断带省略号', () => {
  const long = '边'.repeat(DAILY_TEXT_MAX + 30)
  const collapsed = dailyText(long, false)
  assert.equal(Array.from(collapsed).length, DAILY_TEXT_MAX + 1)
  assert.ok(collapsed.endsWith('…'))
  const short = '短句。'
  assert.equal(dailyText(short, false), short)
})

test('展开后不丢内容：截断只发生在收起态', () => {
  const long = '境'.repeat(DAILY_TEXT_MAX + 30)
  assert.equal(dailyText(long, true), long)
  assert.equal(dailyTextClipped(long), true)
  assert.equal(dailyTextClipped('短句。'), false)
  assert.equal(dailyTextClipped('边'.repeat(DAILY_TEXT_MAX)), false)
})

test('正文与附注两档长度都可按字符安全截断', () => {
  const emoji = '👍'.repeat(DAILY_NOTE_MAX + 5)
  const collapsed = dailyText(emoji, false, DAILY_NOTE_MAX)
  assert.equal(Array.from(collapsed).length, DAILY_NOTE_MAX + 1)
  assert.equal(dailyText(emoji, true, DAILY_NOTE_MAX), emoji)
})
