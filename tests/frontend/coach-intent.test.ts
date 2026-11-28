import assert from 'node:assert/strict'
import test from 'node:test'
import { streamCoachSessionChat } from '../../src/api/coach.js'
import {
  captureCoachIntent,
  coachIntentRequestFields,
  COACH_INTENT_KEY_PREFIX,
  createCoachIntentKey,
  isIntentForAccount,
} from '../../src/stores/coachIntent'

const context = {
  subject: 'math' as const,
  title: '函数题',
  source: '题库',
  content: '不在意图快照里',
  ref: { kind: 'problem' as const, id: 88 },
}

const base = {
  content: '这题怎么做',
  owner: 'user:7',
  epoch: 3,
  context,
  model: 'model-a',
  reasoningEnabled: true,
  reasoningEffort: 'high',
  useMemory: true,
  useSearch: true,
  libraryItemIds: ['lib-1'],
}

test('每次新意图生成不同且不超过 255 的 key', () => {
  const first = createCoachIntentKey()
  const second = createCoachIntentKey()
  assert.notEqual(first, second)
  assert.ok(first.startsWith(`${COACH_INTENT_KEY_PREFIX}-`))
  assert.ok(first.length <= 255)
  assert.ok(second.length <= 255)
})

test('capture 冻结首轮选择并复制引用，不受后续设置数组改动影响', () => {
  const ids = ['lib-1']
  const intent = captureCoachIntent({ ...base, libraryItemIds: ids })
  ids.push('lib-2')
  assert.deepEqual(intent.libraryItemIds, ['lib-1'])
  assert.equal(Object.isFrozen(intent), true)
  assert.equal(Object.isFrozen(intent.libraryItemIds), true)
  assert.deepEqual(intent.contextRef, { kind: 'problem', id: 88 })
  assert.deepEqual(intent.pageContext, { subject: 'math', title: '函数题', source: '题库' })
  assert.equal(intent.owner, 'user:7')
  assert.equal(intent.epoch, 3)
})

test('请求字段只包含首轮快照，content 永远是原文', () => {
  const intent = captureCoachIntent(base)
  assert.deepEqual(coachIntentRequestFields(intent), {
    content: '这题怎么做',
    contextRef: { kind: 'problem', id: 88 },
    pageContext: { subject: 'math', title: '函数题', source: '题库' },
    useMemory: true,
    model: 'model-a',
    reasoningEnabled: true,
    reasoningEffort: 'high',
    useSearch: true,
    libraryItemIds: ['lib-1'],
    idempotencyKey: intent.key,
  })
})

test('默认模型/空 reasoning/空 library 不发送空字段', () => {
  const intent = captureCoachIntent({
    ...base,
    context: null,
    model: '',
    reasoningEnabled: false,
    reasoningEffort: '',
    useMemory: false,
    useSearch: false,
    libraryItemIds: [],
  })
  assert.deepEqual(coachIntentRequestFields(intent), {
    content: '这题怎么做',
    useMemory: false,
    reasoningEnabled: false,
    useSearch: false,
    idempotencyKey: intent.key,
  })
})

test('意图只能在同一账号与同一 epoch 重试', () => {
  const intent = captureCoachIntent(base)
  assert.equal(isIntentForAccount(intent, 'user:7', 3), true)
  assert.equal(isIntentForAccount(intent, 'user:8', 3), false)
  assert.equal(isIntentForAccount(intent, 'user:7', 4), false)
})

test('会话流按窄接口发送 Idempotency-Key，请求体不带 key', async () => {
  const originalFetch = globalThis.fetch
  const captured: { headers?: Headers; body?: Record<string, unknown> } = {}
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    captured.headers = new Headers(init?.headers)
    captured.body = JSON.parse(String(init?.body)) as Record<string, unknown>
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode('data: [DONE]\n\n'))
        controller.close()
      },
    })
    return new Response(body, { status: 200, headers: { 'content-type': 'text/event-stream' } })
  }) as typeof fetch
  try {
    await streamCoachSessionChat({
      sessionId: '9',
      content: '原文',
      idempotencyKey: 'coach-intent-test-key',
      onDelta: () => undefined,
    })
  } finally {
    globalThis.fetch = originalFetch
  }
  assert.equal(captured.headers?.get('Idempotency-Key'), 'coach-intent-test-key')
  assert.equal(captured.body?.content, '原文')
  assert.equal(Object.hasOwn(captured.body ?? {}, 'idempotencyKey'), false)
})
