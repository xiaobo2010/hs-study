<script setup lang="ts">
import { computed, watch } from 'vue'
import { Loader2, Pause, Play, Square, Volume2 } from 'lucide-vue-next'
import type { TtsVoice } from '@/api/voice'
import { browserTtsSupported, useTtsPlayer, type TtsPlayInput } from '@/lib/voice'
import { useMock } from '@/lib/mode'

const props = withDefaults(
  defineProps<{
    text: string
    lang?: 'zh' | 'en'
    voice?: TtsVoice
    label?: string
    accent?: 'english' | 'brand' | 'chinese' | 'math'
  }>(),
  { label: '朗读', accent: 'english' },
)

const emit = defineEmits<{ error: [message: string] }>()

const player = useTtsPlayer()

watch(
  () => [props.text, props.lang, props.voice],
  () => player.stop(),
)

watch(
  () => [player.status.value, player.error.value] as const,
  ([status, message]) => {
    emit('error', status === 'error' ? message : '')
  },
  { immediate: true },
)

const accentText = computed(() => {
  const map: Record<string, string> = {
    english: 'text-english',
    brand: 'text-brand',
    chinese: 'text-chinese',
    math: 'text-math',
  }
  return map[props.accent] ?? map.english
})

const accentBorder = computed(() => {
  const map: Record<string, string> = {
    english: 'border-english/40',
    brand: 'border-brand/40',
    chinese: 'border-chinese/40',
    math: 'border-math/40',
  }
  return map[props.accent] ?? map.english
})

const overLimit = computed(() => props.text.trim().length > 1000)

const disabled = computed(() => {
  if (player.status.value === 'loading') return false
  if (props.text.trim().length === 0) return true
  return useMock && !browserTtsSupported
})

const mainTitle = computed(() => {
  if (overLimit.value) return '文本超过 1000 字，暂不支持整段朗读'
  if (useMock && !browserTtsSupported) return '当前浏览器不支持语音朗读'
  if (player.status.value === 'playing') {
    return player.mode.value === 'audio' ? '暂停朗读' : '停止朗读'
  }
  if (player.status.value === 'paused') return '继续朗读'
  if (player.status.value === 'loading') return '正在准备朗读'
  if (player.status.value === 'error') return '重试朗读'
  return props.label
})

const mainIcon = computed(() => {
  if (player.status.value === 'loading') return Loader2
  if (player.status.value === 'playing') return player.mode.value === 'audio' ? Pause : Square
  if (player.status.value === 'paused') return Play
  return Volume2
})

const showStop = computed(() => player.status.value === 'playing' || player.status.value === 'paused')

function onMainClick() {
  const input: TtsPlayInput = { text: props.text, lang: props.lang, voice: props.voice }
  player.playOrToggle(input)
}

function onStopClick() {
  player.stop()
}

function speakBrowser() {
  const input: TtsPlayInput = { text: props.text, lang: props.lang, voice: props.voice }
  player.speakBrowser(input)
}

defineExpose({ speakBrowser })
</script>

<template>
  <div class="flex items-center gap-1.5">
    <button
      v-if="showStop"
      type="button"
      class="grid h-10 w-10 place-items-center rounded-lg border border-line bg-surface text-ink-soft transition-colors hover:bg-ink/[0.04] hover:text-ink disabled:pointer-events-none disabled:opacity-40"
      :aria-label="'停止朗读'"
      title="停止朗读"
      @click="onStopClick"
    >
      <Square class="h-4 w-4" aria-hidden="true" />
    </button>
    <button
      type="button"
      class="grid h-10 w-10 place-items-center rounded-lg border transition-colors disabled:pointer-events-none disabled:opacity-40"
      :class="
        player.status.value === 'playing' || player.status.value === 'paused'
          ? `${accentBorder} bg-surface ${accentText}`
          : 'border-line bg-surface text-ink-soft hover:bg-ink/[0.04] hover:text-ink'
      "
      :disabled="disabled"
      :aria-label="mainTitle"
      :title="mainTitle"
      @click="onMainClick"
    >
      <component
        :is="mainIcon"
        class="h-5 w-5"
        :class="player.status.value === 'loading' ? 'animate-spin' : ''"
        aria-hidden="true"
      />
    </button>
  </div>
</template>
