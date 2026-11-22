<script setup lang="ts">
import { onBeforeUnmount, ref, useId } from 'vue'
import { ArrowDown, X } from 'lucide-vue-next'
import OcrInput from '@/components/OcrInput.vue'

const props = defineProps<{
  conversationId: string | null
  sessionVersion: number
  modelValue: string
  disabled?: boolean
}>()
const emit = defineEmits<{
  'update:modelValue': [text: string, conversationId: string | null, sessionVersion: number]
  insert: [conversationId: string | null, sessionVersion: number]
  close: []
}>()
const reviewId = useId()
const scopeId = props.conversationId
const scopeVersion = props.sessionVersion
const showReview = ref(!!props.modelValue)
let disposed = false

function recognized(text: string) {
  if (disposed || props.disabled) return
  showReview.value = true
  emit('update:modelValue', [props.modelValue.trimEnd(), text.trim()].filter(Boolean).join('\n\n'), scopeId, scopeVersion)
}

function insertReview() {
  showReview.value = false
  emit('insert', scopeId, scopeVersion)
}

onBeforeUnmount(() => { disposed = true })
</script>

<template>
  <section class="min-w-0 max-h-[min(42dvh,24rem)] overflow-y-auto overscroll-contain" aria-label="图片识别与校对">
    <div v-if="modelValue" class="mb-2 flex items-center justify-between gap-3 border-t border-line pt-3">
      <h2 class="font-display text-base font-medium leading-7 text-ink">图片转文字</h2>
      <button type="button" class="btn-ghost h-10 w-10 shrink-0 p-0" :disabled="disabled" aria-label="清空识别校对文字" @click="emit('update:modelValue', '', scopeId, scopeVersion); showReview = false">
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
    <div v-if="modelValue" class="mb-3 space-y-2">
      <label :for="reviewId" class="block text-sm font-medium text-ink">核对识别文字</label>
      <textarea
        :id="reviewId"
        :value="modelValue"
        rows="2"
        :disabled="disabled"
        class="w-full resize-y rounded-lg border border-line bg-paper px-3 py-2 text-sm leading-7 text-ink outline-none focus-visible:border-ink-soft focus-visible:ring-1 focus-visible:ring-ink-soft"
        @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value, scopeId, scopeVersion)"
      />
      <div class="flex flex-wrap items-center justify-between gap-2">
        <p class="text-xs leading-5 text-ink-soft">加入草稿后再发送</p>
        <button type="button" class="btn-soft h-11 shrink-0 text-xs" :disabled="disabled || !modelValue.trim()" @click="insertReview">
          <ArrowDown class="h-3.5 w-3.5" aria-hidden="true" />加入草稿
        </button>
      </div>
    </div>
    <OcrInput :disabled="disabled" :target-key="`${conversationId}:${sessionVersion}`" @recognized="recognized" />
    <p v-if="!modelValue" class="mt-1 text-xs leading-5 text-ink-soft">识别后先校对，再加入上方草稿。</p>
  </section>
</template>
