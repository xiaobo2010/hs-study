<script setup lang="ts">
import { computed } from 'vue'
import type { FeedbackKind } from '../lib/ui'

const props = defineProps<{
  kind: FeedbackKind
  anchor?: string
  note: string
}>()

const meta: Record<FeedbackKind, { border: string; bg: string; text: string; label: string }> = {
  issue: { border: 'border-danger', bg: 'bg-danger/[0.05]', text: 'text-danger', label: '问题' },
  highlight: { border: 'border-success', bg: 'bg-success/[0.05]', text: 'text-success', label: '亮点' },
  suggestion: { border: 'border-warn', bg: 'bg-warn/[0.05]', text: 'text-warn', label: '建议' },
}

const m = computed(() => meta[props.kind])
</script>

<template>
  <div class="rounded-lg border-l-2 py-2 pl-3.5 pr-3.5" :class="[m.border, m.bg]">
    <span class="text-xs font-medium" :class="m.text">{{ m.label }}</span>
    <span v-if="anchor" class="ml-1.5 text-xs text-ink-faint">「{{ anchor }}」</span>
    <p class="mt-1 text-sm leading-7 text-ink-soft">{{ note }}</p>
  </div>
</template>
