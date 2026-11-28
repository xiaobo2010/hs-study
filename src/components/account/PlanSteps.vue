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

const stage = computed(() => Math.min(Math.max(Math.round(props.steps) || 1, 1), 3))
</script>

<template>
  <span class="inline-flex shrink-0 select-none overflow-hidden" :class="`plan-tone-${tone}`">
    <svg class="plant-svg block" :width="width" viewBox="0 0 60 48" fill="none" aria-hidden="true">
      <g class="plant-sway">
        <g v-if="stage === 1">
          <path class="plant-stroke" d="M30 41.4 C 29.5 37.6 30.4 34.6 30 31" pathLength="1" />
          <g class="crown-sway">
            <path
              class="plant-fill"
              d="M29.9 35.6 C 26.4 35.4 22.9 33 21.9 29.6 C 25.6 29 28.9 31.4 29.9 35.6 Z"
            />
            <path
              class="plant-fill"
              d="M30.1 33 C 33.6 32.6 36.9 30.1 37.7 26.8 C 34 26.4 30.7 28.9 30.1 33 Z"
            />
            <path
              class="plant-fill"
              d="M30 31 C 28.8 29.5 28.9 27.5 30 26.3 C 31.1 27.5 31.2 29.5 30 31 Z"
            />
            <path
              class="plant-stroke"
              d="M29.9 35.6 C 26.4 35.4 22.9 33 21.9 29.6 C 25.6 29 28.9 31.4 29.9 35.6 Z"
              pathLength="1"
            />
            <path
              class="plant-stroke"
              d="M30.1 33 C 33.6 32.6 36.9 30.1 37.7 26.8 C 34 26.4 30.7 28.9 30.1 33 Z"
              pathLength="1"
            />
            <path
              class="plant-stroke"
              d="M30 31 C 28.8 29.5 28.9 27.5 30 26.3 C 31.1 27.5 31.2 29.5 30 31 Z"
              pathLength="1"
            />
          </g>
        </g>

        <g v-else-if="stage === 2">
          <path class="plant-stroke plant-stroke--trunk" d="M29.3 41.4 C 29.9 35.8 29.3 30.8 30.1 25.8" pathLength="1" />
          <path class="plant-stroke" d="M29.6 33.6 C 31.9 32.8 33.7 31 34.5 28.8" pathLength="1" />
          <path
            class="plant-fill"
            d="M34.5 28.8 C 33.9 27.3 34.4 25.8 35.8 25.2 C 37.1 26 37 28 35.7 28.9 Z"
          />
          <path
            class="plant-stroke"
            d="M34.5 28.8 C 33.9 27.3 34.4 25.8 35.8 25.2 C 37.1 26 37 28 35.7 28.9 Z"
            pathLength="1"
          />
          <g class="crown-sway">
            <path
              class="plant-fill"
              d="M30 26.4 C 25.2 26.6 21.2 24.8 19.4 21.6 C 17.4 18.4 18.8 14.6 21.8 13 C 23.4 10 27 8.6 30.4 9.6 C 33.2 7.6 37.4 8.6 39 11.6 C 42.2 12.8 43.4 16.4 41.6 19.4 C 40.2 23 35.4 26.2 30 26.4 Z"
            />
            <path
              class="plant-stroke"
              d="M30 26.4 C 25.2 26.6 21.2 24.8 19.4 21.6 C 17.4 18.4 18.8 14.6 21.8 13 C 23.4 10 27 8.6 30.4 9.6 C 33.2 7.6 37.4 8.6 39 11.6 C 42.2 12.8 43.4 16.4 41.6 19.4 C 40.2 23 35.4 26.2 30 26.4 Z"
              pathLength="1"
            />
            <path class="plant-stroke plant-stroke--vein" d="M30.2 26.2 C 30.4 23.8 31 21.8 32 20" pathLength="1" />
          </g>
        </g>

        <g v-else>
          <path class="plant-stroke plant-stroke--bole" d="M27 41.4 C 28 34.5 26.6 28.5 27.8 22.5" pathLength="1" />
          <path class="plant-stroke plant-stroke--root" d="M27 41.2 C 25 40.6 23.2 40.3 21.2 40.5" pathLength="1" />
          <path class="plant-stroke plant-stroke--root" d="M27.4 41.3 C 29.6 40.7 31.8 40.5 33.6 40.8" pathLength="1" />
          <path class="plant-stroke" d="M27.4 30.5 C 30.8 29.6 33.6 27.6 35.2 24.8" pathLength="1" />
          <path class="plant-stroke" d="M27.4 26.5 C 24 25 21.4 22.4 20.2 19.2" pathLength="1" />
          <path class="plant-stroke" d="M27.6 23 C 31 21.4 33.8 18.6 35.2 15.2" pathLength="1" />
          <g class="crown-sway">
            <path
              class="plant-fill"
              d="M38 16.8 C37.2 19.2 33.4 21.9 30.6 22.5 C27.7 23.2 22.8 22.4 21 20.6 C19.1 18.7 18.5 14 19.4 11.4 C20.3 8.7 23.6 5.3 26.3 4.8 C28.9 4.2 33.4 6 35.4 8 C37.4 10 38.9 14.4 38 16.8 Z"
            />
            <path
              class="plant-stroke"
              d="M38 16.8 C37.2 19.2 33.4 21.9 30.6 22.5 C27.7 23.2 22.8 22.4 21 20.6 C19.1 18.7 18.5 14 19.4 11.4 C20.3 8.7 23.6 5.3 26.3 4.8 C28.9 4.2 33.4 6 35.4 8 C37.4 10 38.9 14.4 38 16.8 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M24.3 16 C24.8 18.3 23.8 22.2 22 23.6 C20.3 25.1 16 25.3 13.7 24.5 C11.3 23.8 8.2 21.2 7.7 19.1 C7.2 17 8.9 13.4 10.8 11.8 C12.7 10.3 16.7 9.3 18.9 10 C21.2 10.6 23.7 13.7 24.3 16 Z"
            />
            <path
              class="plant-stroke"
              d="M24.3 16 C24.8 18.3 23.8 22.2 22 23.6 C20.3 25.1 16 25.3 13.7 24.5 C11.3 23.8 8.2 21.2 7.7 19.1 C7.2 17 8.9 13.4 10.8 11.8 C12.7 10.3 16.7 9.3 18.9 10 C21.2 10.6 23.7 13.7 24.3 16 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M48.8 21 C47.7 23 43.7 24.8 41 24.9 C38.3 24.9 34.2 23.4 32.9 21.4 C31.6 19.5 31.9 15.3 33.1 13.1 C34.4 11 38.1 8.4 40.6 8.4 C43.1 8.4 46.6 10.8 48 12.9 C49.4 15.1 50 19.1 48.8 21 Z"
            />
            <path
              class="plant-stroke"
              d="M48.8 21 C47.7 23 43.7 24.8 41 24.9 C38.3 24.9 34.2 23.4 32.9 21.4 C31.6 19.5 31.9 15.3 33.1 13.1 C34.4 11 38.1 8.4 40.6 8.4 C43.1 8.4 46.6 10.8 48 12.9 C49.4 15.1 50 19.1 48.8 21 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M29.2 23.9 C28.9 25.6 26.7 27.9 24.9 28.5 C23 29.2 19.6 29.1 18.1 28 C16.6 27 15.5 23.9 15.8 22.1 C16.2 20.3 18.1 17.7 19.9 17.1 C21.7 16.4 25.1 17.2 26.6 18.3 C28.2 19.4 29.5 22.2 29.2 23.9 Z"
            />
            <path
              class="plant-stroke"
              d="M29.2 23.9 C28.9 25.6 26.7 27.9 24.9 28.5 C23 29.2 19.6 29.1 18.1 28 C16.6 27 15.5 23.9 15.8 22.1 C16.2 20.3 18.1 17.7 19.9 17.1 C21.7 16.4 25.1 17.2 26.6 18.3 C28.2 19.4 29.5 22.2 29.2 23.9 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M41.2 20.4 C42 22.1 41.9 25.3 40.7 26.8 C39.6 28.2 36.2 29.2 34.2 28.9 C32.1 28.7 29.1 27 28.3 25.4 C27.6 23.7 28.5 20.6 29.7 19.2 C31 17.7 34 16.2 35.9 16.4 C37.8 16.6 40.4 18.7 41.2 20.4 Z"
            />
            <path
              class="plant-stroke"
              d="M41.2 20.4 C42 22.1 41.9 25.3 40.7 26.8 C39.6 28.2 36.2 29.2 34.2 28.9 C32.1 28.7 29.1 27 28.3 25.4 C27.6 23.7 28.5 20.6 29.7 19.2 C31 17.7 34 16.2 35.9 16.4 C37.8 16.6 40.4 18.7 41.2 20.4 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M17.4 10.9 C17.1 11.6 15.8 12.3 14.9 12.4 C13.9 12.5 12.3 12.2 11.8 11.6 C11.3 11 11.2 9.5 11.6 8.7 C12 8 13.2 7 14.1 6.9 C15 6.8 16.4 7.5 17 8.2 C17.5 8.8 17.8 10.2 17.4 10.9 Z"
            />
            <path
              class="plant-stroke plant-stroke--vein"
              d="M17.4 10.9 C17.1 11.6 15.8 12.3 14.9 12.4 C13.9 12.5 12.3 12.2 11.8 11.6 C11.3 11 11.2 9.5 11.6 8.7 C12 8 13.2 7 14.1 6.9 C15 6.8 16.4 7.5 17 8.2 C17.5 8.8 17.8 10.2 17.4 10.9 Z"
              pathLength="1"
            />
            <path
              class="plant-fill"
              d="M45.8 8.4 C46 9.1 45.5 10.4 44.9 11 C44.3 11.5 42.9 12.1 42.1 11.9 C41.3 11.7 40.3 10.7 40.1 10 C39.8 9.2 39.9 7.8 40.5 7.3 C41.1 6.7 42.6 6.4 43.5 6.6 C44.3 6.8 45.5 7.6 45.8 8.4 Z"
            />
            <path
              class="plant-stroke plant-stroke--vein"
              d="M45.8 8.4 C46 9.1 45.5 10.4 44.9 11 C44.3 11.5 42.9 12.1 42.1 11.9 C41.3 11.7 40.3 10.7 40.1 10 C39.8 9.2 39.9 7.8 40.5 7.3 C41.1 6.7 42.6 6.4 43.5 6.6 C44.3 6.8 45.5 7.6 45.8 8.4 Z"
              pathLength="1"
            />
          </g>
          <path class="plant-stroke plant-stroke--vein" d="M35.5 41 C 35.8 40.1 35.8 39.4 35.5 38.7" pathLength="1" />
          <path
            class="plant-stroke plant-stroke--vein"
            d="M35.4 39.4 C 36.6 38.2 38.3 37.9 39.5 38.4 C 38.8 39.8 36.9 40.3 35.4 39.4 Z"
            pathLength="1"
          />
        </g>

        <path
          class="plant-stroke plant-stroke--soil"
          d="M11 41.6 C 17 39.9 22.5 42.2 28 41 C 33.5 39.8 39 42.1 49 40.4"
          pathLength="1"
        />
        <circle class="plant-fill plant-fill--pebble" cx="20.5" cy="38.6" r="0.9" />
        <circle class="plant-fill plant-fill--pebble" cx="41.5" cy="38.9" r="0.75" />
      </g>
    </svg>
  </span>
</template>

<style scoped>
.plant-svg {
  overflow: hidden;
}

.plant-fill {
  fill: var(--plan-fill, rgb(var(--c-ink)));
  fill-opacity: 0.16;
  animation: plant-fill-in 720ms 260ms var(--ease-out, ease) both;
}

.plant-fill--pebble {
  fill-opacity: 0.3;
}

.plant-stroke {
  stroke: var(--plan-fill, rgb(var(--c-ink)));
  stroke-width: 2.2;
  stroke-linejoin: round;
  stroke-linecap: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: plant-draw 960ms var(--ease-out, ease) forwards;
}

.plant-stroke--trunk {
  stroke-width: 2.8;
}

.plant-stroke--bole {
  stroke-width: 4.2;
}

.plant-stroke--root {
  stroke-width: 1.8;
  opacity: 0.7;
}

.plant-stroke--vein {
  stroke-width: 1.3;
  opacity: 0.6;
}

.plant-stroke--soil {
  stroke-width: 2;
  opacity: 0.55;
}

.plant-sway {
  transform-box: view-box;
  transform-origin: 30px 42px;
  animation: plant-sway 5.5s ease-in-out infinite alternate;
}

.crown-sway {
  transform-box: view-box;
  transform-origin: 30px 30px;
  animation: crown-sway 4.2s ease-in-out infinite alternate;
}

@keyframes plant-draw {
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes plant-fill-in {
  from {
    fill-opacity: 0;
  }
  to {
    fill-opacity: 0.16;
  }
}

@keyframes plant-sway {
  from {
    transform: translateY(0) rotate(-0.8deg);
  }
  to {
    transform: translateY(-1.2px) rotate(0.8deg);
  }
}

@keyframes crown-sway {
  from {
    transform: rotate(-1.4deg);
  }
  to {
    transform: rotate(1.4deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .plant-fill {
    animation: none;
    fill-opacity: 0.16;
  }

  .plant-fill--pebble {
    fill-opacity: 0.3;
  }

  .plant-stroke {
    animation: none;
    stroke-dashoffset: 0;
  }

  .plant-sway,
  .crown-sway {
    animation: none;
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
