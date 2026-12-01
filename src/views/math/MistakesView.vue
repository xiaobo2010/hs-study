<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, CheckCircle2, CircleDashed, RefreshCw, Sparkles } from '@lucide/vue'
import { useRoute } from 'vue-router'
import type { MistakeItem, MistakeStatus } from '@/mock/types'
import { ApiError } from '@/api/client'
import { fetchMistakes, masteredMistake, type MistakeFilters } from '@/api/math'
import { mistakeKnowledges, mistakeTypes } from '@/mock/math'
import { useMock } from '@/lib/mode'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useCoachStore } from '@/stores/coach'
import { questionCoachDraft } from '@/views/questionCoachDraft'

const route = useRoute()
const coach = useCoachStore()

const loading = ref(true)
const list = ref<MistakeItem[]>([])
const knowledge = ref('all')
const errorType = ref('all')
const status = ref<'all' | MistakeStatus>(route.query.status === 'mastered' ? 'mastered' : 'all')

const loadError = ref<ApiError | null>(null)
const actionError = ref('')
const masteredNote = ref('')
const masteredMarked = ref<string[]>([])
const markingId = ref<string | null>(null)
const reviewId = computed(() => typeof route.query.review === 'string' ? route.query.review : '')
const reviewSnapshot = ref<MistakeItem>()
const review = computed(() => list.value.find((item) => item.id === reviewId.value)
  ?? (reviewSnapshot.value?.id === reviewId.value ? reviewSnapshot.value : undefined))

const knowledgeOptions = ref<string[]>([])
const errorTypeOptions = ref<string[]>([])
let loadSequence = 0
let alive = true
onBeforeUnmount(() => { alive = false; loadSequence++ })

function toApiError(error: unknown, code: string, message: string): ApiError {
  return error instanceof ApiError ? error : new ApiError(code, message, 0)
}

function absorbOptions(items: MistakeItem[]) {
  for (const m of items) {
    if (m.knowledge && !knowledgeOptions.value.includes(m.knowledge)) {
      knowledgeOptions.value = [...knowledgeOptions.value, m.knowledge]
    }
    if (m.errorType && !errorTypeOptions.value.includes(m.errorType)) {
      errorTypeOptions.value = [...errorTypeOptions.value, m.errorType]
    }
  }
}

watch(review, (item) => {
  if (item) reviewSnapshot.value = item
})

function askCoach(item: MistakeItem) {
  const content = [item.stem && `题目：${item.stem}`, item.knowledge && `考点：${item.knowledge}`, item.errorType && `已记录的错因：${item.errorType}`].filter(Boolean).join('\n')
  if (!content) return
  void coach.openWithContext({ subject: 'math', title: `错题复盘 · ${(item.knowledge || '数学').slice(0, 100)} · ${item.id}`, source: route.fullPath, content },
    questionCoachDraft('请帮我复盘这道错题，引导我先找到关键条件和容易出错的一步。', content))
}

async function reload() {
  const sequence = ++loadSequence
  loading.value = true
  loadError.value = null
  try {
    const filters: MistakeFilters = {}
    if (!useMock) {
      if (knowledge.value !== 'all') filters.knowledge = knowledge.value
      if (errorType.value !== 'all') filters.errorType = errorType.value
      if (status.value !== 'all') filters.status = status.value
    }
    const items = await fetchMistakes(filters)
    if (sequence !== loadSequence) return
    list.value = items
    if (!useMock) absorbOptions(items)
  } catch (error) {
    if (sequence === loadSequence) loadError.value = toApiError(error, 'mistakes_load_failed', '错题加载失败')
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

onMounted(() => {
  void reload()
})

if (!useMock) {
  watch([knowledge, errorType, status], () => {
    void reload()
  })
}

const knowledgeChips = computed(() => (useMock ? mistakeKnowledges : knowledgeOptions.value))
const errorTypeChips = computed(() => (useMock ? mistakeTypes : errorTypeOptions.value))

const filtered = computed(() =>
  list.value.filter(
    (m) =>
      (knowledge.value === 'all' || m.knowledge === knowledge.value) &&
      (errorType.value === 'all' || m.errorType === errorType.value) &&
      (status.value === 'all' || m.status === status.value),
  ),
)

const statusMeta: Record<MistakeStatus, { label: string; cls: string }> = {
  unmastered: { label: '未掌握', cls: 'bg-danger/10 text-danger' },
  learning: { label: '巩固中', cls: 'bg-warn/10 text-warn' },
  mastered: { label: '已掌握', cls: 'bg-success/10 text-success' },
}

const statusFilters: { key: 'all' | MistakeStatus; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'unmastered', label: '未掌握' },
  { key: 'learning', label: '巩固中' },
  { key: 'mastered', label: '已掌握' },
]

function isMarked(id: string) {
  return masteredMarked.value.includes(id)
}

async function markMastered(id: string) {
  if (useMock) {
    const item = list.value.find((m) => m.id === id)
    if (item) {
      item.status = item.status === 'mastered' ? 'learning' : 'mastered'
    }
    return
  }
  if (markingId.value !== null) return
  markingId.value = id
  actionError.value = ''
  try {
    const out = await masteredMistake(id)
    if (!alive) return
    if (!isMarked(id)) masteredMarked.value = [...masteredMarked.value, id]
    masteredNote.value = out.note
    await reload()
  } catch (error) {
    if (!alive) return
    const e = toApiError(error, 'mastered_failed', '标记失败')
    actionError.value = `${e.code}：${e.message}`
  } finally {
    markingId.value = null
  }
}
</script>

<template>
  <div class="mx-auto max-w-[960px] space-y-5 pb-7">
    <StudyWorkspaceHeader
      eyebrow="数学 · 错题本"
      :title="reviewId ? '错题复盘' : '错题本'"
      :description="reviewId ? '先回想当时的思路，再对照错因，确认这次能独立解出。' : '按知识点、错因或掌握状态找题，打开一道题单独复盘。'"
      subject="math"
      artwork="/workspace-art/daily.webp"
      :back-to="reviewId ? '/math/mistakes' : '/'"
      :back-label="reviewId ? '返回错题本' : '今日学习'"
    >
      <button v-if="review && (review.stem || review.knowledge || review.errorType)" type="button" class="btn-ghost mt-2 min-h-11" @click="askCoach(review)"><Sparkles class="h-4 w-4" />请教这一题</button>
    </StudyWorkspaceHeader>

    <p v-if="masteredNote" class="mb-4 text-sm text-success" role="status">{{ masteredNote }}</p>
    <p v-if="actionError" class="mb-4 text-sm text-danger" role="alert">{{ actionError }}</p>
    <div v-if="loadError" class="card mb-4 p-5" role="alert">
      <p class="text-sm text-danger">{{ loadError.message }}</p>
      <button type="button" class="btn-ghost mt-3 min-h-11" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button>
    </div>

    <section v-if="review" class="card p-5 sm:p-8" aria-label="错题复盘">
      <div class="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-ink-soft">
        <span class="chip" :class="statusMeta[review.status].cls">{{ statusMeta[review.status].label }}</span>
        <span v-if="review.knowledge">{{ review.knowledge }}</span>
        <span v-if="review.errorType">{{ review.errorType }}</span>
        <span>{{ review.date }} 收录</span>
      </div>
      <p class="max-w-[65ch] whitespace-pre-wrap break-words text-lg leading-8 text-ink">{{ review.stem || '这道错题没有可显示的题面。' }}</p>
      <details v-if="review.analysis" :key="review.id" class="mt-5 border-y border-line">
        <summary class="min-h-11 cursor-pointer py-3 text-sm font-medium text-ink">展开错因分析</summary>
        <p class="max-w-[65ch] whitespace-pre-wrap break-words pb-4 text-[15px] leading-7 text-ink-soft">{{ review.analysis }}</p>
      </details>
      <div class="mt-6">
        <button v-if="useMock || review.status !== 'mastered' || isMarked(review.id)" type="button" class="btn-brand min-h-11 w-full sm:w-auto" :disabled="!useMock && (markingId !== null || isMarked(review.id))" @click="markMastered(review.id)">
          <component :is="review.status === 'mastered' || isMarked(review.id) ? CheckCircle2 : CircleDashed" class="h-4 w-4" />
          {{ markingId === review.id ? '记录中…' : isMarked(review.id) ? '已记录掌握信号' : review.status === 'mastered' ? '撤销掌握标记' : '标记已掌握' }}
        </button>
      </div>
    </section>

    <template v-else>
      <section v-if="!reviewId" class="mb-5 grid gap-3 rounded-xl border border-line bg-surface p-4 sm:grid-cols-3" aria-label="错题筛选">
        <label class="min-w-0 text-sm text-ink-soft">知识点
          <select v-model="knowledge" class="input mt-1 min-h-11"><option value="all">全部</option><option v-for="k in knowledgeChips" :key="k" :value="k">{{ k }}</option></select>
        </label>
        <label class="min-w-0 text-sm text-ink-soft">错误类型
          <select v-model="errorType" class="input mt-1 min-h-11"><option value="all">全部</option><option v-for="t in errorTypeChips" :key="t" :value="t">{{ t }}</option></select>
        </label>
        <label class="min-w-0 text-sm text-ink-soft">掌握状态
          <select v-model="status" class="input mt-1 min-h-11"><option v-for="s in statusFilters" :key="s.key" :value="s.key">{{ s.label }}</option></select>
        </label>
      </section>
      <Transition name="study-load" mode="out-in">
      <p v-if="loading" class="card p-6 text-sm text-ink-soft" role="status">正在加载错题…</p>
      <div v-else-if="!loadError">
        <p v-if="reviewId" class="card p-6 text-sm leading-7 text-ink-soft" role="status">当前列表里找不到这道错题。返回错题本可重新筛选。</p>
        <p v-else-if="filtered.length === 0" class="card p-6 text-sm leading-7 text-ink-soft">{{ knowledge === 'all' && errorType === 'all' && status === 'all' ? '暂时还没有错题。' : '当前筛选条件下没有错题。' }}</p>
        <section v-else aria-label="错题列表">
          <p class="mb-3 text-sm text-ink-soft" role="status">共 {{ filtered.length }} 道错题</p>
          <FilterResults tag="ul" class="divide-y divide-line border-y border-line">
            <li v-for="item in filtered" :key="item.id">
              <RouterLink :to="{ path: '/math/mistakes', query: { review: item.id, status: item.status === 'mastered' ? 'mastered' : undefined } }" class="grid min-h-20 grid-cols-[minmax(0,1fr)_auto] items-center gap-4 rounded-lg px-3 py-4 transition-colors hover:bg-sand/35 sm:px-5">
                <div class="min-w-0">
                  <p class="line-clamp-2 break-words text-[17px] leading-7 text-ink">{{ item.stem || item.knowledge || '数学错题' }}</p>
                  <div class="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-soft">
                    <span class="chip" :class="statusMeta[item.status].cls">{{ statusMeta[item.status].label }}</span>
                    <span v-if="item.knowledge">{{ item.knowledge }}</span>
                    <span v-if="item.errorType">{{ item.errorType }}</span>
                    <span>{{ item.date }} 收录</span>
                  </div>
                </div>
                <ArrowRight class="h-4 w-4 text-ink-soft" aria-hidden="true" />
              </RouterLink>
            </li>
          </FilterResults>
        </section>
      </div>
      </Transition>
    </template>
  </div>
</template>
