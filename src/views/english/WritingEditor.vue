<script setup lang="ts">
import { useId } from 'vue'
import { ImagePlus } from 'lucide-vue-next'
import OcrInput from '@/components/OcrInput.vue'
import DictateButton from '@/components/audio/DictateButton.vue'
import { appendTranscript } from '@/lib/voice'

const props = defineProps<{
  label: string
  rows: number
  placeholder?: string
  disabled?: boolean
  ocrOpen: boolean
  targetKey: string
}>()
const emit = defineEmits<{ toggleOcr: [] }>()
const text = defineModel<string>({ required: true })
const id = useId()

function addRecognized(value: string) {
  if (props.disabled || !props.ocrOpen || !value.trim()) return
  text.value = [text.value.trimEnd(), value.trim()].filter(Boolean).join('\n\n')
}
</script>

<template>
  <div class="min-w-0 space-y-2">
    <label :for="id" class="label mb-0 break-words text-sm leading-6">{{ label }}</label>
    <textarea
      :id="id"
      v-model="text"
      :rows="rows"
      :placeholder="placeholder"
      :disabled="disabled"
      class="input block resize-y text-base disabled:opacity-60"
    />
    <div class="flex flex-wrap items-center gap-2">
      <button
        type="button"
        class="btn-ghost px-3 text-xs"
        :disabled="disabled"
        :aria-expanded="ocrOpen"
        :aria-controls="ocrOpen ? `${id}-ocr` : undefined"
        :aria-label="`${ocrOpen ? '收起图片识别' : '图片转文字'} · ${label}`"
        @click="emit('toggleOcr')"
      >
        <ImagePlus class="h-4 w-4" aria-hidden="true" />
        {{ ocrOpen ? '收起图片识别' : '图片转文字' }}
      </button>
      <DictateButton v-if="!disabled" @transcript="text = appendTranscript(text, $event)" />
    </div>
    <OcrInput
      v-if="ocrOpen"
      :id="`${id}-ocr`"
      :key="targetKey"
      :disabled="disabled"
      @recognized="addRecognized"
    />
  </div>
</template>
