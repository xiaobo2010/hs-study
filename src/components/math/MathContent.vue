<script setup lang="ts">
import { computed } from 'vue'
import { renderMathContent } from './MathContent'

const props = defineProps<{ source: string }>()

const html = computed(() => renderMathContent(props.source))
</script>

<template>
  <div class="math-content text-[17px] leading-8 text-ink" v-html="html" />
</template>

<style>
@import 'katex/dist/katex.min.css';

.math-content .katex-display {
  margin: 0.5rem 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 2px 0;
}

.math-content .katex {
  font-size: 1.05em;
}

.math-content__code,
.math-content__fallback {
  border-radius: 0.25rem;
  background: rgb(var(--c-sand) / 0.5);
  padding: 0.1em 0.35em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.85em;
  word-break: break-all;
}

.math-content__fallback {
  background: rgb(var(--c-warn) / 0.1);
  color: rgb(var(--c-warn));
}
</style>
