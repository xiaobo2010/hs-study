<script setup lang="ts">
import { computed } from 'vue'
import { Loader2, Mic, MicOff, Square, X } from 'lucide-vue-next'
import { micSupported, useDictation } from '@/lib/voice'
import { useMock } from '@/lib/mode'

const props = withDefaults(
  defineProps<{
    hint?: string
  }>(),
  { hint: '' },
)

const emit = defineEmits<{ transcript: [text: string] }>()

const visible = computed(() => micSupported && !useMock)

const dictation = useDictation({
  onTranscript: (text) => {
    emit('transcript', text)
  },
})

const timerText = computed(() => {
  const totalSeconds = Math.floor(dictation.elapsedMs.value / 1000)
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${minutes}:${String(seconds).padStart(2, '0')}`
})

const canRetry = computed(
  () => dictation.state.value === 'idle' && dictation.error.value !== '' && dictation.retryable.value,
)
</script>

<template>
  <div v-if="visible" class="flex min-w-0 flex-wrap items-center gap-1.5">
    <template v-if="dictation.state.value === 'recording'">
      <span
        class="flex items-center gap-1.5 rounded-lg border border-danger/40 bg-danger/[0.04] px-3 text-xs tabular-nums text-danger"
        aria-live="polite"
      >
        <span class="h-2 w-2 animate-pulse rounded-full bg-danger" aria-hidden="true" />
        {{ timerText }}
      </span>
      <button
        type="button"
        class="btn-soft h-8 px-3"
        aria-label="停止录音并转写"
        @click="dictation.stop()"
      >
        <Square class="h-3.5 w-3.5" aria-hidden="true" />
        停止转写
      </button>
      <button
        type="button"
        class="btn-ghost h-8 px-3"
        aria-label="取消录音，不上传音频"
        @click="dictation.cancel()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
        取消
      </button>
    </template>

    <template v-else-if="dictation.state.value === 'processing'">
      <span
        class="flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-xs text-ink-soft"
        aria-live="polite"
      >
        <Loader2 class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        正在上传转写…
      </span>
    </template>

    <template v-else>
      <button
        type="button"
        class="grid h-10 w-10 shrink-0 place-items-center rounded-lg border transition-colors disabled:pointer-events-none disabled:opacity-40"
        :class="
          dictation.permissionDenied.value
            ? 'border-danger/40 bg-surface text-danger'
            : 'border-line bg-surface text-ink-soft hover:bg-ink/[0.04] hover:text-ink'
        "
        :aria-label="dictation.permissionDenied.value ? '麦克风权限被拒绝，点击重试' : '录音转文字，填入输入框'"
        :title="dictation.permissionDenied.value ? '点击重新请求麦克风权限' : '录音转文字'"
        @click="dictation.start()"
      >
        <MicOff v-if="dictation.permissionDenied.value" class="h-5 w-5" aria-hidden="true" />
        <Mic v-else class="h-5 w-5" aria-hidden="true" />
      </button>
      <span
        v-if="dictation.state.value === 'requesting'"
        class="flex items-center gap-1.5 text-2xs text-ink-faint"
        aria-live="polite"
      >
        <Loader2 class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        正在请求麦克风…
      </span>
      <span
        v-else-if="dictation.error.value"
        class="min-w-0 text-2xs leading-5 text-danger"
        aria-live="polite"
      >
        {{ dictation.error.value }}
        <button
          v-if="canRetry"
          type="button"
          class="ml-1 underline underline-offset-2 hover:text-danger/80"
          @click="dictation.retry()"
        >重试</button>
      </span>
      <span v-else-if="hint" class="min-w-0 text-2xs leading-5 text-ink-faint">{{ hint }}</span>
    </template>
  </div>
</template>
