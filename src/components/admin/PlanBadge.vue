<script setup lang="ts">
import { computed } from 'vue'
import type { PlanKey } from '@/types/admin'
import { planLabel } from './plan'

const props = defineProps<{ plan: PlanKey }>()

const cls = computed(() => {
  switch (props.plan) {
    case 'owner':
      return 'bg-ink text-surface'
    case 'premium':
    case 'ultra':
      return 'bg-brand/10 text-brand'
    default:
      return 'bg-ink/[0.06] text-ink-soft'
  }
})
</script>

<template>
  <span class="inline-flex h-6 select-none items-center rounded-full px-2.5 text-2xs font-medium" :class="cls">
    {{ planLabel(plan) }}
  </span>
</template>
