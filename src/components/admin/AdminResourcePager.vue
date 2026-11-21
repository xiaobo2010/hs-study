<script setup lang="ts">
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'

defineProps<{ page: number; count: number; limit: number; hasNext: boolean; loading: boolean; failed: boolean }>()
const emit = defineEmits<{ previous: []; next: [] }>()
</script>

<template>
  <footer class="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 md:px-5">
    <p class="text-xs tabular-nums text-ink-soft" aria-live="polite">
      第 {{ page }} 页
      <template v-if="loading"> · 加载中…</template>
      <template v-else-if="failed"> · 未加载</template>
      <template v-else> · 本页 {{ count }} 条 / 每页 {{ limit }} 条 · {{ hasNext ? '还有下一页' : '没有下一页' }}</template>
    </p>
    <div class="flex flex-wrap gap-2" aria-label="分页">
      <button type="button" class="btn-ghost" :disabled="page === 1 || loading" @click="emit('previous')">
        <ChevronLeft class="h-4 w-4" aria-hidden="true" />上一页
      </button>
      <button type="button" class="btn-ghost" :disabled="!hasNext || loading || failed" @click="emit('next')">
        下一页<ChevronRight class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  </footer>
</template>
