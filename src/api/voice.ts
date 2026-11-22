import { ApiError, parseApiError } from './client'

export type TtsVoice = 'zh-CN-XiaoxiaoNeural' | 'zh-CN-YunxiNeural' | 'en-US-AriaNeural' | 'en-US-GuyNeural'
export type TtsRate = '-20%' | '+0%' | '+20%'

const TTS_PATH = '/api/v1/voice/tts'
const STT_PATH = '/api/v1/voice/stt'

export const TTS_TEXT_LIMIT = 1000

export function defaultTtsVoice(lang: 'zh' | 'en'): TtsVoice {
  return lang === 'zh' ? 'zh-CN-XiaoxiaoNeural' : 'en-US-AriaNeural'
}

export interface TtsRequestInput {
  text: string
  voice?: TtsVoice
  rate?: TtsRate
  signal?: AbortSignal
}

export async function requestTts(input: TtsRequestInput): Promise<Blob> {
  const text = input.text.trim()
  if (text.length === 0) {
    throw new ApiError('bad_tts_text', '没有可朗读的文本', 0)
  }
  if (text.length > TTS_TEXT_LIMIT) {
    throw new ApiError(
      'tts_text_too_long',
      `文本超过 ${TTS_TEXT_LIMIT} 字，暂不支持整段朗读，请分段后重试`,
      0,
    )
  }
  const response = await fetch(TTS_PATH, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      ...(input.voice !== undefined ? { voice: input.voice } : {}),
      ...(input.rate !== undefined ? { rate: input.rate } : {}),
    }),
    ...(input.signal ? { signal: input.signal } : {}),
  })
  if (!response.ok) throw await parseApiError(response)
  const blob = await response.blob()
  if (!blob.type.startsWith('audio/')) {
    throw new ApiError('bad_tts_audio', '语音服务返回了异常内容，请稍后重试', 0)
  }
  return blob
}

export interface SttResult {
  text: string
  model: string
  requestId?: string
}

export async function transcribeAudio(file: Blob, signal?: AbortSignal): Promise<SttResult> {
  const form = new FormData()
  form.append('file', file, 'recording.wav')
  const response = await fetch(STT_PATH, {
    method: 'POST',
    credentials: 'include',
    body: form,
    ...(signal ? { signal } : {}),
  })
  if (!response.ok) throw await parseApiError(response)
  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new ApiError('bad_stt_response', '转写服务返回异常，请稍后重试', 0)
  }
  if (typeof body !== 'object' || body === null || typeof (body as SttResult).text !== 'string') {
    throw new ApiError('bad_stt_response', '转写服务返回异常，请稍后重试', 0)
  }
  return body as SttResult
}
