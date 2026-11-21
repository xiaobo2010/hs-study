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

export async function readSseStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (data: string) => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  const framer = createSseEventFramer()
  try {
    for (;;) {
      if (signal?.aborted) throw createAbortError()
      const { done, value } = await reader.read()
      if (done) break
      if (signal?.aborted) throw createAbortError()
      if (value && value.byteLength > 0) {
        const text = decoder.decode(value, { stream: true })
        if (text !== '') {
          for (const data of framer.push(text)) onEvent(data)
        }
      }
    }
    const tail = decoder.decode()
    if (tail !== '') {
      for (const data of framer.push(tail)) onEvent(data)
    }
    for (const data of framer.flush()) onEvent(data)
  } catch (err) {
    void reader.cancel().catch(() => {})
    if (signal?.aborted) throw createAbortError()
    throw err
  } finally {
    reader.releaseLock()
  }
}
