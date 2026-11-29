<script setup lang="ts">
import { onMounted, ref } from 'vue'

const props = withDefaults(
  defineProps<{
    delay?: number
    label?: string
  }>(),
  {
    delay: 1500,
    label: '',
  },
)

const visible = ref(false)

onMounted(() => {
  const timer = setTimeout(() => {
    visible.value = true
  }, props.delay)

  return () => clearTimeout(timer)
})
</script>

<template>
  <div class="oven-loader" role="status" aria-live="polite" aria-atomic="true">
    <div v-if="visible" class="oven-container">
      <div class="oven-icon">
        <svg
          viewBox="0 0 64 64"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          class="oven-svg"
          aria-hidden="true"
        >
          <!-- Oven body -->
          <rect x="12" y="16" width="40" height="40" rx="2" class="oven-body" />
          <!-- Oven window -->
          <rect x="18" y="24" width="28" height="20" rx="1" class="oven-window" />
          <!-- Heat waves inside -->
          <path d="M 22 32 Q 26 30 30 32 Q 34 34 38 32" class="heat-wave wave-1" />
          <path d="M 22 36 Q 26 34 30 36 Q 34 38 38 36" class="heat-wave wave-2" />
          <!-- Oven controls -->
          <circle cx="20" cy="50" r="2" class="oven-control" />
          <circle cx="28" cy="50" r="2" class="oven-control" />
          <circle cx="36" cy="50" r="2" class="oven-control" />
          <circle cx="44" cy="50" r="2" class="oven-control" />
        </svg>
      </div>
      <p class="oven-caption">美味需要耐心等待--dongge</p>
    </div>
    <p v-else-if="label" class="oven-placeholder">{{ label }}</p>
  </div>
</template>

<style scoped>
.oven-loader {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 200px;
  padding: 2rem;
}

.oven-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1.5rem;
}

.oven-icon {
  width: 80px;
  height: 80px;
}

.oven-svg {
  width: 100%;
  height: 100%;
}

.oven-body {
  fill: hsl(var(--hue-chinese) 15% 85%);
  stroke: hsl(var(--hue-chinese) 15% 60%);
  stroke-width: 1.5;
}

.oven-window {
  fill: hsl(45 85% 90%);
  stroke: hsl(var(--hue-chinese) 15% 60%);
  stroke-width: 1;
  animation: window-glow 2s ease-in-out infinite;
}

.heat-wave {
  stroke: hsl(25 95% 60%);
  stroke-width: 1.5;
  stroke-linecap: round;
  fill: none;
  opacity: 0.7;
}

.wave-1 {
  animation: wave-motion 1.5s ease-in-out infinite;
}

.wave-2 {
  animation: wave-motion 1.5s ease-in-out infinite 0.75s;
}

.oven-control {
  fill: hsl(var(--hue-chinese) 15% 70%);
}

.oven-caption {
  font-size: 0.9375rem;
  color: hsl(var(--hue-chinese) 10% 50%);
  text-align: center;
  letter-spacing: 0.02em;
}

.oven-placeholder {
  margin: auto;
  font-size: 0.875rem;
  color: hsl(var(--hue-chinese) 10% 50%);
  text-align: center;
}

@keyframes window-glow {
  0%, 100% {
    fill: hsl(45 85% 90%);
  }
  50% {
    fill: hsl(45 90% 85%);
  }
}

@keyframes wave-motion {
  0%, 100% {
    opacity: 0.4;
    transform: translateY(0);
  }
  50% {
    opacity: 0.8;
    transform: translateY(-2px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .oven-window,
  .heat-wave {
    animation: none !important;
  }

  .oven-window {
    fill: hsl(45 87% 87%);
  }

  .heat-wave {
    opacity: 0.6;
  }
}
</style>
