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
    class="fixed bottom-[calc(env(safe-area-inset-bottom)_+_5.5rem)] right-5 z-40 grid h-12 w-12 place-items-center rounded-full bg-brand text-surface shadow-pop transition-transform hover:-translate-y-0.5 active:translate-y-0 md:bottom-8 md:right-8"
    aria-label="打开 AI 学习教练"
    aria-haspopup="dialog"
    aria-controls="coach-drawer-dialog"
    :aria-expanded="expanded"
    @click="$emit('open')"
  >
    <Sparkles class="h-5 w-5" />
  </button>
</template>
