<script setup lang="ts">
import { useId } from 'vue'
import OcrInput from '@/components/OcrInput.vue'
import DictateButton from '@/components/audio/DictateButton.vue'
import { appendTranscript } from '@/lib/voice'

const props = defineProps<{
  label: string
  rows: number
  placeholder?: string
  disabled?: boolean
  targetKey: string
}>()
const text = defineModel<string>({ required: true })
const id = useId()

function addRecognized(value: string) {
  if (props.disabled || !value.trim()) return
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
    <OcrInput
      :id="`${id}-ocr`"
      :target-key="targetKey"
      :disabled="disabled"
      @recognized="addRecognized"
    />
    <DictateButton v-if="!disabled" @transcript="text = appendTranscript(text, $event)" />
  </div>
</template>
