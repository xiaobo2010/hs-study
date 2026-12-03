<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import EssayWorkspace from './EssayWorkspace.vue'
import WenshuEssayLibrary from './WenshuEssayLibrary.vue'
import WenshuLangUp from './WenshuLangUp.vue'
import WenshuPassages from './WenshuPassages.vue'
import WenshuPractice from './WenshuPractice.vue'
import WenshuQuestions from './WenshuQuestions.vue'
import WenshuRecap from './WenshuRecap.vue'
import WenshuWorkbench from './WenshuWorkbench.vue'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import { useWenshuLibrary } from './wenshuApi'
import { wenshuToast, useWenshuMe } from './wenshuStore'
import { essayFlowRedirect, findWenshuDirItem, normalizeWenshuView, type WenshuViewName } from './wenshuNav'
import { findRecapTask, recapTaskFromQuery } from './recapTasks'

const props = defineProps<{ mode?: 'essay' }>()

const route = useRoute()
const router = useRouter()
const { state: me, overwriteWithLocal, useRemoteDiscardLocal } = useWenshuMe()

const current = computed<WenshuViewName>(() => normalizeWenshuView(route.query.w) ?? 'home')
const { state: library, ensure } = useWenshuLibrary()
const usesSharedLibrary = computed(() => ['questions', 'essays', 'passages'].includes(current.value))
const waitingForLibrary = computed(() => usesSharedLibrary.value && library.loading && !library.loaded)

watch([current, () => props.mode], () => {
  if (props.mode !== 'essay' && usesSharedLibrary.value) void ensure()
}, { immediate: true, flush: 'sync' })

const header = computed<{ group: string; title: string; desc: string } | null>(() => {
  const item = findWenshuDirItem(current.value)
  if (current.value !== 'recap' || !item) {
    return item ? { group: item.group, title: item.item.title, desc: item.item.desc } : null
  }
  const task = findRecapTask(recapTaskFromQuery(route.query))
  if (!task) {
    return {
      group: item.group,
      title: item.item.title,
      desc: '结构与语言的 AI 体检和改写；按任务进入，只显示这一页的操作。',
    }
  }
  return { group: '写作复盘', title: task.title, desc: task.desc }
})

const historyTab = computed(() => route.query.tab === 'history')

watch(
  () => [props.mode, historyTab.value] as const,
  () => {
    if (props.mode === 'essay' && !historyTab.value) void router.replace(essayFlowRedirect(route))
  },
  { immediate: true },
)

watch(current, (w) => {
  const { w: _drop, ...rest } = route.query
  if (w === 'cards') {
    void router.replace({ path: '/chinese/materials', query: rest })
  } else if (w === 'mine') {
    void router.replace({ path: '/chinese/practices', query: rest })
  }
}, { immediate: true })
</script>

<template>
  <div class="min-w-0">
      <EssayWorkspace v-if="mode === 'essay' && historyTab" />
      <div v-else-if="mode !== 'essay'" class="min-w-0">
        <header v-if="current !== 'home' && header" class="mb-4 min-w-0">
          <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">{{ header.group }}</p>
          <h1 class="mt-1 break-words font-display text-2xl font-medium leading-snug text-ink">{{ header.title }}</h1>
          <p class="mt-1 break-words text-sm leading-6 text-ink-soft">{{ header.desc }}</p>
        </header>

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

        <Transition name="study-load" mode="out-in" :css="!waitingForLibrary">
          <ChineseOvenLoader v-if="waitingForLibrary" class="card" />
          <div v-else class="min-w-0">
            <WenshuWorkbench v-if="current === 'home'" />
            <WenshuEssayLibrary v-else-if="current === 'essays'" />
            <WenshuPassages v-else-if="current === 'passages'" />
            <WenshuQuestions v-else-if="current === 'questions'" />
            <WenshuPractice v-else-if="current === 'practice'" />
            <WenshuLangUp v-else-if="current === 'langup'" />
            <WenshuRecap v-else-if="current === 'recap'" />
          </div>
        </Transition>
      </div>

    <Transition name="fade">
      <div
        v-if="wenshuToast.on"
        class="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full bg-ink px-4 py-2 text-sm text-surface shadow-pop"
        role="status"
      >{{ wenshuToast.message }}</div>
    </Transition>
  </div>
</template>
