<script setup lang="ts">
import { computed } from 'vue'
import type { StatusTone } from '../lib/ui'

const props = withDefaults(
  defineProps<{
    tone?: StatusTone
    label: string
    dot?: boolean
  }>(),
  { tone: 'neutral', dot: false },
)

const toneMap: Record<StatusTone, { chip: string; dot: string }> = {
  neutral: { chip: 'bg-ink/[0.06] text-ink-soft', dot: 'bg-ink-soft' },
  brand: { chip: 'bg-brand/10 text-brand', dot: 'bg-brand' },
  success: { chip: 'bg-success/10 text-success', dot: 'bg-success' },
  warn: { chip: 'bg-warn/10 text-warn', dot: 'bg-warn' },
  danger: { chip: 'bg-danger/10 text-danger', dot: 'bg-danger' },
}

const toneCls = computed(() => toneMap[props.tone].chip)
const dotCls = computed(() => toneMap[props.tone].dot)
</script>

<template>
  <span class="chip" :class="toneCls">
    <span v-if="dot" class="h-1.5 w-1.5 rounded-full" :class="dotCls" aria-hidden="true" />
    {{ label }}
  </span>
</template>
