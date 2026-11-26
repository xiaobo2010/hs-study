import assert from 'node:assert/strict'
import test from 'node:test'
import {
  attachScopeLabel,
  buildFullAttach,
  buildSelectionAttach,
  composeAttachMessage,
} from '../../src/components/library/attachBlock'

const LIMIT = 2000

test('短稿全文带上且注明全文', () => {
  const block = buildFullAttach('一二三'.repeat(50), '帮我改这段')
  assert.ok(block)
  assert.equal(block.truncated, false)
  assert.equal(block.carry, 150)
  assert.match(block.head, /最新全文 150 字/)
  const message = composeAttachMessage(block, '帮我改这段')
  assert.ok(message.length <= LIMIT)
  assert.ok(message.endsWith('帮我改这段'))
})

test('长稿截取开头并注明范围，总长不超上限', () => {
  const body = '稿'.repeat(100000)
  const block = buildFullAttach(body, '这段怎么改？')
  assert.ok(block)
  assert.equal(block.truncated, true)
  assert.ok(block.carry <= 1500)
  assert.ok(block.carry >= 200)
  assert.match(block.head, /共 100000 字/)
  assert.match(block.head, /后面还有/)
  const message = composeAttachMessage(block, '这段怎么改？')
  assert.ok(message.length <= LIMIT)
  assert.equal(message.length, block.head.length + 2 + block.carry + 2 + '这段怎么改？'.length)
})

test('头部较长时预算含头部也不会超限', () => {
  for (let textLen = 0; textLen <= 1750; textLen += 7) {
    const text = '问'.repeat(textLen)
    const block = buildFullAttach('稿'.repeat(5000), text)
    if (block === null) continue
    const message = composeAttachMessage(block, text)
    assert.ok(message.length <= LIMIT, `textLen=${textLen} message=${message.length}`)
    assert.equal(message.length, block.head.length + 2 + block.carry + 2 + textLen)
  }
})

test('问题太长放不下稿子时返回空，不静默截断', () => {
  const block = buildFullAttach('稿'.repeat(5000), '问'.repeat(1850))
  assert.equal(block, null)
})

test('选中段落按实际字数带上', () => {
  const block = buildSelectionAttach('选中的一小段文字', '指出问题')
  assert.ok(block)
  assert.equal(block.truncated, false)
  assert.match(block.head, /我选中的这一段（8 字）/)
  assert.ok(composeAttachMessage(block, '指出问题').length <= LIMIT)
})

test('选中段落过长也截取并注明', () => {
  const block = buildSelectionAttach('选'.repeat(2000), '好')
  assert.ok(block)
  assert.equal(block.truncated, true)
  assert.ok(block.carry <= 1500)
  assert.match(block.head, /先带开头 \d+ 字/)
  assert.ok(composeAttachMessage(block, '好').length <= LIMIT)
})

test('空正文返回空', () => {
  assert.equal(buildFullAttach('   ', '问'), null)
  assert.equal(buildSelectionAttach('', '问'), null)
})

test('范围标签显示真实发送范围', () => {
  assert.equal(attachScopeLabel('full', 800), '将随消息带上全文 800 字')
  assert.match(attachScopeLabel('full', 9000), /开头最多 1500 字（共 9000 字，注明后略）/)
  assert.equal(attachScopeLabel('selection', 42), '将随消息带上选中的 42 字')
})
