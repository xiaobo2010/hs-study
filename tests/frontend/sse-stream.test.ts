import assert from 'node:assert/strict'
import test from 'node:test'
import {
  isAbortError,
  readSseStream,
  SseIdleTimeoutError,
  SseMissingTerminalError,
} from '../../src/lib/sse.js'

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function pushStream(): {
  stream: ReadableStream<Uint8Array>
  push: (text: string) => void
  pushBytes: (bytes: Uint8Array) => void
  close: () => void
} {
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
  })
  return {
    stream,
    push: (text: string) => controller.enqueue(new TextEncoder().encode(text)),
    pushBytes: (bytes: Uint8Array) => controller.enqueue(bytes),
    close: () => controller.close(),
  }
}

test('terminal frame ends the stream without waiting for EOF and releases the reader', async () => {
  const source = pushStream()
  const events: string[] = []
  source.push('data: one\n\n')
  source.push('data: two\n\n')
  source.push('data: [DONE]\n\n')
  await readSseStream(source.stream, (data) => events.push(data), undefined, {
    isTerminal: (data) => data === '[DONE]',
    requireTerminal: true,
    idleMs: 5000,
  })
  assert.deepEqual(events, ['one', 'two', '[DONE]'])
  assert.equal(source.stream.locked, false)
})

test('EOF without a terminal frame raises when one is required', async () => {
  const source = pushStream()
  const events: string[] = []
  source.push('data: one\n\n')
  source.close()
  await assert.rejects(
    readSseStream(source.stream, (data) => events.push(data), undefined, {
      isTerminal: (data) => data === '[DONE]',
      requireTerminal: true,
    }),
    (error: unknown) => {
      assert.ok(error instanceof SseMissingTerminalError)
      assert.ok(!isAbortError(error))
      return true
    },
  )
  assert.deepEqual(events, ['one'])
  assert.equal(source.stream.locked, false)
})

test('EOF without a terminal frame stays compatible when not required', async () => {
  const source = pushStream()
  const events: string[] = []
  source.push('data: one\n\n')
  source.push('data: two\n\n')
  source.close()
  await readSseStream(source.stream, (data) => events.push(data))
  assert.deepEqual(events, ['one', 'two'])
  assert.equal(source.stream.locked, false)
})

test('silence beyond the idle window raises an idle timeout, not an abort', async () => {
  const source = pushStream()
  source.push('data: one\n\n')
  await assert.rejects(readSseStream(source.stream, () => undefined, undefined, { idleMs: 40 }), (error: unknown) => {
    assert.ok(error instanceof SseIdleTimeoutError)
    assert.ok(!isAbortError(error))
    return true
  })
  assert.equal(source.stream.locked, false)
})

test('empty chunks do not refresh the idle window', async () => {
  const source = pushStream()
  source.push('data: one\n\n')
  const started = Date.now()
  void delay(200).then(() => source.pushBytes(new Uint8Array(0)))
  await assert.rejects(readSseStream(source.stream, () => undefined, undefined, { idleMs: 250 }), (error: unknown) => {
    assert.ok(error instanceof SseIdleTimeoutError)
    return true
  })
  const elapsed = Date.now() - started
  assert.ok(elapsed < 380, `idle window should end 250ms after the last real byte, took ${elapsed}ms`)
})

test('steady real bytes keep the stream alive past the idle window', async () => {
  const source = pushStream()
  const events: string[] = []
  for (let i = 0; i < 6; i++) {
    void delay(i * 25).then(() => source.push(`data: n${i}\n\n`))
  }
  void delay(175).then(() => {
    source.push('data: [DONE]\n\n')
    source.close()
  })
  await readSseStream(source.stream, (data) => events.push(data), undefined, {
    idleMs: 200,
    isTerminal: (data) => data === '[DONE]',
    requireTerminal: true,
  })
  assert.deepEqual(events, ['n0', 'n1', 'n2', 'n3', 'n4', 'n5', '[DONE]'])
  assert.equal(source.stream.locked, false)
})

test('external abort interrupts a pending read immediately as an abort', async () => {
  const source = pushStream()
  source.push('data: one\n\n')
  const controller = new AbortController()
  void delay(20).then(() => controller.abort())
  const started = Date.now()
  await assert.rejects(
    readSseStream(source.stream, () => undefined, controller.signal, { idleMs: 5000 }),
    (error: unknown) => {
      assert.ok(isAbortError(error))
      assert.ok(!(error instanceof SseIdleTimeoutError))
      return true
    },
  )
  assert.ok(Date.now() - started < 1000, 'abort must not wait for the idle window')
  assert.equal(source.stream.locked, false)
})

test('abort before reading starts is still an abort', async () => {
  const source = pushStream()
  const controller = new AbortController()
  controller.abort()
  await assert.rejects(readSseStream(source.stream, () => undefined, controller.signal), (error: unknown) => {
    assert.ok(isAbortError(error))
    return true
  })
  assert.equal(source.stream.locked, false)
})
