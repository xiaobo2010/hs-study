<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ArrowLeft, Bot, ChartColumnBig, ClipboardCheck, Files, LibraryBig, ScrollText, Ticket, UsersRound } from 'lucide-vue-next'
import { AppSidebar, type NavGroup } from 'xiaobo-ui'
import AccountMenu from '@/components/AccountMenu.vue'
import AdminToasts from '@/components/admin/AdminToasts.vue'
import { useMock } from '@/lib/mode'
import { pageTransitionName } from '@/layouts/pageTransition'
import { useUiStore } from '@/stores/ui'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const ui = useUiStore()
const user = useUserStore()

const navItems: NavGroup['items'] = [
  { to: '/admin/users', title: '用户', icon: UsersRound },
  { to: '/admin/redeem-codes', title: '兑换码', icon: Ticket },
  { to: '/admin/usage', title: '用量', icon: ChartColumnBig },
  { to: '/admin/content', title: '审核', icon: ClipboardCheck },
  { to: '/admin/ai-service', title: 'AI 服务', icon: Bot },
  { to: '/admin/resources', title: '公共资源库', icon: LibraryBig },
  { to: '/admin/references', title: '共享资料', icon: Files },
  { to: '/admin/audit', title: '审计日志', icon: ScrollText },
]

const navGroups: NavGroup[] = [{ label: '管理导航', key: 'brand', items: navItems }]

onMounted(() => {
  window.addEventListener('resize', revealActiveNav)
  if (!useMock && !user.serverProfile) {
    void user.loadProfile().catch((err) => console.error('[admin layout] 档案加载失败:', err))
  }
})

onBeforeUnmount(() => window.removeEventListener('resize', revealActiveNav))

function isActive(to: string) {
  return route.path === to || route.path.startsWith(`${to}/`)
}

function revealActiveNav() {
  void nextTick(() => {
    const nav = document.querySelector('[data-admin-mobile-nav]')
    const target = nav?.contains(document.activeElement) ? document.activeElement : nav?.querySelector('[aria-current="page"]')
    target?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  })
}

watch(() => route.path, revealActiveNav, { immediate: true })
</script>

<template>
  <div class="shell-layout min-h-screen bg-paper" :data-sidebar-collapsed="ui.sidebarCollapsed">
    <AppSidebar
      class="shell-sidebar fixed inset-y-0 left-0 z-40 hidden flex-col md:flex"
      :groups="navGroups"
      :collapsed="ui.sidebarCollapsed"
      brand-to="/admin"
      tagline="运营台"
      nav-label="管理导航"
      @toggle="ui.toggleSidebar()"
    >
      <template #footer>
        <RouterLink
          to="/"
          class="flex min-h-10 items-center gap-3 rounded-lg px-3 text-sm text-ink-soft transition-colors hover:bg-surface hover:text-ink"
          :class="ui.sidebarCollapsed ? 'justify-center' : ''"
          :aria-label="ui.sidebarCollapsed ? '返回学生端' : undefined"
          :title="ui.sidebarCollapsed ? '返回学生端' : undefined"
        >
          <ArrowLeft class="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
          <span v-if="!ui.sidebarCollapsed" class="truncate">返回学生端</span>
        </RouterLink>
      </template>
    </AppSidebar>

    <header class="shell-content sticky top-0 z-20 border-b border-line bg-paper">
      <div class="shell-header mx-auto flex max-w-[96rem] items-center gap-2.5 px-4 md:px-8">
        <div class="flex min-w-0 items-center gap-2.5">
          <span class="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-brand/10 font-display text-sm font-medium text-brand md:hidden" aria-hidden="true">拾</span>
          <p class="whitespace-nowrap font-display text-base font-medium text-ink"><span class="md:hidden">拾级 · </span>运营台</p>
        </div>
        <span v-if="useMock" class="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-warn/30 bg-warn/[0.07] px-2 py-0.5 text-2xs font-medium text-warn" title="演示模式">
          <span class="h-1.5 w-1.5 rounded-full bg-warn" aria-hidden="true" />
          <span class="min-[361px]:hidden">演示</span>
          <span class="hidden min-[361px]:inline">演示模式</span>
        </span>
        <AccountMenu class="ml-auto" />
      </div>
    </header>

    <main class="shell-content">
      <div class="mx-auto max-w-[96rem] px-4 pb-28 pt-6 md:px-8 md:pb-12 md:pt-8">
        <RouterView v-slot="{ Component }">
          <Transition :name="pageTransitionName" mode="out-in">
            <component :is="Component" />
          </Transition>
        </RouterView>
      </div>
    </main>

    <nav class="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface md:hidden" aria-label="管理导航" aria-describedby="admin-mobile-nav-hint">
      <p id="admin-mobile-nav-hint" class="px-3 pt-1 text-center text-2xs text-ink-faint">左右滑动查看全部入口</p>
      <div data-admin-mobile-nav class="flex overflow-x-auto overscroll-x-contain pb-[env(safe-area-inset-bottom)]">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          class="flex min-h-16 w-[4.5rem] shrink-0 flex-col items-center justify-center gap-1 px-1 py-2 text-center text-2xs transition-colors"
          :class="isActive(item.to) ? 'font-medium text-ink' : 'text-ink-faint'"
          @focus="revealActiveNav"
        >
          <component :is="item.icon" class="h-5 w-5" aria-hidden="true" />
          <span class="whitespace-nowrap leading-4">{{ item.title }}</span>
        </RouterLink>
      </div>
    </nav>

    <AdminToasts />
  </div>
</template>

<style scoped>
[data-admin-mobile-nav] {
  scrollbar-width: none;
  -ms-overflow-style: none;
}

[data-admin-mobile-nav]::-webkit-scrollbar {
  display: none;
}
</style>
