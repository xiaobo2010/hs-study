import { createAbortError } from '../lib/sse'
import type { CoachChatMessage, CoachContext, CoachStreamOptions } from '../types/coach'

const SUBJECT_LABELS: Record<CoachContext['subject'], string> = {
  brand: '综合',
  chinese: '语文',
  math: '数学',
  english: '英语',
}

const MOCK_NOTE =
  '【演示模式 · 本地模拟流】以下是前端内置的演示数据，用于展示分步引导的交互效果：不调用真实 AI 服务，也不代表对题目的任何真实识别或批改。'

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(createAbortError())
      return
    }
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    const onAbort = () => {
      clearTimeout(timer)
      reject(createAbortError())
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}

function lastUserText(messages: CoachChatMessage[]): string {
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i]
    if (message.role === 'user') return message.content.trim()
  }
  return ''
}

function summarize(text: string): string {
  const compact = text.replace(/\s+/g, ' ')
  return compact.length > 40 ? `${compact.slice(0, 40)}…` : compact
}

function buildReply(options: CoachStreamOptions): string {
  const context = options.context ?? null
  const question = summarize(lastUserText(options.messages))
  const subject = context ? SUBJECT_LABELS[context.subject] : '综合'
  const scene = context ? `本次情境：${subject} · ${context.title}` : '本次情境：自由提问'
  const lines = [
    MOCK_NOTE,
    '',
    scene,
    question !== '' ? `你的问题：「${question}」` : '你还没有描述具体问题。',
    '',
    '先不急着看答案，我们分四步走：',
    '',
    '第 1 步 · 复述问题',
    '用一句话说清：已知条件是什么？要求的目标是什么？把两者分开写下来。',
    '',
    '第 2 步 · 定位关键障碍',
    '想一想：这道题最“卡”的一步在哪里？是概念没吃透、条件没用上，还是方法没选对？',
    '',
    '第 3 步 · 做最小的一步尝试',
    '只推进一小步（列一个式子、写一个定义、翻一个公式），不用做完整。',
    '',
    '第 4 步 · 对照与追问',
    '把你的第 1 步结果发上来，我会对照标准思路指出偏差，再针对你的卡点继续追问。',
    '',
    '现在开始第 1 步：把已知和目标分别写出来。',
  ]
  return lines.join('\n')
}

function chunkReply(reply: string): string[] {
  const chunks: string[] = []
  const size = 12
  for (let i = 0; i < reply.length; i += size) {
    chunks.push(reply.slice(i, i + size))
  }
  return chunks
}

export async function streamMockCoachChat(options: CoachStreamOptions): Promise<void> {
  const signal = options.signal ?? new AbortController().signal
  const chunks = chunkReply(buildReply(options))
  await sleep(350, signal)
  for (const chunk of chunks) {
    await sleep(45, signal)
    options.onDelta(chunk)
  }
}
