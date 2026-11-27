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
</script>

<template>
  <article
    class="group relative flex flex-col rounded-2xl border border-[color:var(--plan-line)] bg-[color:var(--plan-surface)] p-5 transition-shadow duration-200 hover:shadow-pop"
    :class="[`plan-tone-${tone}`, active ? 'shadow-pop ring-2 ring-[color:var(--plan-ring)]' : 'shadow-card']"
  >
    <div class="flex items-start justify-between gap-3">
      <div class="min-w-0">
        <p class="font-display text-2xl font-medium text-ink">{{ name }}</p>
        <p v-if="tagline" class="mt-1 text-2xs text-[color:var(--plan-ink)]">{{ tagline }}</p>
      </div>
      <PlanSteps
        :steps="steps"
        :tone="tone"
        :width="62"
        class="-mt-7 transition-transform duration-200 group-hover:-translate-y-1"
      />
    </div>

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
