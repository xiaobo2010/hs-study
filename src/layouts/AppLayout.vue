<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { ShieldCheck } from 'lucide-vue-next'
import { AppSidebar, MobileNav } from 'xiaobo-ui'
import type { SidebarUser } from 'xiaobo-ui'
import type { PlanKey } from '@/types/admin'
import { mobileNavItems, navGroups } from '@/lib/nav'
import { useMock } from '@/lib/mode'
import { fetchTodayBundle } from '@/api/today'
import { fetchSponsorStatus } from '@/api/sponsor'
import { useCoachStore } from '@/stores/coach'
import { useAuthStore } from '@/stores/auth'
import { useStudyStore } from '@/stores/study'
import { useUserStore } from '@/stores/user'
import DemoBanner from '@/components/DemoBanner.vue'
import CoachLauncher from '@/components/coach/CoachLauncher.vue'
import CoachDrawer from '@/components/coach/CoachDrawer.vue'
import { contextFromRoute } from '@/components/coach/context'

const route = useRoute()
const coach = useCoachStore()
const auth = useAuthStore()
const study = useStudyStore()
const userStore = useUserStore()
const plan = ref<PlanKey | null>(null)

// 档位徽章：owner 直接来自 session 角色；学生档位来自 GET /sponsor/status 的 effectivePlan，
// 拉取失败则不展示，不伪造默认值
const planBadges: Record<PlanKey, { text: string; class: string }> = {
  owner: { text: 'owner', class: 'bg-ink text-white' },
  premium: { text: '赞助档', class: 'bg-brand/10 text-brand' },
  free: { text: '免费档', class: 'bg-ink/[0.06] text-ink-soft' },
}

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
    // 侧栏真实数据：档案摘要来自 GET /profile，连续天数来自 today bundle；失败记录可见错误，不静默吞掉
    void userStore.loadProfile().catch((err) => console.error('[layout] 档案加载失败:', err))
    void fetchTodayBundle()
      .then((bundle) => study.setStreak(bundle.streak))
      .catch((err) => console.error('[layout] 连续天数加载失败:', err))
  }
})

const sidebarUser = computed<SidebarUser>(() => {
  // 用户名来自 auth session；mock 模式为演示会话身份
  const name = userStore.profile.nickname || auth.user?.name || auth.user?.username
  const builtinAvatars = ['拾', '学', '思', '恒', '进', '星']
  const avatarSource = userStore.profile.avatarUrl
  const builtinIndex = /^builtin:avatar-([1-6])$/.exec(avatarSource)?.[1]
  const avatar = builtinIndex ? builtinAvatars[Number(builtinIndex) - 1] : name?.charAt(0) || '学'
  const avatarUrl = avatarSource && !avatarSource.startsWith('builtin:') ? avatarSource : undefined
  // 档案摘要「年级 · 省份」来自 profile；后端没有的字段不拼接、不伪造
  const line1 = name || userStore.gradeSummary || '学习档案待完善'
  const badgeInfo = plan.value !== null && plan.value !== 'owner' ? planBadges[plan.value] : null
  return {
    avatar,
    avatarUrl,
    line1,
    line2: `连续学习 ${study.streak} 天`,
    badge: badgeInfo?.text,
    badgeClass: badgeInfo?.class,
  }
})

function openCoach() {
  coach.openDrawer(contextFromRoute(route))
}
</script>

<template>
  <div class="min-h-screen bg-paper">
    <AppSidebar
      class="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col md:flex"
      :groups="groups"
      :user="sidebarUser"
      tagline="高中生 AI 学习助手"
    />
    <main class="md:pl-64">
      <div
        class="mx-auto max-w-6xl px-5 pt-7 md:px-12 md:pb-16 md:pt-10 lg:px-14"
        :class="
          route.name === 'coach'
            ? 'h-[calc(100dvh_-_env(safe-area-inset-bottom)_-_4.5rem)] overflow-hidden pb-0 md:h-auto md:overflow-visible'
            : 'pb-24'
        "
      >
        <DemoBanner />
        <RouterView v-slot="{ Component }">
          <Transition name="fade-slide" mode="out-in">
            <component :is="Component" />
          </Transition>
        </RouterView>
      </div>
    </main>
    <MobileNav :items="mobileNavItems" />
    <CoachLauncher v-if="route.name !== 'coach'" :expanded="coach.drawerOpen" @open="openCoach" />
    <CoachDrawer />
  </div>
</template>
