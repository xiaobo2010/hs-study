<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { ShieldCheck } from '@lucide/vue'
import { AppSidebar, MobileNav } from 'xiaobo-ui'
import type { PlanKey } from '@/types/admin'
import { mobileNavItems, navGroups } from '@/lib/nav'
import { useMock } from '@/lib/mode'
import { fetchTodayBundle } from '@/api/today'
import { fetchSponsorStatus } from '@/api/sponsor'
import { useCoachStore } from '@/stores/coach'
import { useAuthStore } from '@/stores/auth'
import { useStudyStore } from '@/stores/study'
import { useUiStore } from '@/stores/ui'
import { useUserStore } from '@/stores/user'
import AccountMenu from '@/components/AccountMenu.vue'
import CoachWorkspace from '@/layouts/CoachWorkspace.vue'
import CompositionRail from '@/layouts/CompositionRail.vue'
import { compositionActiveKey } from '@/layouts/compositionRail'
import { pageTransitionName } from '@/layouts/pageTransition'
import DemoBanner from '@/components/DemoBanner.vue'
import CoachLauncher from '@/components/coach/CoachLauncher.vue'
import CoachDrawer from '@/components/coach/CoachDrawer.vue'
import { contextFromRoute } from '@/components/coach/context'

const route = useRoute()
const coach = useCoachStore()
const auth = useAuthStore()
const study = useStudyStore()
const ui = useUiStore()
const userStore = useUserStore()
const plan = ref<PlanKey | null>(null)
const isCoachPage = computed(() => route.name === 'coach')
const isChineseWorkspace = computed(() => route.meta.chineseWorkspace === true)
const mobileNavExpanded = ref(false)
const isMobileWorkspace = computed(() =>
  route.path === '/chinese/composition'
  || route.path.startsWith('/chinese/composition/')
  || route.path === '/chinese/dictation'
  || route.path.startsWith('/chinese/dictation/')
  || route.path.startsWith('/english/writing/')
  || route.path === '/english/words'
  || (route.path === '/english/practice' && Boolean(route.query.exercise))
  || (route.path === '/math/variant' && Boolean(route.query.variant))
  || (route.path === '/math/mistakes' && Boolean(route.query.review))
  || ['/chinese/materials', '/chinese/materials/new', '/math/daily', '/math/diagnose', '/math/solve', '/math/lab', '/courseware', '/library', '/english/writing', '/profile'].includes(route.path)
  || route.path.startsWith('/courseware/'),
)
const mobileSubjectGroups = navGroups.filter((group) => group.key !== 'brand' || group.label === '学习工具')
const useCompositionRail = computed(() => Boolean(compositionActiveKey(route)))

const planBadges: Record<Exclude<PlanKey, 'owner'>, { text: string; class: string }> = {
  ultra: { text: 'Pro', class: 'bg-brand/10 text-brand' },
  premium: { text: 'Plus', class: 'bg-brand/10 text-brand' },
  free: { text: 'Basic', class: 'bg-ink/[0.06] text-ink-soft' },
}

const badge = computed(() => plan.value && plan.value !== 'owner' ? planBadges[plan.value] : null)

async function loadPlan() {
  try {
    await auth.loadSession()
  } catch {
    return
  }
  if (auth.isOwner) {
    plan.value = 'owner'
    return
  }
  try {
    plan.value = (await fetchSponsorStatus()).effectivePlan
  } catch {
    plan.value = null
  }
}

const groups = computed(() => {
  if (!auth.isOwner) return navGroups
  return navGroups.map((group) =>
    group.label === '我的'
      ? {
          ...group,
          items: [...group.items, { to: '/admin', title: '运营管理', icon: ShieldCheck }],
        }
      : group,
  )
})

onMounted(() => {
  void loadPlan()
  if (!useMock) {
    void userStore.loadProfile().catch((err) => console.error('[layout] 档案加载失败:', err))
    void fetchTodayBundle()
      .then((bundle) => study.setStreak(bundle.streak))
      .catch((err) => {
        if (err instanceof Error && err.name === 'AbortError') return
        console.error('[layout] 连续天数加载失败:', err)
      })
  }
})

function openCoach() {
  coach.openDrawer(contextFromRoute(route))
}
</script>

<template>
  <div>
    <Transition :name="pageTransitionName" mode="out-in">
      <CoachWorkspace v-if="isCoachPage">
        <RouterView v-slot="{ Component }">
          <component :is="Component" :badge="badge?.text" :badge-class="badge?.class" />
        </RouterView>
      </CoachWorkspace>
      <RouterView v-else-if="isChineseWorkspace" v-slot="{ Component }">
        <component :is="Component">
          <template #header-end>
            <AccountMenu :subtitle="`连续学习 ${study.streak} 天`" :badge="badge?.text" :badge-class="badge?.class" />
          </template>
        </component>
      </RouterView>
      <div v-else class="shell-layout min-h-screen bg-paper" :data-sidebar-collapsed="ui.sidebarCollapsed">
        <Transition name="fade">
          <CompositionRail
            v-if="useCompositionRail"
            class="shell-sidebar fixed inset-y-0 left-0 z-40 hidden flex-col md:flex"
            :collapsed="ui.sidebarCollapsed"
            @toggle="ui.toggleSidebar()"
          />
          <AppSidebar
            v-else
            class="shell-sidebar fixed inset-y-0 left-0 z-40 hidden flex-col md:flex"
            :groups="groups"
            :collapsed="ui.sidebarCollapsed"
            tagline="高中生 AI 学习助手"
            @toggle="ui.toggleSidebar()"
          />
        </Transition>
        <div class="shell-content">
          <header class="sticky top-0 z-20 border-b border-line bg-paper">
            <div class="shell-header mx-auto flex max-w-[96rem] items-center justify-between gap-3 px-5 md:px-12 lg:px-14">
              <RouterLink to="/" class="inline-flex items-center gap-2 font-display text-lg font-medium text-ink md:hidden" aria-label="拾级首页">
                <span class="flex h-5 items-end gap-0.5 pb-0.5" aria-hidden="true">
                  <span class="h-1.5 w-1 rounded-xs bg-brand" />
                  <span class="h-2.5 w-1 rounded-xs bg-brand" />
                  <span class="h-4 w-1 rounded-xs bg-brand" />
                </span>
                拾级
              </RouterLink>
              <AccountMenu class="ml-auto" :subtitle="`连续学习 ${study.streak} 天`" :badge="badge?.text" :badge-class="badge?.class" />
            </div>
          </header>
          <main class="mx-auto max-w-[96rem] px-5 pb-24 pt-6 md:px-12 md:pb-16 md:pt-7 lg:px-14">
            <DemoBanner />
            <RouterView v-slot="{ Component }">
              <Transition :name="pageTransitionName" mode="out-in">
                <component :is="Component" />
              </Transition>
            </RouterView>
          </main>
        </div>
        <MobileNav
          :items="mobileNavItems"
          :groups="mobileSubjectGroups"
          :suspended="coach.drawerOpen"
          @expanded-change="mobileNavExpanded = $event"
        />
        <div :class="mobileNavExpanded || isMobileWorkspace ? 'hidden md:block' : ''">
          <CoachLauncher :expanded="coach.drawerOpen" @open="openCoach" />
        </div>
      </div>
    </Transition>
    <CoachDrawer :chinese="isChineseWorkspace" />
  </div>
</template>
