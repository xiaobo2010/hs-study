<script setup lang="ts">
import { computed } from 'vue'
import { renderMarkdownSafe } from './MarkdownRender'

const props = withDefaults(
  defineProps<{
    source: string
    emptyText?: string
  }>(),
  { emptyText: '（还没有内容）' },
)

const html = computed(() => renderMarkdownSafe(props.source))
const empty = computed(() => props.source.trim() === '')
</script>

<template>
  <div v-if="empty" class="text-sm leading-7 text-ink-faint">{{ emptyText }}</div>
  <div v-else class="break-words text-sm leading-7 text-ink md-rendered" v-html="html" />
</template>

<style scoped>
@reference "../style.css";
.md-rendered :deep(h2),
.md-rendered :deep(h3),
.md-rendered :deep(h4),
.md-rendered :deep(h5) {
  line-height: 1.35;
}
.md-rendered :deep(ul),
.md-rendered :deep(ol) {
  @apply my-1.5;
}
.md-rendered :deep(strong) {
  font-weight: 600;
}
.md-rendered :deep(a) {
  @apply transition-colors hover:text-brand-bright;
}
</style>
