<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { ChatInputStatus } from '../lib/ui'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    status?: ChatInputStatus
    maxLength?: number
    attachable?: boolean
    attachLabel?: string
    sendLabel?: string
    stopLabel?: string
    maxHeight?: number
  }>(),
  {
    placeholder: '输入消息…',
    status: 'idle',
    attachable: false,
    attachLabel: '添加附件',
    sendLabel: '发送',
    stopLabel: '停止生成',
    maxHeight: 160,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
  send: []
  stop: []
  attach: []
}>()

const textareaRef = ref<HTMLTextAreaElement | null>(null)

const disabled = computed(() => props.status === 'disabled')
const streaming = computed(() => props.status === 'streaming')
const pending = computed(() => props.status === 'pending')
const overLimit = computed(
  () => props.maxLength !== undefined && props.modelValue.length > props.maxLength,
)
const canSend = computed(
  () =>
    !disabled.value &&
    !streaming.value &&
    !pending.value &&
    !overLimit.value &&
    props.modelValue.trim().length > 0,
)

function autoGrow() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, props.maxHeight)}px`
}

watch(
  () => props.modelValue,
  () => nextTick(autoGrow),
)
onMounted(autoGrow)

function onInput(e: Event) {
  emit('update:modelValue', (e.target as HTMLTextAreaElement).value)
}

function trySend() {
  if (canSend.value) emit('send')
}

function onKeydown(e: KeyboardEvent) {
  if (e.key !== 'Enter') return
  if (e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return
  if (e.isComposing || e.keyCode === 229) return
  e.preventDefault()
  trySend()
}

function focus() {
  textareaRef.value?.focus()
}

defineExpose({ focus })
</script>

<template>
  <form class="card overflow-hidden" aria-label="聊天输入" @submit.prevent="trySend">
    <div v-if="$slots.attachment" class="border-b border-line px-3.5 pt-3">
      <slot name="attachment" />
    </div>

    <div class="flex items-end gap-2 p-2.5">
      <button
        v-if="attachable"
        type="button"
        class="relative grid h-10 w-10 shrink-0 place-items-center rounded-lg text-ink-faint transition-colors before:absolute before:-inset-1 before:rounded-lg before:content-[''] hover:bg-ink/[0.04] hover:text-ink disabled:pointer-events-none disabled:opacity-40"
        :disabled="disabled || streaming || pending"
        :aria-label="attachLabel"
        @click="emit('attach')"
      >
        <slot name="attach-icon">＋</slot>
      </button>

      <slot name="leading" />

      <textarea
        ref="textareaRef"
        :value="modelValue"
        :placeholder="placeholder"
        :maxlength="maxLength"
        :disabled="disabled"
        rows="1"
        :style="{ maxHeight: `${maxHeight}px` }"
        class="min-h-10 flex-1 resize-none overflow-y-auto bg-transparent py-2.5 text-sm leading-6 text-ink outline-hidden placeholder:text-ink-faint disabled:opacity-60"
        aria-label="消息输入"
        @input="onInput"
        @keydown="onKeydown"
      />

      <button
        v-if="streaming || pending"
        type="button"
        class="btn-soft relative h-10 shrink-0 before:absolute before:-inset-1 before:rounded-lg before:content-['']"
        :aria-label="stopLabel"
        @click="emit('stop')"
      >
        <slot name="stop-icon">停止</slot>
      </button>
      <button
        v-else
        type="submit"
        class="btn-ink relative h-10 shrink-0 before:absolute before:-inset-1 before:rounded-lg before:content-['']"
        :disabled="!canSend"
        :aria-label="sendLabel"
      >
        <slot name="send-icon">{{ pending ? '发送中…' : '发送' }}</slot>
      </button>
    </div>

    <div v-if="$slots.footer || maxLength !== undefined" class="border-t border-line px-3.5 py-1.5">
      <slot name="footer" :length="modelValue.length" :max="maxLength" :over="overLimit">
        <span
          class="block text-right tabular-nums text-2xs"
          :class="overLimit ? 'font-medium text-danger' : 'text-ink-faint'"
        >{{ modelValue.length }} / {{ maxLength }}</span>
      </slot>
    </div>
  </form>
</template>
