<script setup lang="ts">
import { ref } from 'vue'
import { ChevronDown, FileText } from '@lucide/vue'

const props = withDefaults(
  defineProps<{ topicText: string; claim?: string; label?: string; meta?: string; stepLabel?: string }>(),
  { claim: '', label: '作文题目', meta: '', stepLabel: '' },
)

const open = ref(true)
</script>

<template>
  <section class="card min-w-0 border-l-2 border-chinese p-3.5 sm:p-4" :aria-label="`${stepLabel ? stepLabel + ' · ' : ''}${label}`" data-testid="flow-topic-banner">
    <div class="flex w-full flex-wrap items-center gap-2 text-left">
      <FileText class="h-4 w-4 shrink-0 text-chinese" aria-hidden="true" />
      <b class="text-sm font-medium text-ink">{{ stepLabel ? `${stepLabel} · ` : '' }}对照{{ label }}</b>
      <span v-if="meta" class="chip border border-chinese/25 text-chinese">{{ meta }}</span>
      <span class="ml-auto"></span>
      <button
        type="button"
        class="tree-tool"
        :aria-expanded="open"
        :data-testid="`flow-topic-toggle-${stepLabel || 'default'}`"
        @click="open = !open"
      >
        {{ open ? '收起' : '展开题目' }}
        <ChevronDown class="h-3.5 w-3.5 transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
      </button>
    </div>
    <div v-show="open" class="mt-2.5">
      <p v-if="props.topicText.trim()" class="max-h-[18rem] overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-ink/[0.03] px-3 py-2.5 text-sm leading-7 text-ink-soft" data-testid="flow-topic-text">
        {{ props.topicText }}
      </p>
      <p v-else class="rounded-lg border border-dashed border-line px-3 py-2.5 text-xs leading-6 text-ink-faint">
        还没填题面，回到「审题」补上完整题目再对照写作。
      </p>
      <p v-if="props.claim.trim()" class="mt-2 break-words text-xs leading-6 text-ink-faint">立意：{{ props.claim }}</p>
    </div>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
