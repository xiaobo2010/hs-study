<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  BookMarked,
  Quote,
  FileText,
  Target,
  Sparkles,
  ScanLine,
  Folder,
  BookOpenCheck,
  Bot,
  ArrowRight,
} from '@lucide/vue'

const router = useRouter()

interface QuickAction {
  id: string
  label: string
  desc: string
  icon: any
  path: string
  query?: Record<string, string>
  primary?: boolean
}

const quickActions = computed<QuickAction[]>(() => [
  {
    id: 'practice',
    label: '开始写作',
    desc: '审题、提纲、写作与评改',
    icon: Target,
    path: '/chinese/composition',
    query: { w: 'practice' },
    primary: true,
  },
  {
    id: 'essays',
    label: '范文库',
    desc: '整篇精读与学习',
    icon: BookMarked,
    path: '/chinese/composition',
    query: { w: 'essays' },
  },
  {
    id: 'passages',
    label: '语段赏析',
    desc: '精彩语段的骨架',
    icon: Quote,
    path: '/chinese/composition',
    query: { w: 'passages' },
  },
  {
    id: 'questions',
    label: '真题库',
    desc: '历年真题与解析',
    icon: FileText,
    path: '/chinese/composition',
    query: { w: 'questions' },
  },
  {
    id: 'langup',
    label: '语言升格',
    desc: '提升表达质量',
    icon: Sparkles,
    path: '/chinese/composition',
    query: { w: 'langup' },
  },
  {
    id: 'recap',
    label: '写作复盘',
    desc: 'AI 体检和改写',
    icon: ScanLine,
    path: '/chinese/composition',
    query: { w: 'recap' },
  },
  {
    id: 'materials',
    label: '素材库',
    desc: '素材卡片库',
    icon: Folder,
    path: '/chinese/materials',
  },
  {
    id: 'dictation',
    label: '听写练习',
    desc: '听写与复习',
    icon: BookOpenCheck,
    path: '/chinese/dictation',
  },
  {
    id: 'coach',
    label: 'AI 辅导',
    desc: '智能写作助手',
    icon: Bot,
    path: '/chinese/coach',
  },
])

function navigate(action: QuickAction) {
  router.push({ path: action.path, query: action.query })
}
</script>

<template>
  <div>
    <!-- Hero section -->
    <section class="mb-8">
      <div class="mx-auto max-w-4xl">
        <h1 class="font-display text-3xl font-medium leading-tight text-ink md:text-4xl">
          语文写作空间
        </h1>
        <p class="mt-3 max-w-2xl text-base leading-relaxed text-ink-soft md:text-lg">
          从审题到成文，从范文借鉴到真题练习，构建完整的作文学习闭环
        </p>
      </div>
    </section>

    <!-- Quick actions grid -->
    <section class="mx-auto max-w-4xl">
      <h2 class="mb-4 text-sm font-semibold uppercase tracking-wider text-ink-faint">
        快速访问
      </h2>

      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <button
          v-for="action in quickActions"
          :key="action.id"
          type="button"
          class="group relative overflow-hidden rounded-xl border border-line bg-surface p-5 text-left shadow-card transition-all duration-200 hover:border-bamboo/30 hover:shadow-pop"
          :class="action.primary ? 'sm:col-span-2 lg:col-span-3' : ''"
          @click="navigate(action)"
        >
          <!-- Hover background effect -->
          <div
            class="absolute inset-0 bg-gradient-to-br from-bamboo/5 to-transparent opacity-0 transition-opacity duration-200 group-hover:opacity-100"
            aria-hidden="true"
          />

          <div class="relative flex items-start gap-4">
            <div
              class="flex h-12 w-12 flex-shrink-0 items-center justify-center rounded-lg bg-bamboo/10 text-bamboo transition-all duration-200 group-hover:scale-110 group-hover:bg-bamboo/15"
            >
              <component :is="action.icon" :size="24" />
            </div>

            <div class="flex-1 min-w-0">
              <h3 class="text-lg font-medium text-ink">
                {{ action.label }}
              </h3>
              <p class="mt-1 text-sm leading-relaxed text-ink-soft">
                {{ action.desc }}
              </p>
            </div>

            <ArrowRight
              :size="20"
              class="flex-shrink-0 text-ink-faint opacity-0 transition-all duration-200 group-hover:translate-x-1 group-hover:opacity-100"
            />
          </div>
        </button>
      </div>
    </section>

    <!-- Additional sections can be added here -->
    <section class="mx-auto mt-12 max-w-4xl">
      <div class="rounded-xl border border-line bg-surface p-6 shadow-card">
        <h2 class="font-display text-xl font-medium text-ink">
          今日一言
        </h2>
        <blockquote class="mt-3 border-l-2 border-bamboo pl-4 font-display text-lg italic leading-relaxed text-ink-soft">
          "文章本天成，妙手偶得之。"
        </blockquote>
        <p class="mt-2 text-sm text-ink-faint">
          —— 陆游《文章》
        </p>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* Additional component-specific styles if needed */
</style>
