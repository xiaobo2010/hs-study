import assert from 'node:assert/strict'
import test from 'node:test'
import {
  CHAT_STREAM_RENDER_INTERVAL,
  createThrottledRunner,
  renderChatBody,
} from '../../packages/xiaobo-ui/src/lib/chat-render'
import {
  COACH_BOTTOM_TOLERANCE,
  anchorScrollTop,
  isNearBottom,
  resolveScrollIntent,
} from '../../src/components/coach/scroll-follow'

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

test('底部判定尊重用户上滚：容差边界内才跟随', () => {
  assert.equal(isNearBottom(1000, 580, 420), true)
  assert.equal(isNearBottom(1000, 1000 - 420 - COACH_BOTTOM_TOLERANCE + 1, 420), true)
  assert.equal(isNearBottom(1000, 1000 - 420 - COACH_BOTTOM_TOLERANCE, 420), false)
  assert.equal(isNearBottom(2000, 0, 420), false)
  assert.equal(isNearBottom(420, 0, 420), true)
  assert.equal(isNearBottom(500, 60, 300, 40), false)
})

test('加载更早消息的滚动锚点线性保持', () => {
  assert.equal(anchorScrollTop(1200, 1800, 0), 600)
  assert.equal(anchorScrollTop(1200, 1800, 137), 737)
  assert.equal(anchorScrollTop(1200, 1200, 500), 500)
  assert.equal(anchorScrollTop(1200, 300, 0), 0)
})

test('Markdown 渲染保留转义安全边界', () => {
  const html = renderChatBody('<script>alert(1)</script>\n\n**粗体** 与 `code`', false)
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'))
  assert.ok(!html.includes('<script>'))
  assert.ok(html.includes('<strong>粗体</strong>'))
  assert.ok(html.includes('<code'))
})

test('流式光标只在 streaming 时追加，终态立即去掉', () => {
  const streaming = renderChatBody('第一段', true)
  assert.ok(streaming.endsWith('</p>'))
  assert.ok(streaming.includes('stream-caret'))
  const done = renderChatBody('第一段', false)
  assert.ok(!done.includes('stream-caret'))
  assert.ok(done.endsWith('</p>'))
  const list = renderChatBody('- a\n- b', true)
  assert.ok(list.endsWith('<span class="stream-caret" aria-hidden="true"></span>'))
  assert.equal(renderChatBody('', true), '')
  assert.ok(renderChatBody('', true).length === 0)
})

test('流式渲染限频：突发 delta 合并为 leading + trailing 两次', async () => {
  let calls = 0
  const runner = createThrottledRunner(() => {
    calls += 1
  }, 25)
  runner.schedule()
  assert.equal(calls, 1)
  runner.schedule()
  runner.schedule()
  runner.schedule()
  assert.equal(calls, 1)
  await delay(70)
  assert.equal(calls, 2)
  runner.cancel()
})

test('终态 flush 立即渲染并清掉挂起定时器', async () => {
  let calls = 0
  const runner = createThrottledRunner(() => {
    calls += 1
  }, 40)
  runner.schedule()
  runner.schedule()
  runner.flush()
  assert.equal(calls, 2)
  await delay(80)
  assert.equal(calls, 2)
})

test('卸载 cancel 丢弃未渲染的尾随帧', async () => {
  let calls = 0
  const runner = createThrottledRunner(() => {
    calls += 1
  }, 40)
  runner.schedule()
  runner.schedule()
  runner.cancel()
  await delay(80)
  assert.equal(calls, 1)
})

test('流式内容先长高、scroll 事件后到：不误关跟随', () => {
  const intent = resolveScrollIntent({
    scrollHeight: 12046,
    scrollTop: 8528,
    clientHeight: 546,
    lastFollowTop: 8504,
    atBottom: true,
  })
  assert.equal(intent.atBottom, true)
  assert.equal(intent.follow, true)
})

test('用户真实上滚后关闭跟随', () => {
  const intent = resolveScrollIntent({
    scrollHeight: 12046,
    scrollTop: 0,
    clientHeight: 546,
    lastFollowTop: 8504,
    atBottom: true,
  })
  assert.equal(intent.atBottom, false)
  assert.equal(intent.follow, false)
})

test('上滚后回到底部重新开启跟随', () => {
  const intent = resolveScrollIntent({
    scrollHeight: 12046,
    scrollTop: 12046 - 546,
    clientHeight: 546,
    lastFollowTop: 8504,
    atBottom: false,
  })
  assert.equal(intent.atBottom, true)
  assert.equal(intent.follow, false)
})

test('默认流式渲染间隔在 50-80ms 有界区间', () => {
  assert.ok(CHAT_STREAM_RENDER_INTERVAL >= 50)
  assert.ok(CHAT_STREAM_RENDER_INTERVAL <= 80)
})
