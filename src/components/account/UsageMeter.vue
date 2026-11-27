<script setup lang="ts">
import { computed } from 'vue'
import { usageBarWidth, usageFillClass, usageLevel, usageLevelText, usageValueClass } from '@/views/account/plan'

const props = withDefaults(
  defineProps<{
    label: string
    used: number
    limit: number | null
    unlimited?: boolean
    usedText?: string
    limitText?: string
    detail?: string
    format?: (value: number) => string
  }>(),
  {
    unlimited: false,
    usedText: '',
    limitText: '',
    detail: '',
    format: (value: number) => String(value),
  },
)

const isUnlimited = computed(() => props.unlimited === true || props.limit === null)
const level = computed(() => usageLevel(props.used, props.limit, isUnlimited.value))
const usedDisplay = computed(() => props.usedText || String(props.used))
const limitDisplay = computed(() => (isUnlimited.value ? '不限' : props.limitText || String(props.limit)))
const barWidth = computed(() => usageBarWidth(props.used, props.limit))
const levelText = computed(() => usageLevelText(level.value, props.used, props.limit ?? 0, props.format))
const valueText = computed(() => `${usedDisplay.value} / ${limitDisplay.value}，${levelText.value}`)
const ariaNow = computed(() => {
  const cap = Math.max(props.limit ?? 0, 0)
  return Math.min(Math.max(props.used, 0), cap)
})
const striped = computed(() => level.value === 'exhausted' || level.value === 'over')
</script>

<template>
  <div class="min-w-0">
    <div class="flex items-baseline justify-between gap-2">
      <span class="text-2xs text-ink-faint">{{ label }}</span>
      <span class="text-sm tabular-nums" :class="usageValueClass(level)">
        {{ usedDisplay }} / {{ limitDisplay }}
      </span>
    </div>
    <div
      v-if="!isUnlimited"
      class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]"
      role="progressbar"
      aria-valuemin="0"
      :aria-valuemax="limit ?? undefined"
      :aria-valuenow="ariaNow"
      :aria-label="`${label}用量`"
      :aria-valuetext="valueText"
    >
      <div
        class="usage-fill h-full rounded-full transition-[width] duration-500"
        :class="[usageFillClass(level), { 'usage-fill--striped': striped }]"
        :style="{ width: `${barWidth}%` }"
      />
    </div>
    <p v-else class="mt-1.5 text-2xs text-ink-faint">已用 {{ usedDisplay }}，不限量</p>
    <p class="mt-1 text-2xs" :class="level === 'ok' ? 'text-ink-faint' : usageValueClass(level)">{{ levelText }}</p>
    <p v-if="detail" class="mt-1 text-2xs text-ink-faint">{{ detail }}</p>
    <slot />
  </div>
</template>

<style scoped>
.usage-fill {
  transform-origin: left;
  animation: usage-grow 720ms var(--ease-out, ease) both;
}

.usage-fill--striped {
  background-image: repeating-linear-gradient(
    45deg,
    rgb(var(--c-ivory) / 0) 0 5px,
    rgb(var(--c-ivory) / 0.55) 5px 10px
  );
}

@keyframes usage-grow {
  from {
    transform: scaleX(0);
  }
  to {
    transform: scaleX(1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .usage-fill {
    animation: none;
  }
}
</style>
