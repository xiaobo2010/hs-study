<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    steps: number
    tone?: string
    width?: number
  }>(),
  {
    tone: 'basic',
    width: 56,
  },
)

const stepPaths: Record<number, string> = {
  1: 'M3 36 V25 H21 V36 Z',
  2: 'M3 36 V25 H21 V14 H39 V36 Z',
  3: 'M3 36 V25 H21 V14 H39 V3 H57 V36 Z',
}

const path = computed(() => {
  const n = Math.min(Math.max(Math.round(props.steps) || 1, 1), 3)
  return stepPaths[n] ?? stepPaths[1]!
})
</script>

<template>
  <span class="inline-flex shrink-0 select-none" :class="`plan-tone-${tone}`">
    <svg :width="width" viewBox="0 0 60 39" fill="none" aria-hidden="true">
      <path class="stair-fill" :d="path" />
      <path class="stair-stroke" :d="path" pathLength="1" />
    </svg>
  </span>
</template>

<style scoped>
.stair-fill {
  fill: var(--plan-fill, rgb(var(--c-ink)));
  fill-opacity: 0.16;
  animation: stair-fade 720ms 260ms var(--ease-out, ease) both;
}

.stair-stroke {
  stroke: var(--plan-fill, rgb(var(--c-ink)));
  stroke-width: 2.4;
  stroke-linejoin: round;
  stroke-linecap: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: stair-draw 960ms var(--ease-out, ease) forwards;
}

@keyframes stair-draw {
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes stair-fade {
  from {
    fill-opacity: 0;
  }
  to {
    fill-opacity: 0.16;
  }
}

@media (prefers-reduced-motion: reduce) {
  .stair-fill {
    animation: none;
    fill-opacity: 0.16;
  }

  .stair-stroke {
    animation: none;
    stroke-dashoffset: 0;
  }
}
</style>

<style>
.plan-tone-basic {
  --plan-fill: rgb(var(--c-ink) / 0.75);
  --plan-ink: rgb(var(--c-ink-soft));
  --plan-wash: rgb(var(--c-ink) / 0.05);
  --plan-line: var(--c-line);
  --plan-ring: rgb(var(--c-ink) / 0.22);
  --plan-surface: #ffffff;
}

.plan-tone-plus,
.plan-tone-pro {
  --plan-fill: #d97757;
  --plan-ink: #b4573a;
  --plan-wash: rgb(217 119 87 / 0.12);
  --plan-line: rgb(217 119 87 / 0.4);
  --plan-ring: rgb(217 119 87 / 0.38);
  --plan-surface: rgb(217 119 87 / 0.06);
}

.plan-tone-pro {
  --plan-surface: rgb(217 119 87 / 0.1);
}

.plan-tone-owner {
  --plan-fill: rgb(var(--c-ink) / 0.85);
  --plan-ink: rgb(var(--c-ink));
  --plan-wash: rgb(var(--c-ink) / 0.08);
  --plan-line: rgb(var(--c-ink) / 0.3);
  --plan-ring: rgb(var(--c-ink) / 0.3);
  --plan-surface: var(--c-surface);
}

[data-theme='dark'] .plan-tone-basic {
  --plan-fill: rgb(var(--c-ink) / 0.6);
  --plan-surface: rgb(var(--c-sand) / 0.3);
}

[data-theme='dark'] .plan-tone-plus,
[data-theme='dark'] .plan-tone-pro {
  --plan-ink: #e39273;
  --plan-surface: rgb(217 119 87 / 0.1);
}

@keyframes account-rise {
  from {
    opacity: 0;
    transform: translateY(14px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.account-reveal {
  animation: account-rise 620ms var(--ease-out, ease) both;
}

@media (prefers-reduced-motion: reduce) {
  .account-reveal {
    animation: none;
  }
}
</style>
