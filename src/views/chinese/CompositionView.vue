<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  BookMarked,
  BookOpenText,
  Brain,
  FileText,
  Layers,
  ListTree,
  MessagesSquare,
  PenLine,
  Quote,
  ScanLine,
  Sparkles,
  Target,
  UserRound,
} from 'lucide-vue-next'
import EssayWorkspace from './EssayWorkspace.vue'
import OutlineWorkspace from './OutlineWorkspace.vue'
import WenshuCardsBook from './WenshuCardsBook.vue'
import WenshuCognition from './WenshuCognition.vue'
import WenshuEssayLibrary from './WenshuEssayLibrary.vue'
import WenshuLangUp from './WenshuLangUp.vue'
import WenshuMine from './WenshuMine.vue'
import WenshuParse from './WenshuParse.vue'
import WenshuPassages from './WenshuPassages.vue'
import WenshuPractice from './WenshuPractice.vue'
import WenshuQuestions from './WenshuQuestions.vue'
import WenshuRewrite from './WenshuRewrite.vue'
import WenshuWorkbench from './WenshuWorkbench.vue'
import { wenshuToast, useWenshuMe } from './wenshuStore'
import type { WenshuViewName } from './wenshuNav'

defineProps<{ mode?: 'essay' | 'outline' }>()

const route = useRoute()
const { state: me, overwriteWithLocal, useRemoteDiscardLocal } = useWenshuMe()
const navOpen = ref(false)

const NAMES: WenshuViewName[] = ['home', 'cognition', 'essays', 'passages', 'cards', 'questions', 'practice', 'langup', 'rewrite', 'parse', 'mine']

const current = computed<WenshuViewName>(() => {
  const w = route.query.w
  return typeof w === 'string' && (NAMES as string[]).includes(w) ? w as WenshuViewName : 'home'
})

const groups = [
  {
    label: '读',
    items: [
      { key: 'home', title: '首页', icon: BookOpenText },
      { key: 'cognition', title: '高分认知', icon: Brain },
      { key: 'essays', title: '范文库', icon: BookMarked },
      { key: 'passages', title: '优秀语段', icon: Quote },
    ],
  },
  {
    label: '积',
    items: [
      { key: 'cards', title: '素材卡', icon: Layers },
      { key: 'questions', title: '真题题库', icon: FileText },
    ],
  },
  {
    label: '写',
    items: [
      { key: 'practice', title: '母题练习', icon: Target },
      { key: 'langup', title: '语言升格', icon: Sparkles },
      { key: 'rewrite', title: '片段修改', icon: PenLine },
      { key: 'parse', title: '范式解析', icon: ScanLine },
      { key: 'mine', title: '我的练习', icon: UserRound },
    ],
  },
] as const

const toolLinks = [
  { to: '/chinese/composition/essay', title: '作文批改', icon: PenLine },
  { to: '/chinese/composition/outline', title: '写作大纲', icon: ListTree },
  { to: '/chinese/composition/essay?tab=history', title: '习作库', icon: BookMarked },
  { to: '/chinese/materials', title: '素材库 · AI', icon: MessagesSquare },
]
</script>

<template>
  <EssayWorkspace v-if="mode === 'essay'" />
  <OutlineWorkspace v-else-if="mode === 'outline'" />
  <div v-else class="min-w-0">
    <nav class="mb-4 min-w-0" aria-label="作文工作区">
      <button
        type="button"
        class="chip w-full justify-between border border-line text-ink-soft sm:hidden"
        :aria-expanded="navOpen"
        @click="navOpen = !navOpen"
      >
        <span>全部入口 · 读 积 写 台</span>
        <span class="transition-transform" :class="navOpen ? 'rotate-180' : ''">▾</span>
      </button>
      <div class="mt-2 flex-wrap items-center gap-x-4 gap-y-2" :class="navOpen ? 'flex' : 'hidden sm:flex'">
        <div v-for="group in groups" :key="group.label" class="flex flex-wrap items-center gap-1.5">
          <span class="text-xs font-medium tracking-[0.2em] text-ink-faint">{{ group.label }}</span>
          <RouterLink
            v-for="item in group.items"
            :key="item.key"
            :to="{ path: '/chinese/composition', query: { w: item.key } }"
            class="chip border"
            :class="current === item.key ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-current="current === item.key ? 'page' : undefined"
            @click="navOpen = false"
          >
            <component :is="item.icon" class="h-3.5 w-3.5" aria-hidden="true" /> {{ item.title }}
          </RouterLink>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="text-xs font-medium tracking-[0.2em] text-ink-faint">台</span>
          <RouterLink
            v-for="link in toolLinks"
            :key="link.to"
            :to="link.to"
            class="chip border border-line text-ink-soft"
            @click="navOpen = false"
          >
            <component :is="link.icon" class="h-3.5 w-3.5" aria-hidden="true" /> {{ link.title }}
          </RouterLink>
        </div>
      </div>
    </nav>

    <p v-if="me.conflict" class="mb-4 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      我的练习数据在别处更新过，保存被拦下，本地编辑都还在。可以先导出备份，再决定以哪边为准：以本地覆盖远端，或放弃本地改用远端。
      <span class="mt-2 flex flex-wrap gap-2">
        <button type="button" class="btn-ink h-8" @click="overwriteWithLocal">以本地为准覆盖远端</button>
        <button type="button" class="btn-ghost h-8" @click="useRemoteDiscardLocal">放弃本地改用远端</button>
        <RouterLink to="/chinese/composition?w=home" class="btn-ghost h-8">去导出备份</RouterLink>
      </span>
    </p>
    <p v-else-if="me.error && me.loaded" class="mb-4 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
      我的练习数据保存失败：{{ me.error }}
    </p>

    <WenshuWorkbench v-if="current === 'home'" />
    <WenshuCognition v-else-if="current === 'cognition'" />
    <WenshuEssayLibrary v-else-if="current === 'essays'" />
    <WenshuPassages v-else-if="current === 'passages'" />
    <WenshuCardsBook v-else-if="current === 'cards'" />
    <WenshuQuestions v-else-if="current === 'questions'" />
    <WenshuPractice v-else-if="current === 'practice'" />
    <WenshuLangUp v-else-if="current === 'langup'" />
    <WenshuRewrite v-else-if="current === 'rewrite'" />
    <WenshuParse v-else-if="current === 'parse'" />
    <WenshuMine v-else-if="current === 'mine'" />
  </div>

  <div
    v-if="wenshuToast.on"
    class="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full bg-ink px-4 py-2 text-sm text-white shadow-pop"
    role="status"
  >{{ wenshuToast.message }}</div>
</template>
