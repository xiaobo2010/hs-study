<script setup lang="ts">
withDefaults(
  defineProps<{
    compact?: boolean
  }>(),
  { compact: false },
)
</script>

<template>
  <div
    class="chinese-oven"
    :class="compact ? 'chinese-oven--compact' : 'chinese-oven--full'"
    role="status"
    aria-live="polite"
    aria-atomic="true"
    aria-busy="true"
    data-testid="chinese-oven-loader"
  >
    <span class="chinese-oven__art" aria-hidden="true">
      <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <g class="chinese-oven__steam">
          <path d="M24 16c-4-4 4-6 0-10" />
          <path d="M32 14c-4-4 4-6 0-10" />
          <path d="M40 16c-4-4 4-6 0-10" />
        </g>
        <rect x="10" y="22" width="44" height="34" rx="6" />
        <path d="M10 31h44" />
        <circle cx="19" cy="26.5" r="1.5" class="chinese-oven__knob" />
        <circle cx="26" cy="26.5" r="1.5" class="chinese-oven__knob" />
        <rect x="18" y="37" width="28" height="13" rx="3" />
        <path d="M24 43.5h16" class="chinese-oven__tray" />
        <path d="M32 43.5v-3" class="chinese-oven__tray" />
      </svg>
    </span>
    <span class="chinese-oven__copy">
      <span class="chinese-oven__title">美味需要耐心等待</span>
    </span>
  </div>
</template>

<style scoped>
.chinese-oven {
  display: inline-flex;
  align-items: center;
  gap: 0.6rem;
  max-width: 100%;
  padding: 0.55rem 0.9rem;
  border: 1px solid var(--c-line);
  border-radius: 999px;
  background: var(--c-surface);
  color: rgb(var(--c-ink));
  box-shadow: var(--shadow-card);
}

.chinese-oven--full {
  gap: 0.75rem;
  padding: 0.7rem 1.1rem;
}

.chinese-oven__art {
  display: grid;
  place-items: center;
  width: 2.1rem;
  height: 2.1rem;
  flex: none;
  color: rgb(var(--c-chinese));
}

.chinese-oven--full .chinese-oven__art {
  width: 2.6rem;
  height: 2.6rem;
}

.chinese-oven__art svg {
  width: 100%;
  height: 100%;
  overflow: visible;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.chinese-oven__steam {
  stroke: rgb(var(--c-ink-soft));
  opacity: 0.55;
}

.chinese-oven__steam path {
  animation: oven-steam 2.8s ease-in-out infinite;
  transform-box: fill-box;
  transform-origin: center bottom;
}

.chinese-oven__steam path:nth-child(2) {
  animation-delay: 0.35s;
}

.chinese-oven__steam path:nth-child(3) {
  animation-delay: 0.7s;
}

.chinese-oven__knob {
  fill: currentColor;
  stroke: none;
  opacity: 0.7;
}

.chinese-oven__tray {
  stroke: rgb(var(--c-ink-soft));
  animation: oven-breathe 2.4s ease-in-out infinite;
}

.chinese-oven__copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 0.05rem;
}

.chinese-oven__title {
  font-family: var(--font-display);
  font-size: 0.9rem;
  line-height: 1.5;
  font-weight: 500;
  letter-spacing: 0.04em;
  white-space: nowrap;
}

@keyframes oven-steam {
  0%,
  100% {
    opacity: 0.25;
    transform: translateY(2px) scaleY(0.86);
  }
  50% {
    opacity: 0.7;
    transform: translateY(-2px) scaleY(1.05);
  }
}

@keyframes oven-breathe {
  0%,
  100% {
    opacity: 0.45;
  }
  50% {
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .chinese-oven__steam,
  .chinese-oven__steam path,
  .chinese-oven__tray {
    animation: none !important;
  }

  .chinese-oven__steam {
    opacity: 0.55;
    transform: none;
  }

  .chinese-oven__tray {
    opacity: 0.8;
  }
}
</style>
