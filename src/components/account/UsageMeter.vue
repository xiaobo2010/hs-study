<script setup lang="ts">
import { computed } from 'vue'
import { usageBarWidth, usageLevel, usageLevelText } from '@/views/account/plan'
import type { UsageLevel } from '@/views/account/plan'

const props = withDefaults(
  defineProps<{
    label: string
    used: number | null
    limit: number | null
    unlimited?: boolean
    usedText?: string
    limitText?: string
    detail?: string
    missingText?: string
    format?: (value: number) => string
  }>(),
  {
    unlimited: false,
    usedText: '',
    limitText: '',
    detail: '',
    missingText: '用量暂未提供',
    format: (value: number) => String(value),
  },
)

const isUnlimited = computed(() => props.unlimited === true || props.limit === null)
const usedKnown = computed(() => props.used !== null)
const level = computed<UsageLevel | null>(() => {
  if (isUnlimited.value) return 'unlimited'
  if (props.used === null) return null
  return usageLevel(props.used, props.limit, false)
})
const usedDisplay = computed(() => {
  if (props.usedText) return props.usedText
  return props.used === null ? '—' : String(props.used)
})
const limitDisplay = computed(() => (isUnlimited.value ? '不限' : props.limitText || String(props.limit)))
const barWidth = computed(() => (isUnlimited.value ? 100 : usageBarWidth(props.used ?? 0, props.limit)))
const levelText = computed(() =>
  level.value === null ? '用量未知' : usageLevelText(level.value, props.used ?? 0, props.limit ?? 0, props.format),
)
const missingNote = computed(() => (usedKnown.value ? '' : props.missingText))
const striped = computed(() => level.value === 'exhausted' || level.value === 'over')
const showParticles = computed(() => isUnlimited.value)
const valueText = computed(() => {
  if (isUnlimited.value) {
    return usedKnown.value ? `不限量，已用 ${usedDisplay.value}` : `不限量，${props.missingText}`
  }
  return `${usedDisplay.value} / ${limitDisplay.value}，${levelText.value}`
})
const ariaNow = computed(() => {
  if (props.used === null || isUnlimited.value) return undefined
  const cap = Math.max(props.limit ?? 0, 0)
  return Math.min(Math.max(props.used, 0), cap)
})
const particles = [0, 1, 2, 3, 4, 5]
</script>

<template>
  <div class="usage-panel">
    <p class="usage-label">{{ label }}</p>
    <p class="usage-value"><span class="tabular-nums">{{ usedDisplay }}</span> <span class="usage-sep">/</span> <span class="tabular-nums">{{ limitDisplay }}</span></p>
    <div
      class="usage-track"
      role="progressbar"
      aria-valuemin="0"
      :aria-valuemax="isUnlimited ? undefined : (limit ?? undefined)"
      :aria-valuenow="ariaNow"
      :aria-label="`${label}用量`"
      :aria-valuetext="valueText"
    >
      <div
        class="usage-fill"
        :class="[
          isUnlimited ? 'usage-fill--unlimited' : level ? `usage-fill--${level}` : 'usage-fill--unknown',
          { 'usage-fill--striped': striped },
        ]"
        :style="{ width: `${barWidth}%` }"
      >
        <span v-if="showParticles" class="usage-shimmer" aria-hidden="true" />
      </div>
      <span
        v-for="p in particles"
        v-show="showParticles"
        :key="p"
        class="usage-particle"
        :style="{ left: `${10 + p * 15.5}%`, animationDelay: `${p * 0.3}s` }"
        aria-hidden="true"
      />
    </div>
    <p class="usage-level" :class="level ? `usage-level--${level}` : 'usage-level--unknown'">
      <span class="sr-only">{{ isUnlimited ? '不限量，' : '' }}</span>{{ levelText }}
    </p>
    <p v-if="missingNote" class="usage-note">{{ missingNote }}</p>
    <p v-if="detail" class="usage-detail">{{ detail }}</p>
    <slot />
  </div>
</template>

<style scoped>
.usage-panel {
  min-width: 0;
  border-radius: 14px;
  padding: 14px 16px 15px;
  background: #1b1917;
  box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.06);
}

.usage-label {
  font-size: 13px;
  line-height: 20px;
  color: #b8b2a6;
}

.usage-value {
  margin-top: 2px;
  font-size: 26px;
  line-height: 34px;
  font-weight: 700;
  color: rgb(var(--c-ivory));
  word-break: keep-all;
}

.usage-sep {
  margin: 0 2px;
  font-weight: 500;
  color: #b8b2a6;
}

.usage-track {
  position: relative;
  margin-top: 10px;
  height: 10px;
  overflow: hidden;
  border-radius: 999px;
  background: rgb(255 255 255 / 0.09);
}

.usage-fill {
  position: relative;
  height: 100%;
  overflow: hidden;
  border-radius: 999px;
  background: rgb(var(--c-brand));
  transition: width 500ms var(--ease-out, ease);
  transform-origin: left;
  animation: usage-grow 720ms var(--ease-out, ease) both;
}

.usage-fill--ok {
  background: rgb(var(--c-brand));
}

.usage-fill--warn {
  background: rgb(var(--c-warn));
}

.usage-fill--critical,
.usage-fill--exhausted,
.usage-fill--over {
  background: rgb(var(--c-danger));
}

.usage-fill--unknown {
  background: rgb(255 255 255 / 0.18);
}

.usage-fill--unlimited {
  background: linear-gradient(90deg, #6d5df0 0%, #8f74ff 55%, #a78bfa 100%);
  box-shadow: 0 0 12px rgb(143 116 255 / 0.45);
}

.usage-shimmer {
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, rgb(255 255 255 / 0) 0%, rgb(255 255 255 / 0.28) 50%, rgb(255 255 255 / 0) 100%);
  background-size: 200% 100%;
  animation: usage-shimmer 2.4s linear infinite;
}

.usage-fill--striped {
  background-image: repeating-linear-gradient(
    45deg,
    rgb(var(--c-ivory) / 0) 0 5px,
    rgb(var(--c-ivory) / 0.55) 5px 10px
  );
}

.usage-particle {
  position: absolute;
  bottom: 0;
  width: 3px;
  height: 3px;
  border-radius: 999px;
  background: #c9b8ff;
  opacity: 0;
  animation: usage-riser 1.8s ease-in infinite;
}

.usage-level {
  margin-top: 8px;
  font-size: 13px;
  line-height: 20px;
  color: #b8b2a6;
}

.usage-level--unlimited {
  color: #c4b5fd;
}

.usage-level--warn {
  color: #ecc278;
}

.usage-level--critical,
.usage-level--exhausted,
.usage-level--over {
  color: #ffa08e;
}

.usage-note {
  margin-top: 2px;
  font-size: 13px;
  line-height: 20px;
  color: #b8b2a6;
}

.usage-detail {
  margin-top: 4px;
  font-size: 13px;
  line-height: 20px;
  color: #938d80;
}

@keyframes usage-grow {
  from {
    transform: scaleX(0);
  }
  to {
    transform: scaleX(1);
  }
}

@keyframes usage-shimmer {
  from {
    background-position: 120% 0;
  }
  to {
    background-position: -120% 0;
  }
}

@keyframes usage-riser {
  0% {
    transform: translate(0, 0);
    opacity: 0;
  }
  15% {
    opacity: 0.9;
  }
  100% {
    transform: translate(0, -6px);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .usage-fill {
    animation: none;
  }

  .usage-shimmer {
    animation: none;
    background-position: 0 0;
  }

  .usage-particle {
    animation: none;
    transform: translate(0, -3px);
    opacity: 0.5;
  }
}
</style>
