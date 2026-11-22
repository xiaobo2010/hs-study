import { onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import { defaultTtsVoice, type TtsVoice } from '@/api/voice'

export type VoiceLanguage = 'zh' | 'en'
type VoicePreferences = Record<VoiceLanguage, TtsVoice>

export const VOICE_PREFERENCE_STORAGE_KEY = 'hs-study-voice-preferences'
export const voiceOptions: Record<VoiceLanguage, ReadonlyArray<{ value: TtsVoice; label: string }>> = {
  zh: [
    { value: 'zh-CN-XiaoxiaoNeural', label: '晓晓 · 普通话女声' },
    { value: 'zh-CN-YunxiNeural', label: '云希 · 普通话男声' },
  ],
  en: [
    { value: 'en-US-AriaNeural', label: 'Aria · 美式英语女声' },
    { value: 'en-US-GuyNeural', label: 'Guy · 美式英语男声' },
  ],
}

function isVoiceForLanguage(lang: VoiceLanguage, value: unknown): value is TtsVoice {
  return voiceOptions[lang].some((option) => option.value === value)
}

function readPreferences(): VoicePreferences {
  const defaults: VoicePreferences = { zh: defaultTtsVoice('zh'), en: defaultTtsVoice('en') }
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(VOICE_PREFERENCE_STORAGE_KEY) ?? 'null')
    if (typeof raw !== 'object' || raw === null) return defaults
    const stored = raw as Record<string, unknown>
    return {
      zh: isVoiceForLanguage('zh', stored.zh) ? stored.zh : defaults.zh,
      en: isVoiceForLanguage('en', stored.en) ? stored.en : defaults.en,
    }
  } catch {
    return defaults
  }
}

export function preferredTtsVoice(lang: VoiceLanguage): TtsVoice {
  return readPreferences()[lang]
}

export const useVoicePreferenceStore = defineStore('voicePreference', () => {
  const preferences = ref(readPreferences())
  const storageError = ref('')
  const saved = ref(false)

  function setVoice(lang: VoiceLanguage, voice: TtsVoice) {
    if (!isVoiceForLanguage(lang, voice)) return
    preferences.value = { ...readPreferences(), [lang]: voice }
    storageError.value = ''
    saved.value = false
    try {
      window.localStorage.setItem(VOICE_PREFERENCE_STORAGE_KEY, JSON.stringify(preferences.value))
      saved.value = true
    } catch {
      storageError.value = '浏览器未能保存音色，请允许此站点使用本地存储后重试。'
    }
  }

  function syncPreferences(event: StorageEvent) {
    if (event.key === VOICE_PREFERENCE_STORAGE_KEY || event.key === null) {
      preferences.value = readPreferences()
      saved.value = false
    }
  }

  window.addEventListener('storage', syncPreferences)
  onScopeDispose(() => window.removeEventListener('storage', syncPreferences))

  return { preferences, storageError, saved, setVoice }
})
