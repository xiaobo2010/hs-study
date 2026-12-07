<script setup lang="ts">
import { ref, computed } from 'vue'
import { useRouter, useRoute, RouterView, type RouteLocationRaw } from 'vue-router'
import { ArrowLeft, Menu } from '@lucide/vue'
import ChineseWorkspaceNav from './ChineseWorkspaceNav.vue'
import { findCurrentNavItem } from './chineseWorkspaceNav'
import { isRecapTaskQuery, recapBackTarget, RECAP_BACK_LABEL } from './recapTasks'
import { wenshuToast } from './wenshuStore'
import './chinese-workspace.css'

const router = useRouter()
const route = useRoute()

const navOpen = ref(false)

const backDestination = computed<RouteLocationRaw | null>(() => {
  const path = route.path
  const query = route.query

  if (path === '/chinese/materials/new') {
    return { path: '/chinese/materials' }
  }

  if (path === '/chinese/materials' && query.item) {
    const { item: _, ...listQuery } = query
    return { path, query: { ...listQuery, tab: 'mine' } }
  }

  if (path === '/chinese/materials' && query.card) {
    const { card: _, ...listQuery } = query
    return { path, query: listQuery }
  }

  if (path === '/chinese/materials' && query.tab) {
    return { path: '/chinese/materials' }
  }

  if (path === '/chinese/dictation/review' || path === '/chinese/dictation/due') {
    return { path: '/chinese/dictation' }
  }

  if (path === '/chinese/composition' && query.w === 'questions' && query.question) {
    const { question: _, ...listQuery } = query
    return { path, query: listQuery }
  }

  if (path === '/chinese/composition' && query.w === 'essays' && query.essay) {
    const { essay: _, ...listQuery } = query
    return { path, query: listQuery }
  }

  if (path === '/chinese/composition' && query.w === 'passages' && query.pass) {
    const { pass: _, ...listQuery } = query
    return { path, query: listQuery }
  }

  // 复盘任务页只回到复盘任务首页，保留 from 等来源；不能掉回旧的整块复盘界面。
  if (path === '/chinese/composition' && query.w === 'recap' && isRecapTaskQuery(query)) {
    return recapBackTarget(query)
  }

  if (path === '/chinese/composition/outline') {
    return { path: '/chinese', query: {} }
  }

  if (path === '/chinese/composition' && query.w) {
    return { path: '/chinese', query: {} }
  }

  if (path === '/chinese/coach' && typeof query.from === 'string' && /^\/chinese(?:\/|\?|#|$)/.test(query.from)) {
    const resolved = router.resolve(query.from)
    if (resolved.meta.chineseWorkspace && resolved.name !== 'chinese-coach') return resolved.fullPath
  }

  if (path === '/chinese') {
    return { path: '/' }
  }

  if (path.startsWith('/chinese/') && path !== '/chinese') {
    return { path: '/chinese', query: {} }
  }

  return null
})

const showBack = computed(() => backDestination.value !== null)

function goBack() {
  const dest = backDestination.value
  if (!dest) return
  const target = router.resolve(dest)
  // 兜底：内容页的返回目标必须仍在语文工作区内，避免掉到已下线的旧页面或被通配路由送回首页。
  if (route.path !== '/chinese' && !target.meta.chineseWorkspace) {
    void router.push('/chinese')
    return
  }
  void router.push(dest)
}

const backLabel = computed(() => {
  const path = route.path
  if (path === '/chinese/materials/new') return '返回素材库'
  if (path === '/chinese/materials' && (route.query.item || route.query.card)) return '返回素材库'
  if (path.startsWith('/chinese/dictation/')) return '返回默写训练'
  if (path === '/chinese/composition' && route.query.w === 'questions' && route.query.question) return '返回题目列表'
  if (path === '/chinese/composition' && route.query.w === 'essays' && route.query.essay) return '返回范文库'
  if (path === '/chinese/composition' && route.query.w === 'passages' && route.query.pass) return '返回语段库'
  if (path === '/chinese/composition' && route.query.w === 'recap' && isRecapTaskQuery(route.query)) return RECAP_BACK_LABEL
  if (path === '/chinese/composition/essay') return '返回语文空间'
  if (path === '/chinese/composition/outline') return '返回语文空间'
  if (path === '/chinese/composition') return '返回语文空间'
  if (path === '/chinese/coach') return '返回'
  if (path === '/chinese') return '返回主页'
  return '返回'
})

const pageTitle = computed(() => {
  const path = route.path
  const query = route.query as Record<string, string>
  const item = findCurrentNavItem(path, query)
  return item?.label || '语文空间'
})

function openNav() {
  navOpen.value = true
}

function closeNav() {
  navOpen.value = false
}
</script>

<template>
  <div class="chinese-workspace">
    <div class="chinese-shell-header">
      <button
        v-if="showBack"
        type="button"
        class="chinese-shell-back"
        :aria-label="backLabel"
        @click="goBack"
      >
        <ArrowLeft :size="20" />
      </button>

      <div class="chinese-shell-title">
        {{ pageTitle }}
      </div>

      <slot name="header-end" />

      <button
        type="button"
        class="chinese-shell-menu-btn"
        aria-label="打开导航菜单"
        :aria-expanded="navOpen"
        @click="openNav"
      >
        <Menu :size="20" />
      </button>
    </div>

    <main class="chinese-shell-content">
      <RouterView />
    </main>

    <Transition name="fade">
      <div
        v-if="wenshuToast.on"
        class="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full bg-ink px-4 py-2 text-sm text-surface shadow-pop"
        role="status"
      >{{ wenshuToast.message }}</div>
    </Transition>

    <ChineseWorkspaceNav :open="navOpen" @close="closeNav" />
  </div>
</template>
