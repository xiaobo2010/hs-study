import assert from 'node:assert/strict'
import test from 'node:test'
import {
  isWenshuReviewSource,
  pickConversationByContext,
} from '../../src/stores/coachContextMatch.js'

interface ContextLike {
  subject: string
  title: string
  source?: string
}

interface ConversationLike {
  title: string
  context: ContextLike | null
}

function context(source?: string, title = '片段评审与修改'): ContextLike {
  return { subject: 'chinese', title, ...(source === undefined ? {} : { source }) }
}

function conversation(contextValue: ContextLike | null, title = '片段评审与修改'): ConversationLike {
  return { title, context: contextValue }
}

test('wenshu 评审：context=null 的同名历史不复用', () => {
  const old = conversation(null)
  assert.equal(pickConversationByContext([old], context('wenshu:rewrite:aaaa1111'), true), null)
  assert.equal(pickConversationByContext([old], context('wenshu:langup:bbbb2222'), true), null)
})

test('wenshu 评审：不同 source 不复用，同 source 复用', () => {
  const old = conversation(context('wenshu:rewrite:aaaa1111'))
  assert.equal(pickConversationByContext([old], context('wenshu:rewrite:bbbb2222'), true), null)
  assert.equal(pickConversationByContext([old], context('wenshu:rewrite:aaaa1111'), true), old)
})

test('作文写作助手按题目和目标范围隔离同名历史', () => {
  const title = '作文写作助手'
  const orphan = conversation(null, title)
  const exact = conversation(context('wenshu:flow:q1:para:p1', title), title)
  const sameCountOtherTargets = conversation(context('wenshu:flow:q1:multi:p1,p2', title), title)
  assert.equal(pickConversationByContext([orphan], context('wenshu:flow:q1:para:p1', title), true), null)
  assert.equal(pickConversationByContext([exact], context('wenshu:flow:q2:para:p1', title), true), null)
  assert.equal(pickConversationByContext([exact], context('wenshu:flow:q1:para:p2', title), true), null)
  assert.equal(pickConversationByContext([sameCountOtherTargets], context('wenshu:flow:q1:multi:p2,p3', title), true), null)
  assert.equal(pickConversationByContext([exact], context('wenshu:flow:q1:para:p1', title), true), exact)
})

test('普通 Coach：context=null 同名历史仍按原行为回退', () => {
  const old = conversation(null, '每日任务')
  assert.equal(pickConversationByContext([old], context(undefined, '每日任务'), true), old)
  assert.equal(pickConversationByContext([old], context(undefined, '每日任务'), false), null)
})

test('普通 Coach：精确 context 匹配保持原行为', () => {
  const exact = conversation(context('chinese', '每日任务'), '每日任务')
  assert.equal(pickConversationByContext([exact], context('chinese', '每日任务'), false), exact)
})

test('作文评审 source 前缀识别', () => {
  assert.equal(isWenshuReviewSource('wenshu:rewrite:aaaa1111'), true)
  assert.equal(isWenshuReviewSource('wenshu:langup:bbbb2222'), true)
  assert.equal(isWenshuReviewSource('wenshu:flow:q1:full'), true)
  assert.equal(isWenshuReviewSource('wenshu:other'), false)
  assert.equal(isWenshuReviewSource(undefined), false)
})
