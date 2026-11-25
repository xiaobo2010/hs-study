<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import EssayWorkspace from './EssayWorkspace.vue'
import OutlineWorkspace from './OutlineWorkspace.vue'
import WenshuEssayLibrary from './WenshuEssayLibrary.vue'
import WenshuLangUp from './WenshuLangUp.vue'
import WenshuParse from './WenshuParse.vue'
import WenshuPassages from './WenshuPassages.vue'
import WenshuPractice from './WenshuPractice.vue'
import WenshuQuestions from './WenshuQuestions.vue'
import WenshuRewrite from './WenshuRewrite.vue'
import WenshuWorkbench from './WenshuWorkbench.vue'
import SubjectEntryCards from './SubjectEntryCards.vue'
import WenshuDirectory from './WenshuDirectory.vue'
import { wenshuToast, useWenshuMe } from './wenshuStore'
import { findWenshuDirItem, type WenshuViewName } from './wenshuNav'
import { useUiStore } from '@/stores/ui'

defineProps<{ mode?: 'essay' | 'outline' }>()

const route = useRoute()
const router = useRouter()
const ui = useUiStore()
const { state: me, overwriteWithLocal, useRemoteDiscardLocal } = useWenshuMe()

const NAMES: WenshuViewName[] = ['home', 'essays', 'passages', 'cards', 'questions', 'practice', 'langup', 'rewrite', 'parse', 'mine']

const current = computed<WenshuViewName>(() => {
  const w = route.query.w
  return typeof w === 'string' && (NAMES as string[]).includes(w) ? w as WenshuViewName : 'home'
})

const meta = computed(() => findWenshuDirItem(current.value))

watch(current, (w) => {
  const { w: _drop, ...rest } = route.query
  if (w === 'cards') {
    void router.replace({ path: '/chinese/materials', query: rest })
  } else if (w === 'mine') {
    void router.replace({ path: '/library', query: { ...rest, tab: 'practice' } })
  }
}, { immediate: true })
</script>

<template>
  <div class="min-w-0">
    <Transition name="fade" mode="out-in">
      <EssayWorkspace v-if="mode === 'essay'" />
      <OutlineWorkspace v-else-if="mode === 'outline'" />
      <div v-else class="min-w-0">
        <div class="lg:flex lg:items-start lg:gap-8">
          <WenshuDirectory :current="current" class="mb-5 lg:mb-0 lg:w-60 lg:shrink-0" :class="ui.sidebarCollapsed ? 'md:hidden' : ''" />

          <div class="min-w-0 flex-1">
            <header v-if="current !== 'home' && meta" class="mb-4 min-w-0">
              <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">{{ meta.group }}</p>
              <h1 class="mt-1 break-words font-display text-2xl font-medium leading-snug text-ink">{{ meta.item.title }}</h1>
              <p class="mt-1 break-words text-sm leading-6 text-ink-soft">{{ meta.item.desc }}</p>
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

            <Transition name="fade" mode="out-in">
              <WenshuWorkbench v-if="current === 'home'" />
              <WenshuEssayLibrary v-else-if="current === 'essays'" />
              <WenshuPassages v-else-if="current === 'passages'" />
              <WenshuQuestions v-else-if="current === 'questions'" />
              <WenshuPractice v-else-if="current === 'practice'" />
              <WenshuLangUp v-else-if="current === 'langup'" />
              <WenshuRewrite v-else-if="current === 'rewrite'" />
              <WenshuParse v-else-if="current === 'parse'" />
            </Transition>
          </div>
        </div>

        <SubjectEntryCards class="mt-10" />
      </div>
    </Transition>

    <Transition name="fade">
      <div
        v-if="wenshuToast.on"
        class="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full bg-ink px-4 py-2 text-sm text-white shadow-pop"
        role="status"
      >{{ wenshuToast.message }}</div>
    </Transition>
  </div>
</template>
