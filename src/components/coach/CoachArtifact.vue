<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import type { CoachArtifact } from '@/types/coach'
import FunctionPlot from './FunctionPlot.vue'

const MermaidDiagram = defineAsyncComponent(() => import('./MermaidDiagram.vue'))

defineProps<{ artifact: CoachArtifact }>()
</script>

<template>
  <section class="my-3 min-w-0 overflow-hidden rounded-xl border border-line bg-paper/70" :aria-label="artifact.title || (artifact.type === 'plot' ? '函数图像' : '学习导图')">
    <header class="flex flex-wrap items-center justify-between gap-1 border-b border-line/70 px-3 py-2">
      <h4 class="min-w-0 break-words text-xs font-semibold text-ink">{{ artifact.title || (artifact.type === 'plot' ? '函数图像' : '学习导图') }}</h4>
      <span class="shrink-0 text-2xs text-ink-faint">{{ artifact.type === 'plot' ? '本地交互图' : '结构图' }}</span>
    </header>
    <FunctionPlot v-if="artifact.type === 'plot'" :artifact="artifact" />
    <MermaidDiagram v-else :source="artifact.source" :title="artifact.title" />
  </section>
</template>
