<script setup lang="ts">
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'

defineProps<{ page: number; count: number; hasNext: boolean; loading: boolean; failed: boolean }>()
const emit = defineEmits<{ previous: []; next: [] }>()
</script>

<template>
  <footer class="border-t border-line px-2 py-3 sm:px-5">
    <nav class="mx-auto flex w-fit max-w-full items-center justify-center gap-1 sm:gap-3" aria-label="列表分页" :aria-busy="loading">
      <button type="button" class="btn-ghost min-h-11 shrink-0 !gap-0.5 !px-1.5 sm:!gap-1.5 sm:!px-3" :disabled="page <= 1 || loading" @click="emit('previous')">
        <ChevronLeft class="hidden h-4 w-4 sm:block" aria-hidden="true" /><span>上一页</span>
      </button>
      <p class="min-w-0 whitespace-nowrap text-center text-xs leading-5 tabular-nums text-ink-soft" role="status" aria-live="polite" aria-atomic="true">
        <span class="whitespace-nowrap">第 {{ page }} 页</span><span aria-hidden="true"> · </span><span class="whitespace-nowrap">{{ loading ? '加载中…' : failed ? '加载失败' : `本页 ${count} 条` }}</span>
      </p>
      <button type="button" class="btn-ghost min-h-11 shrink-0 !gap-0.5 !px-1.5 sm:!gap-1.5 sm:!px-3" :disabled="!hasNext || loading || failed" @click="emit('next')">
        <span>下一页</span><ChevronRight class="hidden h-4 w-4 sm:block" aria-hidden="true" />
      </button>
    </nav>
  </footer>
</template>
