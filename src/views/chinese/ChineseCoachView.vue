<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowLeft, ArrowUpRight, Bot, BookOpenText, FileText, PenLine, ScanLine } from '@lucide/vue'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import ChineseOvenLoader from './ChineseOvenLoader.vue'

const route = useRoute()
const coach = useCoachStore()
const ready = ref(false)
const bootError = ref('')
let alive = true

const context = computed<CoachContext>(() => ({
  subject: 'chinese',
  title: '中文 AI 辅导',
  source: 'wenshu:coach',
  content: '高中语文写作、阅读、素材与默写。先问思路，再动笔；不自动发送。',
}))

const quickLinks = [
  { to: '/chinese', label: '中文工作台', icon: BookOpenText },
  { to: '/chinese/composition?w=practice', label: '作文练习', icon: PenLine },
  { to: '/chinese/composition?w=recap', label: '写作复盘', icon: ScanLine },
  { to: '/chinese/materials', label: '素材库', icon: FileText },
  { to: '/chinese/dictation', label: '理解性默写', icon: BookOpenText },
]

const fromPath = computed(() => {
  const raw = route.query.from
  if (typeof raw !== 'string' || !raw) return ''
  if (!/^\/chinese(?:\/|$)/.test(raw)) return ''
  return raw
})

const fromLabel = computed(() => {
  if (fromPath.value.startsWith('/chinese/composition')) return '作文工作台'
  if (fromPath.value.startsWith('/chinese/materials')) return '素材库'
  if (fromPath.value.startsWith('/chinese/dictation')) return '理解性默写'
  return '中文工作台'
})

async function boot(): Promise<void> {
  bootError.value = ''
  try {
    await coach.prepareConversation(context.value)
    if (!alive) return
    ready.value = true
  } catch {
    if (!alive) return
    // 会话准备失败也允许进入：发送时会再试，输入和提示都不丢。
    bootError.value = '会话准备失败，仍然可以先输入；发送时会再试一次。'
    ready.value = true
  }
}

onMounted(() => {
  alive = true
  void boot()
})

onBeforeUnmount(() => {
  alive = false
})
</script>

<template>
  <div class="min-w-0" data-testid="chinese-coach">
    <header class="mb-4 flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
      <div class="min-w-0">
        <p class="flex items-center gap-2 text-xs font-medium tracking-[0.18em] text-ink-faint">
          <span class="h-3.5 w-0.5 rounded-full bg-chinese" aria-hidden="true" />
          中文学习
        </p>
        <h1 class="mt-1.5 flex items-center gap-2 font-display text-2xl font-medium text-ink">
          <Bot class="h-5 w-5 text-chinese" aria-hidden="true" />
          中文 AI 辅导
        </h1>
        <p class="mt-1 max-w-2xl text-sm leading-6 text-ink-soft">
          把题目、段落或素材交给教练；先问思路，再动笔。所有请求都要点「发送」才会发出。
        </p>
      </div>
      <RouterLink to="/chinese" class="btn-ghost h-10 shrink-0 gap-1.5 px-3">
        <ArrowLeft class="h-4 w-4" aria-hidden="true" />中文工作台
      </RouterLink>
    </header>

    <p
      v-if="fromPath"
      class="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-chinese/20 bg-chinese/[0.04] px-3.5 py-2.5 text-sm text-ink-soft"
    >
      <span class="chip border border-chinese/25 text-chinese">继续刚才的练习</span>
      <span class="min-w-0 break-words">从{{ fromLabel }}过来，草稿和上下文还在。</span>
      <RouterLink :to="fromPath" class="ml-auto inline-flex items-center gap-1 text-chinese underline decoration-chinese/30 underline-offset-4">
        返回{{ fromLabel }}<ArrowUpRight class="h-3.5 w-3.5" aria-hidden="true" />
      </RouterLink>
    </p>

    <nav class="mb-4 flex flex-wrap items-center gap-1.5" aria-label="中文学习快捷入口">
      <span class="mr-1 text-xs text-ink-faint">也去</span>
      <RouterLink
        v-for="link in quickLinks"
        :key="link.to"
        :to="link.to"
        class="chip border border-line bg-surface text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
      >
        <component :is="link.icon" class="h-3.5 w-3.5 text-chinese" aria-hidden="true" />
        {{ link.label }}
      </RouterLink>
    </nav>

    <p v-if="bootError" class="mb-3 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      {{ bootError }}
      <button type="button" class="ml-1 rounded-sm underline" @click="boot">重试</button>
    </p>

    <section
      class="card paper-workspace flex min-h-[32rem] flex-col overflow-hidden p-3 sm:p-4 h-[calc(100dvh-13rem)]"
      aria-label="中文 AI 辅导对话"
    >
      <Transition name="study-load" mode="out-in">
      <div v-if="!ready" class="flex flex-1 flex-col items-center justify-center gap-3 px-4 text-center">
        <ChineseOvenLoader />
        <p class="text-sm text-ink-faint" role="status">正在打开中文辅导…</p>
      </div>
      <CoachPanel
        v-else
        class="min-h-0 flex-1"
        variant="page"
        :context="context"
        chinese
      />
      </Transition>
    </section>
  </div>
</template>
