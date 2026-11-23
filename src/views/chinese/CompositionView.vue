<script setup lang="ts">
import { ArrowRight, BookMarked, FileText, ListTree } from 'lucide-vue-next'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import EssayWorkspace from './EssayWorkspace.vue'
import OutlineWorkspace from './OutlineWorkspace.vue'

defineProps<{ mode?: 'essay' | 'outline' }>()

const entries = [
  { title: '作文批改', description: '录入或拍照识别全文，查看逐段批注、分项评价和评分参考。', path: '/chinese/composition/essay', artwork: 'essay', icon: FileText },
  { title: '写作大纲', description: '从作文题出发，梳理中心论点和分论点，生成大纲或评判框架。', path: '/chinese/composition/outline', artwork: 'outline', icon: ListTree },
]
</script>

<template>
  <EssayWorkspace v-if="mode === 'essay'" />
  <OutlineWorkspace v-else-if="mode === 'outline'" />
  <div v-else>
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="语文 · 作文辅导"
      title="作文辅导工作台"
      description="先理清想法，再打磨成文。"
      subject="chinese"
    />
    <div class="grid gap-4 lg:grid-cols-2">
      <RouterLink
        v-for="entry in entries"
        :key="entry.path"
        :to="entry.path"
        class="group relative flex min-h-44 min-w-0 flex-col items-start overflow-hidden rounded-2xl border border-chinese/20 bg-surface px-5 py-5 shadow-card transition-shadow hover:shadow-pop sm:min-h-52 sm:px-6"
      >
        <img
          :src="`/workspace-art/${entry.artwork}.webp`"
          alt=""
          class="entry-art pointer-events-none absolute inset-y-0 right-0 h-full w-[46%] object-cover"
        />
        <component :is="entry.icon" class="relative mb-2.5 h-5 w-5 text-chinese" aria-hidden="true" />
        <h2 class="relative font-display text-2xl font-medium text-ink">{{ entry.title }}</h2>
        <p class="relative mb-4 max-w-[62%] text-sm leading-6 text-ink-soft">{{ entry.description }}</p>
        <span class="relative mt-auto inline-flex items-center gap-1.5 text-sm font-medium text-chinese">
          进入工作台 <ArrowRight class="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
        </span>
      </RouterLink>
    </div>
    <RouterLink to="/chinese/composition/essay?tab=history" class="btn-ghost mt-4">
      <BookMarked class="h-4 w-4" aria-hidden="true" /> 查看习作库
    </RouterLink>
  </div>
</template>

<style scoped>
.entry-art {
  -webkit-mask-image: linear-gradient(to right, transparent, rgba(0, 0, 0, 0.45) 32%, black 72%),
    linear-gradient(to bottom, transparent, black 16%, black 84%, transparent);
  -webkit-mask-composite: source-in;
  mask-image: linear-gradient(to right, transparent, rgba(0, 0, 0, 0.45) 32%, black 72%),
    linear-gradient(to bottom, transparent, black 16%, black 84%, transparent);
  mask-composite: intersect;
  filter: saturate(0.9);
}

:where([data-theme='dark']) .entry-art {
  filter: saturate(0.5) brightness(0.6) contrast(0.92);
  -webkit-mask-image: linear-gradient(to right, transparent, rgba(0, 0, 0, 0.4) 34%, black 76%),
    linear-gradient(to bottom, transparent, black 18%, black 82%, transparent);
  mask-image: linear-gradient(to right, transparent, rgba(0, 0, 0, 0.4) 34%, black 76%),
    linear-gradient(to bottom, transparent, black 18%, black 82%, transparent);
}
</style>
