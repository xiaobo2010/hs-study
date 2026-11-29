<script setup lang="ts">
import { Bot } from '@lucide/vue'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import type { CoachContext } from '@/stores/coach'

const context: CoachContext = {
  subject: 'chinese',
  title: '语文学习教练',
  source: 'chinese:hub:coach',
  content: '围绕高中语文阅读、作文、素材与理解性默写的提问。回答仅作学习参考。',
}
</script>

<template>
  <div class="min-w-0">
    <header class="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">语文 · AI 教练</p>
        <h1 class="mt-1 font-display text-2xl font-medium text-ink">
          <Bot class="mr-1.5 inline h-5 w-5 text-chinese" aria-hidden="true" />语文学习教练
        </h1>
        <p class="mt-1 text-sm leading-6 text-ink-soft">围绕阅读、作文、素材与默写提问，回答仅作学习参考。</p>
      </div>
      <span class="chip border border-line text-ink-faint">只讨论语文学习</span>
    </header>

    <section class="h-[calc(100dvh-13rem)] min-h-[32rem] overflow-hidden rounded-2xl border border-line bg-surface" aria-label="语文学习教练对话">
      <CoachPanel variant="embed" :context="context" wide suggestable />
    </section>
  </div>
</template>
