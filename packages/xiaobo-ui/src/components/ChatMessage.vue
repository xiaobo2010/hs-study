<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import MessageAnchor from './MessageAnchor.vue'
import { createThrottledRunner, renderChatBody } from '../lib/chat-render'
import type { ChatRole, ChatStatus, MessageAnchorItem } from '../lib/ui'

const props = withDefaults(
  defineProps<{
    role: ChatRole
    text?: string
    status?: ChatStatus
    anchors?: MessageAnchorItem[]
    errorCode?: string
    errorText?: string
    time?: string
    avatarText?: string
    showAiBadge?: boolean
  }>(),
  { text: '', status: 'done', avatarText: undefined, showAiBadge: undefined },
)

const avatar = computed(
  () => props.avatarText ?? (props.role === 'assistant' ? 'AI' : '我'),
)

const badge = computed(() => props.showAiBadge ?? props.role === 'assistant')

// 受限 Markdown 渲染：全文先 escape，无 HTML 直通、无链接可点化（见 lib/markdown.ts）
const renderedText = ref(
  props.role === 'user' ? '' : renderChatBody(props.text, props.status === 'streaming'),
)

const renderer = createThrottledRunner(() => {
  renderedText.value = renderChatBody(props.text, props.status === 'streaming')
})

watch(
  () => [props.text, props.status, props.role] as const,
  () => {
    if (props.role === 'user') {
      renderer.cancel()
      return
    }
    if (props.status !== 'streaming') {
      renderer.flush()
      return
    }
    renderer.schedule()
  },
)

onBeforeUnmount(() => renderer.cancel())
</script>

<template>
  <div v-if="role === 'user'" class="flex flex-col items-end">
    <div class="max-w-[85%] rounded-2xl rounded-br-md bg-sand/70 px-4 py-3">
      <p class="whitespace-pre-wrap break-words text-sm leading-7 text-ink">{{ text }}</p>
      <slot />
    </div>
    <div v-if="time || $slots.actions" class="mt-1 flex items-center gap-2">
      <span v-if="time" class="text-2xs text-ink-faint">{{ time }}</span>
      <slot name="actions" />
    </div>
  </div>

  <div v-else class="flex min-w-0 gap-2 sm:gap-3">
    <span
      class="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brand/10 text-[13px] font-medium text-brand"
      aria-hidden="true"
    >{{ avatar }}</span>
    <div class="min-w-0 flex-1">
      <MessageAnchor
        v-for="(a, i) in anchors"
        :key="i"
        class="mb-2 block"
        :quote="a.quote"
        :label="a.label"
      />

      <div v-if="text" class="break-words text-sm leading-7 text-ink" v-html="renderedText"></div>
      <slot />

      <p v-if="status === 'aborted'" class="mt-1 text-2xs text-ink-faint">
        生成已中断，上方内容可能不完整。
      </p>

      <div
        v-if="status === 'error'"
        class="mt-2 rounded-lg border-l-2 border-danger bg-danger/[0.05] px-3.5 py-2"
        role="alert"
      >
        <p class="text-xs text-danger">{{ errorText || '生成失败，请重试。' }}</p>
        <p v-if="errorCode" class="mt-0.5 font-mono text-2xs text-ink-faint">{{ errorCode }}</p>
      </div>

      <div class="mt-1.5 flex flex-wrap items-center gap-2 text-2xs text-ink-faint">
        <span v-if="badge">AI 生成内容，仅供参考</span>
        <span v-if="time">{{ time }}</span>
      </div>

      <div v-if="$slots.actions" class="mt-2 flex flex-wrap gap-1.5">
        <slot name="actions" />
      </div>
    </div>
  </div>
</template>
