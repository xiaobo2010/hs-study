<script setup lang="ts">
import type { EssayReviewData, SubjectKey } from '@/mock/types'
import { subjectBg } from 'xiaobo-ui'

withDefaults(
  defineProps<{
    review: EssayReviewData
    accent?: SubjectKey
  }>(),
  { accent: 'brand' },
)

const kindStyle = {
  issue: { cls: 'border-danger bg-danger/[0.05]', label: '问题' },
  highlight: { cls: 'border-success bg-success/[0.05]', label: '亮点' },
  suggestion: { cls: 'border-warn bg-warn/[0.05]', label: '建议' },
} as const
</script>

<template>
  <div class="card p-5 md:p-7">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h3 class="font-display text-xl font-semibold text-ink">{{ review.title }}</h3>
      <span class="chip text-white" :class="subjectBg[accent]">{{ review.grade }}</span>
    </div>
    <p class="mt-1 text-xs text-ink-faint">{{ review.prompt }}</p>

    <div class="mt-6 space-y-6">
      <section v-for="(p, i) in review.paragraphs" :key="i">
        <p class="text-[17px] leading-8 text-ink-soft">{{ p.text }}</p>
        <div v-if="p.comments.length" class="mt-2.5 space-y-2">
          <div
            v-for="(c, j) in p.comments"
            :key="j"
            class="rounded-lg border-l-2 py-2 pl-3 pr-3 text-[15px]"
            :class="kindStyle[c.kind].cls"
          >
            <span class="font-medium" :class="c.kind === 'issue' ? 'text-danger' : c.kind === 'highlight' ? 'text-success' : 'text-warn'">
              {{ kindStyle[c.kind].label }}
            </span>
            <span class="ml-1.5 text-ink-faint">「{{ c.anchor }}」</span>
            <p class="mt-1 leading-8 text-ink-soft">{{ c.note }}</p>
          </div>
        </div>
      </section>
    </div>

    <div class="my-6 h-px bg-line" />

    <div class="grid gap-4 lg:grid-cols-[1fr_auto]">
      <div class="space-y-4">
        <div v-for="d in review.dimensions" :key="d.name">
          <div class="flex items-baseline justify-between">
            <span class="text-[15px] font-medium text-ink">{{ d.name }}</span>
            <span class="text-[15px] tabular-nums text-ink-faint">
              <span class="font-semibold" :class="accent === 'brand' ? 'text-brand' : accent === 'chinese' ? 'text-chinese' : accent === 'math' ? 'text-math' : 'text-english'">{{ d.score }}</span>
              / {{ d.max }}
            </span>
          </div>
          <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
            <div
              class="h-full rounded-full"
              :class="subjectBg[accent]"
              :style="{ width: `${(d.score / d.max) * 100}%` }"
            />
          </div>
          <p class="mt-1.5 text-xs leading-5 text-ink-faint">{{ d.comment }}</p>
        </div>
      </div>
      <div class="card flex flex-col items-center justify-center px-8 py-5">
        <p class="text-xs text-ink-faint">分数参考</p>
        <p class="mt-1 font-display text-4xl font-semibold tabular-nums text-ink">
          {{ review.totalScore }}<span class="text-lg text-ink-faint"> / {{ review.totalMax }}</span>
        </p>
      </div>
    </div>

    <div class="mt-5 rounded-xl bg-ink/[0.03] p-4">
      <p class="text-xs font-medium text-ink-soft">总评</p>
      <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ review.overall }}</p>
    </div>
  </div>
</template>
