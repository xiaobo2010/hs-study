<script setup lang="ts">
withDefaults(
  defineProps<{
    label?: string
  }>(),
  { label: '正在思考' },
)
</script>

<template>
  <div role="status" :aria-label="label" class="flex items-center gap-1.5 py-2.5">
    <span
      v-for="i in 3"
      :key="i"
      class="typing-dot"
      :style="{ animationDelay: `${(i - 1) * 0.15}s` }"
    />
    <span v-if="label" class="ml-1 text-2xs text-ink-faint">{{ label }}</span>
  </div>
</template>
