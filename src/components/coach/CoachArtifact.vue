<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { CoachArtifact, CoachMathBankDraftArtifact, CoachWebCaptureArtifact } from '@/types/coach'
import FunctionPlot from './FunctionPlot.vue'
import WebSourcesArtifact from '@/components/search/WebSourcesArtifact.vue'
import MathIntakeArtifact from './MathIntakeArtifact.vue'

const MermaidDiagram = defineAsyncComponent(() => import('./MermaidDiagram.vue'))

const props = defineProps<{ artifact: CoachArtifact }>()

const intake = computed<CoachWebCaptureArtifact | CoachMathBankDraftArtifact | null>(() =>
  props.artifact.type === 'web_capture' || props.artifact.type === 'math_bank_draft' ? props.artifact : null,
)

function fallbackTitle(artifact: CoachArtifact): string {
  if (artifact.type === 'plot') return '函数图像'
  if (artifact.type === 'mermaid') return '学习导图'
  if (artifact.type === 'web_capture') return '网页快照'
  if (artifact.type === 'math_bank_draft') return '候选草稿'
  return '网页来源'
}

function typeLabel(artifact: CoachArtifact): string {
  if (artifact.type === 'plot') return '本地交互图'
  if (artifact.type === 'mermaid') return '结构图'
  if (artifact.type === 'web_capture') return '网页快照'
  if (artifact.type === 'math_bank_draft') return '题库候选'
  return '待核实'
}
</script>

<template>
  <section class="my-3 min-w-0 overflow-hidden rounded-xl border border-line bg-paper/70" :aria-label="artifact.title || fallbackTitle(artifact)">
    <header class="flex flex-wrap items-center justify-between gap-1 border-b border-line/70 px-3 py-2">
      <h4 class="min-w-0 break-words text-xs font-semibold text-ink">{{ artifact.title || fallbackTitle(artifact) }}</h4>
      <span class="shrink-0 text-2xs text-ink-faint">{{ typeLabel(artifact) }}</span>
    </header>
    <FunctionPlot v-if="artifact.type === 'plot'" :artifact="artifact" />
    <MermaidDiagram v-else-if="artifact.type === 'mermaid'" :source="artifact.source" :title="artifact.title" />
    <WebSourcesArtifact v-else-if="artifact.type === 'web_sources'" :artifact="artifact" />
    <MathIntakeArtifact v-else-if="intake" :artifact="intake" />
    <p v-else class="px-3 py-3 text-2xs text-ink-faint">暂不支持的内容</p>
  </section>
</template>
