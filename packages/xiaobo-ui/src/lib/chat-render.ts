import { renderChatMarkdown } from './markdown'

export const CHAT_STREAM_RENDER_INTERVAL = 60

const STREAM_CARET = '<span class="stream-caret" aria-hidden="true"></span>'

export function renderChatBody(text: string, streaming: boolean): string {
  if (text === '') return ''
  const html = renderChatMarkdown(text)
  if (!streaming) return html
  return html.endsWith('</p>')
    ? `${html.slice(0, -4)}${STREAM_CARET}</p>`
    : html + STREAM_CARET
}

export interface ThrottledRunner {
  schedule: () => void
  flush: () => void
  cancel: () => void
}

export function createThrottledRunner(
  run: () => void,
  interval = CHAT_STREAM_RENDER_INTERVAL,
): ThrottledRunner {
  let timer: ReturnType<typeof setTimeout> | null = null
  let lastRun = 0

  const invoke = () => {
    lastRun = Date.now()
    run()
  }

  return {
    schedule() {
      if (timer !== null) return
      const wait = interval - (Date.now() - lastRun)
      if (wait <= 0) {
        invoke()
        return
      }
      timer = setTimeout(() => {
        timer = null
        invoke()
      }, wait)
    },
    flush() {
      if (timer !== null) {
        clearTimeout(timer)
        timer = null
      }
      invoke()
    },
    cancel() {
      if (timer !== null) {
        clearTimeout(timer)
        timer = null
      }
    },
  }
}
