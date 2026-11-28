<script setup lang="ts">
import PlanSteps from './PlanSteps.vue'

withDefaults(
  defineProps<{
    name: string
    steps: number
    tone: string
    rows: { label: string; value: string }[]
    active?: boolean
    upcoming?: boolean
    tagline?: string
  }>(),
  {
    active: false,
    upcoming: false,
    tagline: '',
  },
)

const motes = [0, 1, 2]
</script>

<template>
  <article
    class="group relative flex flex-col rounded-2xl border border-[color:var(--plan-line)] bg-[color:var(--plan-surface)] p-5 transition-shadow duration-200 hover:shadow-pop"
    :class="[`plan-tone-${tone}`, active ? 'shadow-pop ring-2 ring-[color:var(--plan-ring)]' : 'shadow-card']"
  >
    <div
      class="plant-stage relative h-32 overflow-hidden rounded-xl border border-[color:var(--plan-line)] bg-[color:var(--plan-wash)]"
    >
      <span
        v-for="mote in motes"
        :key="mote"
        class="plant-mote"
        :style="{ left: `${30 + mote * 20}%`, animationDelay: `${mote * 2}s` }"
        aria-hidden="true"
      />
      <div class="plant-float flex h-full items-end justify-center pb-1.5">
        <PlanSteps :steps="steps" :tone="tone" :width="118" class="plant-art" />
      </div>
    </div>

    <h3 class="mt-4 flex h-9 items-center font-display text-2xl font-medium leading-9 text-ink">
      {{ name }}
    </h3>
    <p class="flex h-[22px] items-center text-xs leading-[22px] text-[color:var(--plan-ink)]">
      {{ tagline }}
    </p>

    <div class="mt-3 flex min-h-6 flex-wrap items-center gap-2">
      <span
        v-if="active"
        class="inline-flex h-6 select-none items-center rounded-full bg-[color:var(--plan-wash)] px-2.5 text-2xs font-medium text-[color:var(--plan-ink)]"
      >
        当前档位
      </span>
      <span
        v-if="upcoming"
        class="inline-flex h-6 select-none items-center rounded-full bg-ink/[0.05] px-2.5 text-2xs font-medium text-ink-faint"
      >
        敬请期待
      </span>
    </div>

    <dl class="mt-4 space-y-2.5">
      <div
        v-for="row in rows"
        :key="row.label"
        class="flex items-baseline justify-between gap-3 text-[14px]"
      >
        <dt class="shrink-0 text-ink-faint">{{ row.label }}</dt>
        <dd class="min-w-0 text-right tabular-nums" :class="row.value === '—' ? 'text-ink-faint' : 'text-ink-soft'">
          {{ row.value }}
        </dd>
      </div>
    </dl>
  </article>
</template>

<style scoped>
.plant-stage {
  isolation: isolate;
}

.plant-float {
  position: relative;
  z-index: 1;
  transition: transform 240ms var(--ease-out, ease);
}

.group:hover .plant-float {
  transform: translateY(-4px);
}

.plant-art {
  animation: plant-float 5.5s ease-in-out infinite alternate;
}

.plant-mote {
  position: absolute;
  z-index: 0;
  bottom: 18px;
  width: 4px;
  height: 4px;
  border-radius: 999px;
  background: var(--plan-fill, rgb(var(--c-ink)));
  opacity: 0;
  animation: mote-rise 6s ease-out infinite;
}

@keyframes plant-float {
  from {
    transform: translateY(0);
  }
  to {
    transform: translateY(-3px);
  }
}

@keyframes mote-rise {
  0% {
    transform: translate(0, 0);
    opacity: 0;
  }
  30% {
    opacity: 0.4;
  }
  100% {
    transform: translate(2px, -14px);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .plant-art {
    animation: none;
  }

  .group:hover .plant-float {
    transform: none;
  }

  .plant-mote {
    animation: none;
    opacity: 0.25;
  }
}
</style>
