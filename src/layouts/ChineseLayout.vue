<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { MobileNav } from 'xiaobo-ui'
import { useMock } from '@/lib/mode'
import { mobileNavItems, navGroups } from '@/lib/nav'
import { fetchTodayBundle } from '@/api/today'
import { useCoachStore } from '@/stores/coach'
import { useStudyStore } from '@/stores/study'
import { useUserStore } from '@/stores/user'
import AccountMenu from '@/components/AccountMenu.vue'
import DemoBanner from '@/components/DemoBanner.vue'
import CoachLauncher from '@/components/coach/CoachLauncher.vue'
import CoachDrawer from '@/components/coach/CoachDrawer.vue'
import { contextFromRoute } from '@/components/coach/context'
import ChineseScrollSidebar from '@/views/chinese/ChineseScrollSidebar.vue'
import { pageTransitionName } from '@/layouts/pageTransition'
import '@/views/chinese/chinese-platform.css'

const route = useRoute()
const coach = useCoachStore()
const study = useStudyStore()
const userStore = useUserStore()
const mobileNavExpanded = ref(false)

const hideCoachLauncher = computed(() =>
  route.path === '/chinese/coach'
  || route.path === '/chinese/composition'
  || route.path.startsWith('/chinese/composition/')
  || route.path === '/chinese/dictation'
  || route.path.startsWith('/chinese/dictation/'),
)

onMounted(() => {
  if (useMock) return
  void userStore.loadProfile().catch((err) => console.error('[chinese layout] 档案加载失败:', err))
  void fetchTodayBundle()
    .then((bundle) => study.setStreak(bundle.streak))
    .catch((err) => {
      if (err instanceof Error && err.name === 'AbortError') return
      console.error('[chinese layout] 连续天数加载失败:', err)
    })
})

function openCoach() {
  coach.openDrawer(contextFromRoute(route))
}
</script>

<template>
  <div class="chinese-platform chinese-shell min-h-screen bg-paper">
    <ChineseScrollSidebar />

    <header class="sticky top-0 z-20 border-b border-line bg-paper">
      <div class="chinese-shell-header mx-auto flex max-w-[96rem] items-center justify-between gap-3 px-5 md:px-12 lg:px-14">
        <RouterLink to="/" class="inline-flex items-center gap-2 font-display text-lg font-medium text-ink" aria-label="拾级首页">
          <span class="flex h-5 items-end gap-0.5 pb-0.5" aria-hidden="true">
            <span class="h-1.5 w-1 rounded-xs bg-brand" />
            <span class="h-2.5 w-1 rounded-xs bg-brand" />
            <span class="h-4 w-1 rounded-xs bg-brand" />
          </span>
          拾级
        </RouterLink>
        <RouterLink
          to="/chinese"
          class="hidden rounded-full px-2.5 py-1 text-xs text-ink-faint transition-colors hover:text-chinese sm:inline-flex"
          aria-label="返回语文首页"
        >语文学习</RouterLink>
        <AccountMenu class="ml-auto" :subtitle="`连续学习 ${study.streak} 天`" />
      </div>
    </header>

    <main class="chinese-shell-main mx-auto max-w-[96rem] px-5 pb-24 pt-6 md:px-12 md:pb-16 md:pt-7 lg:px-14">
      <DemoBanner />
      <RouterView v-slot="{ Component }">
        <Transition :name="pageTransitionName" mode="out-in">
          <component :is="Component" />
        </Transition>
      </RouterView>
    </main>

    <MobileNav
      :items="mobileNavItems"
      :groups="navGroups"
      :suspended="coach.drawerOpen"
      @expanded-change="mobileNavExpanded = $event"
    />
    <div :class="mobileNavExpanded || hideCoachLauncher ? 'hidden md:block' : ''">
      <CoachLauncher :expanded="coach.drawerOpen" @open="openCoach" />
    </div>
    <CoachDrawer />
  </div>
</template>

<style scoped>
.chinese-shell {
  --chinese-rod-space: 2.75rem;
}

.chinese-shell-header {
  height: 3rem;
}

.chinese-shell-main {
  padding-left: calc(var(--chinese-rod-space) + 1.25rem);
}

@media (min-width: 48rem) {
  .chinese-shell-main {
    padding-left: calc(var(--chinese-rod-space) + 3rem);
  }
}

@media (min-width: 64rem) {
  .chinese-shell-main {
    padding-left: calc(var(--chinese-rod-space) + 3.5rem);
  }
}

@media (prefers-reduced-motion: reduce) {
  .chinese-shell-main {
    transition: none;
  }
}
</style>
