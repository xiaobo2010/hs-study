<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    value: number
    total: number
    size?: number
    label?: string
  }>(),
  { size: 96, label: '进度' },
)

const radius = computed(() => props.size / 2 - 7)
const circumference = computed(() => 2 * Math.PI * radius.value)
const pct = computed(() => (props.total > 0 ? Math.min(Math.max(props.value / props.total, 0), 1) : 0))
const pctValue = computed(() => Math.round(pct.value * 100))
</script>

<template>
  <div
    role="progressbar"
    aria-valuemin="0"
    aria-valuemax="100"
    :aria-valuenow="pctValue"
    :aria-label="label"
    class="relative inline-grid place-items-center"
    :style="{ width: `${size}px`, height: `${size}px` }"
  >
    <svg :width="size" :height="size" :viewBox="`0 0 ${size} ${size}`" class="-rotate-90">
      <circle
        :cx="size / 2"
        :cy="size / 2"
        :r="radius"
        fill="none"
        class="stroke-line"
        stroke-width="7"
      />
      <circle
        :cx="size / 2"
        :cy="size / 2"
        :r="radius"
        fill="none"
        stroke="currentColor"
        stroke-linecap="round"
        stroke-width="7"
        :stroke-dasharray="`${pct * circumference} ${circumference}`"
      />
    </svg>
    <div class="absolute inset-0 grid place-items-center">
      <slot />
    </div>
  </div>
</template>
