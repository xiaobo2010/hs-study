<script setup lang="ts">
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { Bot, ChartColumnBig, ClipboardCheck, Ticket, UsersRound } from 'lucide-vue-next'
import type { Component } from 'vue'
import AdminToasts from '@/components/admin/AdminToasts.vue'

interface AdminNavItem {
  to: string
  title: string
  icon: Component
}

const route = useRoute()

const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env
const demoMode = (env?.VITE_USE_MOCK ?? 'mock') !== 'false'

const navItems: AdminNavItem[] = [
  { to: '/admin/users', title: '用户', icon: UsersRound },
  { to: '/admin/redeem-codes', title: '兑换码', icon: Ticket },
  { to: '/admin/usage', title: '用量', icon: ChartColumnBig },
  { to: '/admin/content', title: '审核', icon: ClipboardCheck },
  { to: '/admin/ai-service', title: 'AI 服务', icon: Bot },
]

function isActive(to: string) {
  return route.path === to || route.path.startsWith(`${to}/`)
}
</script>

<template>
  <div class="min-h-screen bg-paper">
    <aside class="fixed inset-y-0 left-0 z-40 hidden w-60 flex-col border-r border-line bg-surface md:flex">
      <div class="flex items-center gap-2.5 px-5 pb-3 pt-6">
        <span class="grid h-9 w-9 place-items-center rounded-xl bg-ink font-display text-lg text-white">拾</span>
        <div>
          <p class="font-display text-lg tracking-wide text-ink">拾级</p>
          <p class="text-2xs text-ink-faint">运营台</p>
        </div>
      </div>
      <div v-if="demoMode" class="px-5 pb-4">
        <span class="inline-flex items-center gap-1.5 rounded-full border border-warn/30 bg-warn/[0.07] px-2.5 py-1 text-2xs font-medium text-warn">
          <span class="h-1.5 w-1.5 rounded-full bg-warn" aria-hidden="true" />
          演示模式 · 数据为模拟
        </span>
      </div>
      <nav class="flex-1 space-y-0.5 overflow-y-auto px-3 pt-2" aria-label="管理导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          class="flex min-h-10 items-center gap-2.5 rounded-lg px-3 text-sm transition-colors"
          :class="
            isActive(item.to)
              ? 'bg-ink/[0.07] font-medium text-ink'
              : 'text-ink-soft hover:bg-ink/[0.04] hover:text-ink'
          "
        >
          <span
            class="h-1 w-3 rounded-full"
            :class="isActive(item.to) ? 'bg-ink' : 'bg-transparent'"
            aria-hidden="true"
          />
          <component :is="item.icon" class="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{{ item.title }}</span>
        </RouterLink>
      </nav>
      <div class="border-t border-line px-5 py-3.5">
        <RouterLink to="/" class="btn-ghost min-h-11 w-full">返回学生端</RouterLink>
      </div>
    </aside>

    <header class="sticky top-0 z-30 border-b border-line bg-surface md:hidden">
      <div class="flex h-14 items-center gap-2.5 px-4">
        <span class="grid h-7 w-7 place-items-center rounded-lg bg-ink font-display text-sm text-white">拾</span>
        <p class="font-display text-base tracking-wide text-ink">拾级 · 运营台</p>
        <span
          v-if="demoMode"
          class="ml-auto inline-flex items-center gap-1.5 rounded-full border border-warn/30 bg-warn/[0.07] px-2 py-0.5 text-2xs font-medium text-warn"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-warn" aria-hidden="true" />
          演示模式
        </span>
      </div>
    </header>

    <main class="md:pl-60">
      <div class="mx-auto max-w-7xl px-4 pb-28 pt-6 md:px-8 md:pb-12 md:pt-8">
        <RouterView v-slot="{ Component }">
          <Transition name="fade-slide" mode="out-in">
            <component :is="Component" />
          </Transition>
        </RouterView>
      </div>
    </main>

    <nav class="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface md:hidden" aria-label="管理导航">
      <div class="grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          class="flex min-h-[56px] flex-col items-center justify-center gap-1 text-2xs transition-colors"
          :class="isActive(item.to) ? 'font-medium text-ink' : 'text-ink-faint'"
        >
          <component :is="item.icon" class="h-5 w-5" aria-hidden="true" />
          <span>{{ item.title }}</span>
        </RouterLink>
      </div>
    </nav>

    <AdminToasts />
  </div>
</template>
