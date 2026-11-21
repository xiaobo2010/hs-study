<script setup lang="ts">
defineProps<{
  quote: string
  label?: string
}>()
</script>

<template>
  <blockquote class="rounded-lg border-l-2 border-line bg-ink/[0.02] py-1.5 pl-3 pr-3">
    <p class="text-xs leading-6 text-ink-soft">「{{ quote }}」</p>
    <p v-if="label" class="mt-0.5 text-2xs text-ink-faint">{{ label }}</p>
    <slot />
  </blockquote>
</template>
