<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  title: string
  desc?: string
  icon?: Component
}>()
</script>

<template>
  <div class="flex flex-col items-center justify-center px-6 py-12 text-center">
    <span
      v-if="icon || $slots.icon"
      class="grid h-12 w-12 place-items-center rounded-full bg-ink/[0.04] text-ink-faint"
    >
      <slot name="icon">
        <component :is="icon" class="h-5 w-5" />
      </slot>
    </span>
    <p class="mt-4 text-lg font-medium text-ink">{{ title }}</p>
    <p v-if="desc" class="mt-1.5 max-w-sm text-sm leading-6 text-ink-soft">{{ desc }}</p>
    <div v-if="$slots.action" class="mt-5">
      <slot name="action" />
    </div>
  </div>
</template>
