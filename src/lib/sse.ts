export interface SseEventFramer {
  push(chunk: string): string[]
  flush(): string[]
}

function parseBlock(block: string): string | null {
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (line === '' || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'data') dataLines.push(value)
  }
  return dataLines.length > 0 ? dataLines.join('\n') : null
}

export function createSseEventFramer(): SseEventFramer {
  let buffer = ''
  let pendingCR = false

  function drain(): string[] {
    const events: string[] = []
    for (;;) {
      const sep = buffer.indexOf('\n\n')
      if (sep < 0) break
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const data = parseBlock(block)
      if (data !== null) events.push(data)
    }
    return events
  }

  return {
    push(chunk: string): string[] {
      if (chunk === '') return []
      let text = chunk
      if (pendingCR) {
        pendingCR = false
        if (text.startsWith('\n')) text = text.slice(1)
        buffer += '\n'
      }
      if (text.endsWith('\r')) {
        pendingCR = true
        text = text.slice(0, -1)
      }
      buffer += text.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
      return drain()
    },
    flush(): string[] {
      pendingCR = false
      const rest = buffer
      buffer = ''
      if (rest === '') return []
      const data = parseBlock(rest)
      return data === null ? [] : [data]
    },
  }
}

export function createAbortError(): Error {
  if (typeof DOMException === 'function') return new DOMException('Aborted', 'AbortError')
  const err = new Error('Aborted')
  err.name = 'AbortError'
  return err
}

export function isAbortError(err: unknown): boolean {
  if (typeof DOMException === 'function' && err instanceof DOMException) {
    return err.name === 'AbortError'
  }
  return err instanceof Error && err.name === 'AbortError'
}

export class SseIdleTimeoutError extends Error {
  constructor() {
    super('SSE stream idle timeout')
    this.name = 'SseIdleTimeoutError'
  }
}

export class SseMissingTerminalError extends Error {
  constructor() {
    super('SSE stream ended before terminal frame')
    this.name = 'SseMissingTerminalError'
  }
}

export interface ReadSseStreamOptions {
  idleMs?: number
  isTerminal?: (data: string) => boolean
  requireTerminal?: boolean
}

export async function readSseStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (data: string) => void,
  signal?: AbortSignal,
  options?: ReadSseStreamOptions,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  const framer = createSseEventFramer()
  const idleMs = options?.idleMs ?? 0
  const isTerminal = options?.isTerminal
  const requireTerminal = options?.requireTerminal === true && isTerminal !== undefined
  const idleTracking = Number.isFinite(idleMs) && idleMs > 0
  let idleDeadline = idleTracking ? Date.now() + idleMs : 0
  let sawTerminal = false
  let pendingReject: ((error: unknown) => void) | null = null

  const onAbort = (): void => {
    const reject = pendingReject
    pendingReject = null
    if (reject !== null) reject(createAbortError())
  }
  signal?.addEventListener('abort', onAbort)

  const deliver = (data: string): boolean => {
    onEvent(data)
    return isTerminal !== undefined && isTerminal(data)
  }

  function waitRead(): Promise<ReadableStreamReadResult<Uint8Array>> {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) {
        reject(createAbortError())
        return
      }
      let settled = false
      let timer: ReturnType<typeof setTimeout> | undefined
      const settle = (): void => {
        settled = true
        pendingReject = null
        if (timer !== undefined) clearTimeout(timer)
      }
      pendingReject = (error: unknown) => {
        if (settled) return
        settle()
        reject(error)
      }
      if (idleTracking) {
        timer = setTimeout(() => {
          if (settled) return
          settle()
          reject(new SseIdleTimeoutError())
        }, Math.max(idleDeadline - Date.now(), 0))
      }
      reader.read().then(
        (result) => {
          if (settled) return
          settle()
          resolve(result)
        },
        (error: unknown) => {
          if (settled) return
          settle()
          reject(error)
        },
      )
    })
  }

  try {
    for (;;) {
      if (signal?.aborted) throw createAbortError()
      const { done, value } = await waitRead()
      if (done) break
      if (signal?.aborted) throw createAbortError()
      if (value && value.byteLength > 0) {
        if (idleTracking) idleDeadline = Date.now() + idleMs
        const text = decoder.decode(value, { stream: true })
        if (text !== '') {
          for (const data of framer.push(text)) {
            if (deliver(data)) {
              sawTerminal = true
              break
            }
          }
          if (sawTerminal) break
        }
      }
    }
    if (!sawTerminal) {
      const tail = decoder.decode()
      if (tail !== '') {
        for (const data of framer.push(tail)) {
          if (deliver(data)) {
            sawTerminal = true
            break
          }
        }
      }
      if (!sawTerminal) {
        for (const data of framer.flush()) {
          if (deliver(data)) {
            sawTerminal = true
            break
          }
        }
      }
      if (requireTerminal && !sawTerminal) throw new SseMissingTerminalError()
    }
  } catch (err) {
    if (signal?.aborted) throw createAbortError()
    throw err
  } finally {
    pendingReject = null
    signal?.removeEventListener('abort', onAbort)
    void reader.cancel().catch(() => {})
    try {
      reader.releaseLock()
    } catch {
    }
  }
}
