<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    used: number
    limit: number
    showLabel?: boolean
  }>(),
  { showLabel: true },
)

const unlimited = computed(() => props.limit <= 0)
const over = computed(() => !unlimited.value && props.used > props.limit)
const ratio = computed(() => (unlimited.value ? 0 : props.used / props.limit))

const barWidth = computed(() => {
  if (unlimited.value) return 10
  if (!Number.isFinite(props.used) || !Number.isFinite(props.limit) || props.limit === 0) return 0
  const raw = (props.used / props.limit) * 100
  if (!Number.isFinite(raw)) return 0
  return Math.min(100, Math.max(0, Math.round(raw)))
})

const barCls = computed(() => {
  if (over.value) return 'bg-danger'
  if (ratio.value >= 0.8) return 'bg-warn'
  return 'bg-brand'
})

const text = computed(() => {
  if (unlimited.value) return `${props.used} · 不限`
  return `${props.used} / ${props.limit}${over.value ? ' · 已超限' : ''}`
})
</script>

<template>
  <div class="w-full max-w-[220px]">
    <div class="flex items-baseline justify-between gap-2">
      <span v-if="showLabel" class="text-2xs text-ink-faint">月度 AF</span>
      <span class="text-sm tabular-nums" :class="over ? 'font-medium text-danger' : 'text-ink-soft'">{{ text }}</span>
    </div>
    <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]" role="img" :aria-label="`已用 ${used}${unlimited ? '' : `，上限 ${limit}`}`">
      <div
        class="h-full rounded-full transition-[width] duration-300"
        :class="barCls"
        :style="{ width: `${barWidth}%` }"
      />
    </div>
  </div>
</template>
