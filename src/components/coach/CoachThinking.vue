<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string
  }>(),
  { label: '教练正在思考' },
)
</script>

<template>
  <div class="flex items-center justify-center px-1 py-1.5" role="status" aria-live="polite">
    <span class="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3.5 py-1.5 text-2xs text-ink-soft shadow-card">
      <span class="flex items-end gap-1" aria-hidden="true">
        <span class="typing-dot" />
        <span class="typing-dot" style="animation-delay: 0.15s" />
        <span class="typing-dot" style="animation-delay: 0.3s" />
      </span>
      <span>{{ label }}</span>
      <span class="h-1.5 w-1.5 animate-pulse rounded-full bg-brand" aria-hidden="true" />
    </span>
  </div>
</template>
