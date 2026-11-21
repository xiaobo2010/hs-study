<script setup lang="ts">
import { Sparkles } from 'lucide-vue-next'

withDefaults(
  defineProps<{
    expanded?: boolean
  }>(),
  { expanded: false },
)

defineEmits<{ open: [] }>()
</script>

<template>
  <button
    type="button"
    class="fixed z-40 grid h-12 w-12 place-items-center rounded-full border border-line bg-surface text-ink-soft shadow-card transition-all hover:text-ink hover:shadow-pop bottom-[calc(env(safe-area-inset-bottom)_+_5.25rem)] right-4 md:bottom-6 md:right-6"
    aria-label="打开 AI 学习教练"
    aria-haspopup="dialog"
    aria-controls="coach-drawer-dialog"
    :aria-expanded="expanded"
    @click="$emit('open')"
  >
    <Sparkles class="h-5 w-5" />
  </button>
</template>
