import { onBeforeUnmount, ref } from 'vue'
import { ApiError } from '@/api/client'
import { requestTts, transcribeAudio, TTS_TEXT_LIMIT, type TtsVoice } from '@/api/voice'
import { useMock } from '@/lib/mode'
import { preferredTtsVoice } from '@/stores/voicePreference'
import { encodeWav16kMono, STT_MAX_SECONDS, STT_MIN_SECONDS } from './wav'

export const browserTtsSupported =
  typeof window !== 'undefined' && 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window

export const micSupported =
  typeof window !== 'undefined' &&
  !!navigator.mediaDevices &&
  typeof navigator.mediaDevices.getUserMedia === 'function' &&
  typeof window.AudioContext === 'function'

export function detectTtsLang(text: string): 'zh' | 'en' {
  return /[\u4e00-\u9fff]/.test(text) ? 'zh' : 'en'
}

export type TtsStatus = 'idle' | 'loading' | 'playing' | 'paused' | 'error'

const TTS_CACHE_LIMIT = 20

type StopActivePlayback = (() => void) | null
let stopActivePlayback: StopActivePlayback = null

export function stopActiveTtsPlayback() {
  if (!stopActivePlayback) return
  const stopIt = stopActivePlayback
  stopActivePlayback = null
  stopIt()
}

export interface TtsPlayInput {
  text: string
  lang?: 'zh' | 'en'
  voice?: TtsVoice
  rate?: '-20%' | '+0%' | '+20%'
}

export function resolveVoice(input: TtsPlayInput, text: string): { lang: 'zh' | 'en'; voice: TtsVoice } {
  const lang = input.lang ?? detectTtsLang(text)
  return { lang, voice: input.voice ?? preferredTtsVoice(lang) }
}

export function useTtsPlayer() {
  const status = ref<TtsStatus>('idle')
  const error = ref('')
  const mode = ref<'audio' | 'browser' | null>(null)

  let seq = 0
  let audio: HTMLAudioElement | null = null
  let objectUrl: string | null = null
  let currentKey = ''
  let ttsAbort: AbortController | null = null
  const cache = new Map<string, Blob>()

  function unregisterSelf() {
    if (stopActivePlayback === externalStop) stopActivePlayback = null
  }

  function externalStop() {
    stop()
  }

  function releaseAudio() {
    if (audio) {
      audio.onended = null
      audio.onerror = null
      audio.pause()
      audio.removeAttribute('src')
      audio.load()
      audio = null
    }
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl)
      objectUrl = null
    }
  }

  function stopOthers() {
    if (stopActivePlayback && stopActivePlayback !== externalStop) {
      const external = stopActivePlayback
      stopActivePlayback = null
      external()
    }
  }

  function abortPendingTts() {
    if (ttsAbort) {
      ttsAbort.abort()
      ttsAbort = null
    }
  }

  function stop() {
    seq++
    abortPendingTts()
    unregisterSelf()
    releaseAudio()
    if (browserTtsSupported) window.speechSynthesis.cancel()
    currentKey = ''
    mode.value = null
    status.value = 'idle'
  }

  function fail(message: string) {
    abortPendingTts()
    unregisterSelf()
    releaseAudio()
    currentKey = ''
    mode.value = null
    status.value = 'error'
    error.value = message
  }

  function rejectTooLong() {
    fail(`文本超过 ${TTS_TEXT_LIMIT} 字，暂不支持整段朗读，请分段后重试`)
  }

  function speakBrowser(text: string, lang: 'zh' | 'en', key = `browser:${lang}:${text}`) {
    if (!browserTtsSupported) {
      fail('当前浏览器不支持语音朗读')
      return
    }
    stopOthers()
    const mySeq = seq
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = lang === 'zh' ? 'zh-CN' : 'en-US'
    const markDone = () => {
      if (mySeq !== seq) return
      unregisterSelf()
      currentKey = ''
      mode.value = null
      status.value = 'idle'
    }
    utterance.onend = markDone
    utterance.onerror = markDone
    stopActivePlayback = externalStop
    currentKey = key
    mode.value = 'browser'
    error.value = ''
    status.value = 'playing'
    window.speechSynthesis.speak(utterance)
  }

  function playBlob(blob: Blob) {
    const mySeq = seq
    releaseAudio()
    objectUrl = URL.createObjectURL(blob)
    audio = new Audio(objectUrl)
    audio.onended = () => {
      if (mySeq !== seq) return
      unregisterSelf()
      releaseAudio()
      currentKey = ''
      mode.value = null
      status.value = 'idle'
    }
    audio.onerror = () => {
      if (mySeq !== seq) return
      fail('朗读音频播放失败，可改用浏览器朗读')
    }
    stopActivePlayback = externalStop
    mode.value = 'audio'
    error.value = ''
    status.value = 'playing'
    void audio
      .play()
      .then(() => {
        if (mySeq !== seq) return
      })
      .catch(() => {
        if (mySeq !== seq) return
        fail('浏览器阻止了音频播放，可改用浏览器朗读')
      })
  }

  async function startPlay(input: TtsPlayInput, text: string, voice: TtsVoice) {
    const rate = input.rate ?? '+0%'
    const key = `${voice}:${rate}:${text}`
    const mySeq = seq
    currentKey = key
    mode.value = null
    error.value = ''
    status.value = 'loading'
    stopActivePlayback = externalStop
    const cached = cache.get(key)
    if (cached) {
      cache.delete(key)
      cache.set(key, cached)
      playBlob(cached)
      return
    }
    const controller = new AbortController()
    ttsAbort = controller
    let blob: Blob
    try {
      blob = await requestTts({ text, voice, rate, signal: controller.signal })
    } catch (err) {
      if (mySeq !== seq) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      if (err instanceof ApiError && err.status === 429) {
        fail('朗读请求太频繁，请稍后再试')
      } else {
        fail(err instanceof ApiError ? err.message : '朗读服务暂时不可用，可改用浏览器朗读')
      }
      return
    }
    if (mySeq !== seq) return
    ttsAbort = null
    cache.set(key, blob)
    while (cache.size > TTS_CACHE_LIMIT) {
      const oldest = cache.keys().next().value
      if (oldest === undefined) break
      cache.delete(oldest)
    }
    playBlob(blob)
  }

  function playOrToggle(input: TtsPlayInput) {
    const text = input.text.trim()
    if (text.length === 0) return
    if (text.length > TTS_TEXT_LIMIT) {
      stopOthers()
      stop()
      rejectTooLong()
      return
    }
    const { lang, voice } = resolveVoice(input, text)
    const key = `${voice}:${input.rate ?? '+0%'}:${text}`
    if (useMock) {
      if (currentKey === key && status.value === 'playing') {
        stop()
        return
      }
      stop()
      speakBrowser(text, lang, key)
      return
    }
    if (key === currentKey) {
      if (status.value === 'loading') return
      if (status.value === 'playing') {
        if (mode.value === 'audio' && audio) {
          audio.pause()
          status.value = 'paused'
        } else {
          stop()
        }
        return
      }
      if (status.value === 'paused' && audio) {
        const mySeq = seq
        void audio
          .play()
          .then(() => {
            if (mySeq !== seq) return
            status.value = 'playing'
          })
          .catch(() => {
            if (mySeq !== seq) return
            fail('浏览器阻止了音频播放，可改用浏览器朗读')
          })
        return
      }
      if (status.value === 'error') {
        currentKey = ''
        stopOthers()
        void startPlay(input, text, voice)
        return
      }
      return
    }
    stopOthers()
    stop()
    void startPlay(input, text, voice)
  }

  onBeforeUnmount(stop)

  return {
    status,
    error,
    mode,
    playOrToggle,
    stop,
    speakBrowser(input: TtsPlayInput) {
      const text = input.text.trim()
      if (text.length === 0) return
      if (text.length > TTS_TEXT_LIMIT) {
        stopOthers()
        stop()
        rejectTooLong()
        return
      }
      stopOthers()
      stop()
      speakBrowser(text, resolveVoice(input, text).lang)
    },
  }
}

export type DictationState = 'idle' | 'requesting' | 'recording' | 'processing'

interface DictationOptions {
  onTranscript: (text: string) => void
}

export function useDictation(options: DictationOptions) {
  const state = ref<DictationState>('idle')
  const error = ref('')
  const permissionDenied = ref(false)
  const elapsedMs = ref(0)
  const retryable = ref(false)

  let seq = 0
  let audioCtx: AudioContext | null = null
  let stream: MediaStream | null = null
  let source: MediaStreamAudioSourceNode | null = null
  let processor: ScriptProcessorNode | null = null
  let muteGain: GainNode | null = null
  let chunks: Float32Array[] = []
  let chunkSamples = 0
  let startedAt = 0
  let timer: number | null = null
  let lastBlob: Blob | null = null
  let sttAbort: AbortController | null = null

  function abortPendingStt() {
    if (sttAbort) {
      sttAbort.abort()
      sttAbort = null
    }
  }

  function teardownCapture() {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
    if (processor) processor.onaudioprocess = null
    if (source) {
      source.disconnect()
      source = null
    }
    if (processor) {
      processor.disconnect()
      processor = null
    }
    if (muteGain) {
      muteGain.disconnect()
      muteGain = null
    }
    if (stream) {
      for (const track of stream.getTracks()) track.stop()
      stream = null
    }
    if (audioCtx) {
      const ctx = audioCtx
      audioCtx = null
      void ctx.close().catch(() => undefined)
    }
    chunks = []
    chunkSamples = 0
  }

  function permissionErrorMessage(err: unknown): string {
    const name = err instanceof DOMException ? err.name : ''
    if (name === 'NotAllowedError' || name === 'SecurityError') {
      return '浏览器已拒绝麦克风权限，可在地址栏权限设置中重新允许后再录'
    }
    if (name === 'NotFoundError' || name === 'OverconstrainedError') {
      return '未检测到可用的麦克风设备'
    }
    if (name === 'NotReadableError') {
      return '麦克风被其他程序占用，请关闭后重试'
    }
    return '无法访问麦克风，请检查设备后重试'
  }

  async function start() {
    if (state.value === 'requesting' || state.value === 'recording' || state.value === 'processing') return
    if (!micSupported) {
      error.value = '当前浏览器不支持录音'
      return
    }
    const mySeq = ++seq
    stopActiveTtsPlayback()
    abortPendingStt()
    lastBlob = null
    retryable.value = false
    error.value = ''
    state.value = 'requesting'
    let newStream: MediaStream
    try {
      newStream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (err) {
      if (mySeq !== seq) return
      state.value = 'idle'
      permissionDenied.value =
        err instanceof DOMException && (err.name === 'NotAllowedError' || err.name === 'SecurityError')
      error.value = permissionErrorMessage(err)
      return
    }
    if (mySeq !== seq) {
      for (const track of newStream.getTracks()) track.stop()
      return
    }
    stream = newStream
    try {
      const ctx = new AudioContext()
      audioCtx = ctx
      source = ctx.createMediaStreamSource(newStream)
      processor = ctx.createScriptProcessor(4096, 1, 1)
      muteGain = ctx.createGain()
      muteGain.gain.value = 0
      processor.onaudioprocess = (event: AudioProcessingEvent) => {
        const input = new Float32Array(event.inputBuffer.getChannelData(0))
        chunks.push(input)
        chunkSamples += input.length
      }
      source.connect(processor)
      processor.connect(muteGain)
      muteGain.connect(ctx.destination)
      if (ctx.state === 'suspended') await ctx.resume()
      if (mySeq !== seq) {
        teardownCapture()
        return
      }
    } catch {
      teardownCapture()
      if (mySeq !== seq) return
      state.value = 'idle'
      error.value = '录音启动失败，请重试'
      return
    }
    startedAt = performance.now()
    elapsedMs.value = 0
    timer = window.setInterval(() => {
      elapsedMs.value = performance.now() - startedAt
      if (elapsedMs.value >= STT_MAX_SECONDS * 1000) {
        stop()
        error.value = `录音已达 ${STT_MAX_SECONDS} 秒上限，已自动停止并转写`
      }
    }, 250)
    state.value = 'recording'
  }

  async function transcribe(blob: Blob) {
    const mySeq = seq
    lastBlob = blob
    retryable.value = true
    state.value = 'processing'
    error.value = ''
    const controller = new AbortController()
    sttAbort = controller
    try {
      const result = await transcribeAudio(blob, controller.signal)
      if (mySeq !== seq) return
      sttAbort = null
      state.value = 'idle'
      lastBlob = null
      retryable.value = false
      error.value = ''
      const text = result.text.trim()
      if (text === '') {
        error.value = '没有识别到语音内容，请靠近麦克风重试'
        return
      }
      options.onTranscript(text)
    } catch (err) {
      if (mySeq !== seq) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      state.value = 'idle'
      if (err instanceof ApiError && err.status === 429) {
        error.value = '转写请求太频繁，请稍后再试'
      } else {
        error.value = err instanceof ApiError ? err.message : '转写失败，请重试'
      }
    }
  }

  function stop() {
    if (state.value !== 'recording') return
    const durationMs = performance.now() - startedAt
    const samples = chunks
    const total = chunkSamples
    const rate = audioCtx?.sampleRate ?? 48000
    teardownCapture()
    if (durationMs < STT_MIN_SECONDS * 1000 || total === 0) {
      state.value = 'idle'
      error.value = '录音太短，请说完一句再停止'
      return
    }
    void transcribe(encodeWav16kMono(samples, total, rate))
  }

  function cancel() {
    if (state.value === 'idle') return
    seq++
    abortPendingStt()
    teardownCapture()
    lastBlob = null
    retryable.value = false
    permissionDenied.value = false
    state.value = 'idle'
    error.value = ''
  }

  function retry() {
    if (state.value !== 'idle' || !lastBlob) return
    void transcribe(lastBlob)
  }

  onBeforeUnmount(() => {
    seq++
    abortPendingStt()
    teardownCapture()
    lastBlob = null
    retryable.value = false
    state.value = 'idle'
  })

  return { state, error, permissionDenied, elapsedMs, retryable, start, stop, cancel, retry }
}

export function appendTranscript(current: string, text: string): string {
  const base = current.trimEnd()
  return base === '' ? text : `${base} ${text}`
}
