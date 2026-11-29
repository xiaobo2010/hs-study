<script setup lang="ts">
import type { Component } from 'vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { Bot, BookOpen, PenLine, ScrollText } from '@lucide/vue'

interface FeatureLink {
  label: string
  to: RouteLocationRaw
}

interface Feature {
  to: RouteLocationRaw
  title: string
  desc: string
  action: string
  icon: Component
  links: FeatureLink[]
}

const features: Feature[] = [
  {
    to: '/chinese/composition',
    title: '作文工作台',
    desc: '从审题、范文、语段到提纲、写作与复盘，都在同一条写作路径里。',
    action: '进入作文工作台',
    icon: PenLine,
    links: [
      { label: '工作台首页', to: { path: '/chinese/composition', query: { w: 'home' } } },
      { label: '范文库', to: { path: '/chinese/composition', query: { w: 'essays' } } },
      { label: '语段赏析', to: { path: '/chinese/composition', query: { w: 'passages' } } },
      { label: '真题题库', to: { path: '/chinese/composition', query: { w: 'questions' } } },
      { label: '写作复盘', to: { path: '/chinese/composition', query: { w: 'recap' } } },
      { label: '习作库', to: '/chinese/composition/essay?tab=history' },
    ],
  },
  {
    to: '/chinese/dictation',
    title: '理解性默写',
    desc: '按教材篇目与体裁练习理解性默写，到期复习和本轮复盘都保留。',
    action: '开始默写',
    icon: ScrollText,
    links: [
      { label: '篇目目录', to: '/chinese/dictation' },
      { label: '到期复习', to: '/chinese/dictation/due' },
      { label: '本轮复盘', to: '/chinese/dictation/review' },
    ],
  },
  {
    to: '/chinese/materials',
    title: '素材库',
    desc: '公开素材直接取用；个人素材可录入、生成、核实和管理。',
    action: '浏览素材',
    icon: BookOpen,
    links: [
      { label: '公开素材', to: '/chinese/materials' },
      { label: '我的素材', to: { path: '/chinese/materials', query: { tab: 'mine' } } },
      { label: '录入素材', to: '/chinese/materials/new' },
    ],
  },
  {
    to: '/chinese/coach',
    title: '语文教练',
    desc: '把阅读、作文和默写里的问题集中问掉，回答仅作学习参考。',
    action: '打开语文教练',
    icon: Bot,
    links: [
      { label: '语文问答', to: '/chinese/coach' },
    ],
  },
]
</script>

<template>
  <div class="min-h-[60vh]">
    <header class="mb-6 max-w-3xl">
      <p class="text-xs font-medium tracking-[0.22em] text-ink-faint">语 文 学 习</p>
      <h1 class="mt-2 font-display text-3xl font-medium leading-tight text-ink">把语文练习收在一处</h1>
      <p class="mt-2 text-[15px] leading-7 text-ink-soft">
        作文、默写、素材和语文教练各有一条清楚入口，不必记很多网址。
      </p>
    </header>

    <div class="grid gap-4 sm:grid-cols-2">
      <article
        v-for="feature in features"
        :key="feature.title"
        class="chinese-card group relative flex min-w-0 flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5"
      >
        <div class="relative z-10 flex items-start gap-3">
          <span class="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-chinese/[0.08]">
            <component :is="feature.icon" class="h-5 w-5 text-chinese" aria-hidden="true" />
          </span>
          <div class="min-w-0">
            <h2 class="font-display text-lg font-medium leading-6 text-ink">{{ feature.title }}</h2>
            <p class="mt-1 text-sm leading-6 text-ink-soft">{{ feature.desc }}</p>
          </div>
        </div>

        <nav class="relative z-10 mt-3 flex flex-wrap gap-x-3 gap-y-1.5" :aria-label="`${feature.title}入口`">
          <RouterLink
            v-for="link in feature.links"
            :key="link.label"
            :to="link.to"
            class="text-[13px] leading-6 text-ink-soft underline decoration-line decoration-1 underline-offset-4 transition-colors hover:text-chinese"
          >{{ link.label }}</RouterLink>
        </nav>

        <RouterLink
          :to="feature.to"
          class="btn-ghost btn-chinese-leaf relative z-10 mt-4 min-h-10 self-start"
        >{{ feature.action }}</RouterLink>

        <span class="chinese-bamboo-leaf" aria-hidden="true"></span>
      </article>
    </div>

    <p class="mt-6 text-xs leading-6 text-ink-faint">
      语文功能只在这里展开；数学、英语和账户设置仍从左侧主导航进入。
    </p>
  </div>
</template>
