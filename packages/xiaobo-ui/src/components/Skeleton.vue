<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: 'text' | 'block' | 'circle'
    lines?: number
  }>(),
  { variant: 'text', lines: 3 },
)
</script>

<template>
  <div v-if="variant === 'text'" class="w-full space-y-2.5" aria-hidden="true">
    <div
      v-for="i in lines"
      :key="i"
      class="skeleton h-4 rounded-full"
      :class="i === lines ? 'w-2/3' : 'w-full'"
    />
  </div>
  <div v-else-if="variant === 'block'" class="skeleton h-24 w-full rounded-xl" aria-hidden="true" />
  <div v-else class="skeleton h-10 w-10 rounded-full" aria-hidden="true" />
</template>
