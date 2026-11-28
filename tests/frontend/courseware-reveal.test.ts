import assert from 'node:assert/strict'
import test from 'node:test'
import { createWritingTimeline, prefersReducedMotion } from '../../src/components/courseware/writingReveal'

function timelineOf(weights: number[]) {
  return createWritingTimeline(() => weights)
}

test('板书按片段顺序逐渐呈现，同一时刻只有一个绘制点', () => {
  const timeline = timelineOf([4, 8, 6])
  timeline.replay()
  let lastCursor = -1
  for (let elapsed = 0; elapsed < 8000; elapsed += 30) {
    timeline.advance(30)
    const cursor = timeline.cursor()
    if (cursor >= 0) {
      assert.ok(cursor >= lastCursor, '笔光标只向后推进，不回头')
      lastCursor = cursor
      assert.equal(timeline.visible(cursor), true)
    }
    const partial = [0, 1, 2].filter((index) => {
      const style = timeline.clipStyle(index)
      const inset = style ? /inset\(-15% ([\d.]+)%/.exec(style.clipPath ?? '') : null
      return inset ? Number(inset[1]) < 100 : false
    })
    assert.ok(partial.length <= 1, '同一时刻至多一个片段在绘制')
  }
  assert.ok(lastCursor >= 2, '光标走完全部片段')
  assert.equal(timeline.state().index, 3)
  assert.equal(timeline.cursor(), -1)
  assert.equal(timeline.state().playing, false)
})

test('未揭示片段不可见且无光标，线条进度从 0 起步', () => {
  const timeline = timelineOf([10, 10])
  timeline.replay()
  timeline.advance(100)
  assert.equal(timeline.cursor(), 0)
  assert.equal(timeline.visible(1), false)
  assert.equal(timeline.lineProgress(1), 0)
  assert.equal(timeline.lineProgress(0) > 0, true)
  assert.equal(timeline.clipStyle(1) !== null, true)
})

test('skip 立即完整呈现全部片段并清掉光标', () => {
  const timeline = timelineOf([30, 30, 30])
  timeline.replay()
  timeline.advance(50)
  timeline.skip()
  for (let index = 0; index < 3; index += 1) {
    assert.equal(timeline.shown(index), true)
    assert.equal(timeline.clipStyle(index), null)
    assert.equal(timeline.lineProgress(index), 1)
  }
  assert.equal(timeline.cursor(), -1)
  assert.equal(timeline.state().playing, false)
})

test('replay 从头重播并恢复单光标', () => {
  const timeline = timelineOf([5, 5])
  timeline.replay()
  timeline.advance(2000)
  assert.equal(timeline.state().index, 2)
  timeline.replay()
  assert.equal(timeline.state().index, 0)
  assert.equal(timeline.state().playing, true)
  assert.equal(timeline.cursor(), 0)
  assert.equal(timeline.lineProgress(0), 0)
})

test('总时长受上限压缩，给足时间必然画完', () => {
  const weights = Array.from({ length: 40 }, () => 200)
  const timeline = timelineOf(weights)
  timeline.replay()
  for (let elapsed = 0; elapsed < 7000; elapsed += 25) timeline.advance(25)
  assert.equal(timeline.state().index, weights.length)
  assert.equal(timeline.state().playing, false)
  assert.equal(timeline.cursor(), -1)
})

test('空内容无需绘制', () => {
  const timeline = timelineOf([])
  timeline.replay()
  assert.equal(timeline.state().playing, false)
  assert.equal(timeline.cursor(), -1)
  assert.equal(timeline.visible(0), true)
})

test('片段画完后线条收满，clip 样式随之撤掉', () => {
  const timeline = timelineOf([4])
  timeline.replay()
  timeline.advance(5000)
  assert.equal(timeline.clipStyle(0), null)
  assert.equal(timeline.lineProgress(0), 1)
})

test('无 window.matchMedia 的环境下不抛错', () => {
  assert.equal(prefersReducedMotion(), false)
})
