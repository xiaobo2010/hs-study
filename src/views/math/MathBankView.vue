<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { BookOpenText, LoaderCircle, LogIn, RefreshCw, SearchX, SlidersHorizontal, Sparkles } from 'lucide-vue-next'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import { fetchBankPapers, fetchBankQuestions, type BankPaper, type BankQuestionFormat, type BankQuestionSummary } from '@/api/mathBank'
import { isSessionExpired, loginAgain } from '@/api/client'
import { difficultyLabel, toggleFilter } from '@/components/math/MathGrading'

const FORMAT_LABELS: Record<BankQuestionFormat, string> = {
  single_choice: '单选',
  multiple_choice: '多选',
  fill_blank: '填空',
  solution: '解答',
}
const FORMATS: BankQuestionFormat[] = ['single_choice', 'multiple_choice', 'fill_blank', 'solution']
const FIGURE_LABELS: Record<string, string> = { ready: '含图', pending: '图形待补', missing: '图形缺失', none: '' }

const papers = ref<BankPaper[]>([])
const items = ref<BankQuestionSummary[]>([])
const nextCursor = ref<string | null>(null)
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref(false)
const needLogin = ref(false)

const selectedYears = ref<number[]>([])
const selectedPapers = ref<string[]>([])
const selectedFormats = ref<BankQuestionFormat[]>([])
const hasFigure = ref(false)
const needsReview = ref(false)

const availablePapers = computed(() => {
  const pool = selectedYears.value.length > 0 ? papers.value.filter((paper) => selectedYears.value.includes(paper.year)) : papers.value
  return pool
})

const availableYears = computed(() => [...new Set(papers.value.map((paper) => paper.year))].sort((a, b) => b - a))

const totalQuestions = computed(() =>
  papers.value.reduce(
    (sum, paper) => sum + Object.values(paper.counts).reduce((count, value) => count + value, 0),
    0,
  ),
)
const bankEmpty = computed(() => papers.value.length === 0)
const summaryDescription = computed(() => {
  if (bankEmpty.value) return '题库尚未导入，导入后可挑题'
  const years = availableYears.value
  const span = years.length > 1 ? `${years[years.length - 1]}–${years[0]}` : String(years[0] ?? '')
  return `${span} 共 ${papers.value.length} 套、${totalQuestions.value} 题 · 答案解析提交后可见，未审核有标注`
})

const hasFilters = computed(
  () =>
    selectedYears.value.length > 0 ||
    selectedPapers.value.length > 0 ||
    selectedFormats.value.length > 0 ||
    hasFigure.value ||
    needsReview.value,
)

function query() {
  return {
    years: selectedYears.value,
    papers: selectedPapers.value.map((key) => key.split(':')[1]),
    formats: selectedFormats.value,
    hasFigure: hasFigure.value,
    needsReview: needsReview.value,
    limit: 20,
  }
}

function paperKey(paper: BankPaper): string {
  return `${paper.year}:${paper.paper}`
}

function toggleYear(year: number) {
  selectedYears.value = toggleFilter(selectedYears.value, year)
  selectedPapers.value = selectedPapers.value.filter((key) => selectedYears.value.length === 0 || selectedYears.value.includes(Number(key.split(':')[0])))
}

function togglePaper(paper: BankPaper) {
  selectedPapers.value = toggleFilter(selectedPapers.value, paperKey(paper))
}

function toggleFormat(format: BankQuestionFormat) {
  selectedFormats.value = toggleFilter(selectedFormats.value, format)
}
function clearFilters() {
  selectedYears.value = []
  selectedPapers.value = []
  selectedFormats.value = []
  hasFigure.value = false
  needsReview.value = false
}

async function load() {
  loading.value = true
  loadError.value = false
  needLogin.value = false
  items.value = []
  nextCursor.value = null
  try {
    const result = await fetchBankQuestions(query())
    items.value = result.items
    nextCursor.value = result.nextCursor
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function loadMore() {
  if (!nextCursor.value || loadingMore.value) return
  loadingMore.value = true
  try {
    const result = await fetchBankQuestions({ ...query(), cursor: nextCursor.value })
    items.value = [...items.value, ...result.items]
    nextCursor.value = result.nextCursor
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = true
  } finally {
    loadingMore.value = false
  }
}

function summaryTag(item: BankQuestionSummary): string[] {
  const tags: string[] = []
  if (item.verificationStatus !== 'verified') tags.push('未审核')
  if (item.practiceReady === false) tags.push('未完整可练')
  if (item.answerable === false) tags.push('不可作答')
  if (item.figureStatus === 'pending' || item.figureStatus === 'missing') tags.push(FIGURE_LABELS[item.figureStatus])
  if (item.needsReview) tags.push('待复核')
  if (!item.scoring.ruleKnown) tags.push('评分规则未提供')
  return tags
}

watch([selectedYears, selectedPapers, selectedFormats, hasFigure, needsReview], () => {
  void load()
})

onMounted(async () => {
  try {
    papers.value = await fetchBankPapers()
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = true
    loading.value = false
    return
  }
  await load()
})
</script>

<template>
  <div class="mx-auto max-w-[78rem] space-y-4 sm:space-y-5">
    <StudyWorkspaceHeader
      subject="math"
      eyebrow="数学 · 高考真题"
      title="真题题库"
      :description="summaryDescription"
      artwork="/workspace-art/daily.webp"
    />

    <div class="mt-3 flex flex-wrap items-center justify-end gap-2">
      <RouterLink :to="{ name: 'math-bank-intake' }" class="btn-ghost inline-flex h-10 items-center gap-1.5 px-3 text-sm">
        <Sparkles class="h-4 w-4" aria-hidden="true" />AI 找题与扩充
      </RouterLink>
      <WebSearchButton default-target="library" />
    </div>

    <section v-if="!bankEmpty" class="card p-4 sm:p-5" aria-label="筛选">
      <p class="flex items-center gap-2 text-sm font-medium text-math">
        <SlidersHorizontal class="h-4 w-4" aria-hidden="true" /> 筛选
      </p>
      <div class="mt-3 space-y-3">
        <div v-if="availableYears.length > 0" class="flex flex-wrap items-center gap-2">
          <span class="w-12 shrink-0 text-xs text-ink-soft">年份</span>
          <button
            v-for="year in availableYears"
            :key="year"
            type="button"
            class="min-h-9 rounded-full border px-3 text-xs transition-colors"
            :class="selectedYears.includes(year) ? 'border-math bg-math/10 text-math' : 'border-line text-ink hover:border-math/40'"
            :aria-pressed="selectedYears.includes(year)"
            @click="toggleYear(year)"
          >{{ year }}</button>
        </div>
        <div v-if="availablePapers.length > 0" class="flex flex-wrap items-center gap-2">
          <span class="w-12 shrink-0 text-xs text-ink-soft">卷种</span>
          <button
            v-for="paper in availablePapers"
            :key="paperKey(paper)"
            type="button"
            class="min-h-9 rounded-full border px-3 text-xs transition-colors"
            :class="selectedPapers.includes(paperKey(paper)) ? 'border-math bg-math/10 text-math' : 'border-line text-ink hover:border-math/40'"
            :aria-pressed="selectedPapers.includes(paperKey(paper))"
            @click="togglePaper(paper)"
          >{{ paper.paperName }}</button>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <span class="w-12 shrink-0 text-xs text-ink-soft">题型</span>
          <button
            v-for="format in FORMATS"
            :key="format"
            type="button"
            class="min-h-9 rounded-full border px-3 text-xs transition-colors"
            :class="selectedFormats.includes(format) ? 'border-math bg-math/10 text-math' : 'border-line text-ink hover:border-math/40'"
            :aria-pressed="selectedFormats.includes(format)"
            @click="toggleFormat(format)"
          >{{ FORMAT_LABELS[format] }}</button>
          <button
            type="button"
            class="min-h-9 rounded-full border px-3 text-xs transition-colors"
            :class="hasFigure ? 'border-math bg-math/10 text-math' : 'border-line text-ink hover:border-math/40'"
            :aria-pressed="hasFigure"
            @click="hasFigure = !hasFigure"
          >含图</button>
          <button
            type="button"
            class="min-h-9 rounded-full border px-3 text-xs transition-colors"
            :class="needsReview ? 'border-math bg-math/10 text-math' : 'border-line text-ink hover:border-math/40'"
            :aria-pressed="needsReview"
            @click="needsReview = !needsReview"
          >待复核 / 缺图</button>
          <button v-if="hasFilters" type="button" class="btn-ghost min-h-9 px-3 text-xs" @click="clearFilters">清除筛选</button>
        </div>
      </div>
    </section>

    <section v-if="loading" class="card grid min-h-52 place-items-center p-6 text-center" aria-label="题目列表">
      <p class="flex items-center gap-2 text-sm text-ink-soft" role="status">
        <LoaderCircle class="h-4 w-4 animate-spin text-math" aria-hidden="true" /> 正在加载题目…
      </p>
    </section>

    <section v-else-if="loadError" class="card grid min-h-52 justify-items-center gap-3 px-5 py-8 text-center">
      <span class="grid h-11 w-11 place-items-center rounded-2xl bg-math/10 text-math" aria-hidden="true">
        <RefreshCw class="h-5 w-5" />
      </span>
      <div role="alert">
        <h2 class="text-xl text-ink">题目加载失败</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">请检查网络后重试。</p>
      </div>
      <button type="button" class="btn-ghost mt-1 h-11" @click="load">
        <RefreshCw class="h-4 w-4" aria-hidden="true" />重试
      </button>
      <button v-if="needLogin" type="button" class="btn-ghost h-11" @click="loginAgain">
        <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
      </button>
    </section>

    <section v-else-if="items.length === 0" class="card grid min-h-52 justify-items-center gap-3 px-5 py-8 text-center">
      <span class="grid h-11 w-11 place-items-center rounded-2xl bg-math/10 text-math" aria-hidden="true">
        <SearchX class="h-5 w-5" />
      </span>
      <div role="status">
        <h2 class="text-xl text-ink">{{ bankEmpty ? '题库尚未导入' : hasFilters ? '没有符合条件的题目' : '暂无可浏览题目' }}</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">
          {{ bankEmpty ? '公共高考数学真题库还没有数据，导入后再来练习。' : hasFilters ? '换个条件试试。' : '题库已有数据，但暂时没有可浏览的题目。' }}
        </p>
      </div>
      <button v-if="!bankEmpty && hasFilters" type="button" class="btn-ghost mt-1 h-11" @click="clearFilters">清除筛选</button>
    </section>

    <section v-else aria-label="题目列表">
      <ul class="grid gap-3 sm:grid-cols-2">
        <li v-for="item in items" :key="item.sourceKey">
          <RouterLink
            :to="{ name: 'math-bank-question', params: { sourceKey: item.sourceKey } }"
            class="card block h-full p-4 transition-colors hover:border-math/40 sm:p-5"
          >
            <div class="flex flex-wrap items-center gap-2">
              <span class="inline-flex items-center gap-1.5 text-sm font-medium text-ink">
                <BookOpenText class="h-4 w-4 text-math" aria-hidden="true" />{{ item.paperName }} · 第 {{ item.number }} 题
              </span>
              <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">{{ FORMAT_LABELS[item.questionFormat] }}</span>
              <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">
                {{ item.scoring.maxScore === null ? '分值待定' : `${item.scoring.maxScore} 分` }}
              </span>
              <span
                v-for="tag in summaryTag(item)"
                :key="tag"
                class="rounded-full border px-2 py-0.5 text-2xs"
                :class="tag === '待复核' ? 'border-line text-ink-soft' : 'border-warn/40 bg-warn/[0.06] text-warn'"
              >{{ tag }}</span>
            </div>
            <p class="mt-2 flex items-center gap-1">
              <span
                v-if="difficultyLabel(item.difficulty, item.difficultyStatus)"
                class="inline-flex items-center gap-1"
                :title="item.difficultyStatus === 'estimated' ? (item.difficultySource?.trim() || '非官方估算') : undefined"
              >
                <span
                  v-for="dot in 3"
                  :key="dot"
                  class="h-1.5 w-1.5 rounded-full"
                  :class="dot <= (item.difficulty ?? 0) ? 'bg-math' : 'bg-line'"
                  aria-hidden="true"
                />
                <span class="sr-only">{{ difficultyLabel(item.difficulty, item.difficultyStatus) }}</span>
              </span>
              <span v-else class="text-2xs text-ink-faint">难度未标注</span>
              <span class="ml-1 text-2xs text-ink-faint">{{ item.title }}</span>
            </p>
          </RouterLink>
        </li>
      </ul>
      <div v-if="nextCursor" class="mt-4 text-center">
        <button type="button" class="btn-ghost h-11" :disabled="loadingMore" @click="loadMore">
          <LoaderCircle v-if="loadingMore" class="h-4 w-4 animate-spin" aria-hidden="true" />{{ loadingMore ? '加载中…' : '加载更多' }}
        </button>
      </div>
    </section>
  </div>
</template>
