<script lang="ts">
import { shallowRef } from 'vue'
import type { DictationCard as ReviewCard } from '@/api/chinese'

const roundReviewItems = shallowRef<(ReviewCard & { response: string })[]>([])
</script>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { AlarmClock, CheckCircle2, RefreshCw, ScrollText, Sparkles } from '@lucide/vue'
import type { DictationCard, DictationDueCard } from '@/api/chinese'
import {
  fetchDictationCatalog,
  fetchDictationDueItems,
  fetchDictationItems,
  submitDictationAttempt,
  type DictationAttemptResult,
  type DictationKind,
} from '@/api/chinese'
import {
  catalogVolumes,
  filterCatalogEntries,
  genreClassLabel,
  genreOrder,
  groupCatalogEntries,
  lessonGroupLabel,
  namedCatalogPieces,
  placementLabel,
  type DictationCatalogEntry,
  type DictationGenreClass,
} from '@/lib/dictationCategories'
import { countDiffKinds, diffChars, type DiffChar } from '@/lib/diff'
import { useMock } from '@/lib/mode'
import OcrInput from '@/components/OcrInput.vue'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useCoachStore } from '@/stores/coach'
import OvenLoader from './OvenLoader.vue'

type KindTab = 'dictation' | 'word_meaning' | 'translation'
type MainTab = 'answer' | 'review' | 'due'

const props = defineProps<{ mode?: MainTab }>()
const coach = useCoachStore()
const tab = computed<MainTab>(() => props.mode ?? 'answer')
const pageMeta = computed(() => ({
  answer: { title: '默写训练', description: '凭记忆作答，可手动输入或拍照录入。' },
  review: { title: '本轮错题', description: '回看这次练习里写错的地方，分清是记忆、字形，还是题意。' },
  due: { title: '到期复习', description: '把之前没记牢的内容再默一遍。' },
}[tab.value]))

const KIND_TABS: { key: KindTab; label: string; queueKind?: DictationKind }[] = [
  { key: 'dictation', label: '理解性默写', queueKind: 'context' },
  { key: 'word_meaning', label: '词义默写', queueKind: 'word_meaning' },
  { key: 'translation', label: '文言翻译', queueKind: 'translation' },
]

const KIND_META: Record<KindTab, { promptLabel: string; placeholder: string; emptyHint: string }> = {
  dictation: {
    promptLabel: '情境',
    placeholder: '根据情境，补写出空缺的名句…',
    emptyHint: '（该题未提供情境，暂不适用于理解性默写）',
  },
  word_meaning: {
    promptLabel: '释义',
    placeholder: '写出对应的字 / 词…',
    emptyHint: '（后端未提供该题的释义题面）',
  },
  translation: {
    promptLabel: '句面',
    placeholder: '写出参考译文…',
    emptyHint: '（后端未提供该题的句面）',
  },
}

function dueLabel(dueAt: string): string {
  const due = new Date(dueAt)
  const now = new Date()
  if (Number.isNaN(due.getTime())) return '已到期'
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const dueDay = new Date(due.getFullYear(), due.getMonth(), due.getDate()).getTime()
  const days = Math.round((startOfToday - dueDay) / 86400000)
  if (days <= 0) return '今天到期'
  return `已逾期 ${days} 天`
}

const ERROR_TYPE_LABELS: Record<string, string> = {
  typo: '错字',
  context_misread: '情境记误',
  meaning_incomplete: '释义不完整',
  keypoint_missed: '关键点缺失',
}

const kindTab = ref<KindTab>('dictation')
const allItems = ref<DictationCard[]>([])
const phenomenonFilter = ref('all')
const volumeFilter = ref('all')
const genreFilter = ref<DictationGenreClass | 'all'>('all')
const pieceFilter = ref('all')
const catalog = ref<DictationCatalogEntry[]>([])
const catalogLoading = ref(true)
const catalogError = ref('')
let catalogLoaded = false
let catalogSequence = 0
const loading = ref(true)
const loadError = ref('')
let loaded = false
let attemptActive = true
let loadSequence = 0

const started = ref(false)
const idx = ref(0)
const input = ref('')
const currentDiff = ref<DiffChar[] | null>(null)
const attempt = ref<DictationAttemptResult | null>(null)
const judgeFallback = ref(false)
const submitError = ref('')
const submitting = ref(false)
const wrongIds = ref<string[]>([])
const finished = ref(false)

const dueItems = ref<DictationDueCard[]>([])
const dueLoading = ref(false)
const dueError = ref('')
const dueStarted = ref(false)
const dueDone = ref(false)
const dueTotal = ref(0)
const dueCorrect = ref(0)
const dueInput = ref('')
const dueDiff = ref<DiffChar[] | null>(null)
const dueAttempt = ref<DictationAttemptResult | null>(null)
const dueSubmitting = ref(false)
const dueSubmitError = ref('')

const volumeOptions = computed(() => catalogVolumes(catalog.value))
const genreOptions = computed(() => genreOrder().filter((g) => catalog.value.some((e) => e.genreClass === g)))
const pickerPieces = computed(() =>
  filterCatalogEntries(namedCatalogPieces(catalog.value), { volume: volumeFilter.value, genre: genreFilter.value }),
)
const pieceGroups = computed(() => groupCatalogEntries(pickerPieces.value))
const showPiecePicker = computed(
  () => namedCatalogPieces(catalog.value).length > 0 && genreFilter.value !== 'composite',
)

// phenomenon 过滤仅在题卡携带 phenomenon 类目时提供（mock 演示数据）；
// 真实模式 queue 响应不含 phenomenon 字段，后端也没有类目列表端点，故不显示。
// knownPhenomena 累积记录已发现的类目，避免按类目过滤后其余选项从下拉里消失
const knownPhenomena = ref<string[]>([])

const phenomena = computed(() => ['all', ...knownPhenomena.value])

const items = computed(() => allItems.value)

const current = computed(() => items.value[idx.value])
const reviewItems = computed(() => roundReviewItems.value)

function appendOcr(text: string) {
  if (submitting.value || currentDiff.value) return
  input.value = input.value ? `${input.value}\n${text}` : text
}

function appendDueOcr(text: string) {
  if (dueSubmitting.value || dueDiff.value) return
  dueInput.value = dueInput.value ? `${dueInput.value}\n${text}` : text
}

function askCoach(item?: DictationCard, answer?: string) {
  const prompt = item
    ? `我在练习默写。\n题面：${item.hint || '没有题面提示'}\n我的作答：${answer?.trim() || '尚未作答'}\n请帮我读懂题意，或给一个记忆提示。请把默写的答案留给我自己回忆。`
    : '我想练好理解性默写。请先问我哪里容易记混，再建议一个练习方法。'
  void coach.openWithContext({
    subject: 'chinese',
    title: item ? `默写提示 · ${item.source || item.id}` : '默写学习方法',
    source: item ? `/chinese/dictation#${item.id}` : '/chinese/dictation',
  }, prompt)
}

function askAboutCurrent() {
  if (tab.value === 'answer' && started.value && !finished.value) askCoach(current.value, input.value)
  else if (tab.value === 'due' && dueStarted.value && !dueDone.value) askCoach(dueCurrent.value, dueInput.value)
  else askCoach()
}

const dueCount = computed(() => dueItems.value.length)
const dueCurrent = computed(() => dueItems.value[0])

function phenomenaSupported(tabConf?: { queueKind?: DictationKind }): boolean {
  // 仅词义 / 翻译题型有 phenomenon 维度（后端 PHENOMENON_KINDS）
  return tabConf?.queueKind === 'word_meaning' || tabConf?.queueKind === 'translation'
}

const phenomenaVisible = computed(() => {
  const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
  return phenomenaSupported(tabConf) && knownPhenomena.value.length > 1
})

async function load() {
  const sequence = ++loadSequence
  loading.value = true
  loadError.value = ''
  try {
    const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
    const queueKind = tabConf?.queueKind
    const phenomenon = phenomenaSupported(tabConf) && phenomenonFilter.value !== 'all' ? phenomenonFilter.value : undefined
    const volume = volumeFilter.value === 'all' ? undefined : volumeFilter.value
    const genre = genreFilter.value === 'all' ? undefined : genreFilter.value
    const piece = pieceFilter.value === 'all' ? undefined : pieceFilter.value
    const fetched = await fetchDictationItems({ kind: queueKind, phenomenon, volume, genre, piece })
    if (!attemptActive || sequence !== loadSequence) return
    allItems.value = fetched
    for (const item of fetched) {
      if (item.phenomenon && !knownPhenomena.value.includes(item.phenomenon)) {
        knownPhenomena.value.push(item.phenomenon)
      }
    }
  } catch (error) {
    if (!attemptActive || sequence !== loadSequence) return
    allItems.value = []
    loadError.value = error instanceof Error ? error.message : '加载题库失败'
  } finally {
    if (attemptActive && sequence === loadSequence) {
      loaded = true
      loading.value = false
    }
  }
}

async function loadDue() {
  if (dueLoading.value) return
  dueLoading.value = true
  dueError.value = ''
  try {
    dueItems.value = await fetchDictationDueItems()
  } catch (error) {
    dueError.value = error instanceof Error ? error.message : '加载到期复习列表失败'
  } finally {
    dueLoading.value = false
  }
}

async function loadCatalog() {
  const sequence = ++catalogSequence
  catalogLoading.value = true
  catalogError.value = ''
  try {
    const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
    const entries = await fetchDictationCatalog(tabConf?.queueKind ?? 'context')
    if (!attemptActive || sequence !== catalogSequence) return
    catalog.value = entries
  } catch (error) {
    if (!attemptActive || sequence !== catalogSequence) return
    catalog.value = []
    catalogError.value = error instanceof Error ? error.message : '加载篇目目录失败'
  } finally {
    if (attemptActive && sequence === catalogSequence) {
      catalogLoaded = true
      catalogLoading.value = false
    }
  }
}

function switchKind(key: KindTab) {
  if (kindTab.value === key) return
  kindTab.value = key
  phenomenonFilter.value = 'all'
  volumeFilter.value = 'all'
  genreFilter.value = 'all'
  pieceFilter.value = 'all'
  knownPhenomena.value = []
  reset()
  wrongIds.value = []
  loadCatalog()
  load()
}

function switchPhenomenon() {
  reset()
  wrongIds.value = []
  load()
}

function ensurePieceVisible() {
  if (pieceFilter.value === 'all') return
  if (!pickerPieces.value.some((entry) => entry.piece === pieceFilter.value)) pieceFilter.value = 'all'
}

function applyCategoryFilter() {
  ensurePieceVisible()
  reset()
  wrongIds.value = []
  load()
}

function switchVolume(volume: string) {
  if (volumeFilter.value === volume) return
  volumeFilter.value = volume
  applyCategoryFilter()
}

function switchGenre(genre: DictationGenreClass | 'all') {
  if (genreFilter.value === genre) return
  genreFilter.value = genre
  applyCategoryFilter()
}

function selectPiece(piece: string) {
  if (pieceFilter.value === piece) return
  pieceFilter.value = piece
  applyCategoryFilter()
}

watch(tab, (mode) => {
  if (mode === 'answer' && !loaded) void load()
  if (mode === 'answer' && !catalogLoaded) void loadCatalog()
  if (!dueStarted.value && mode !== 'review') void loadDue()
}, { immediate: true })

onBeforeUnmount(() => { attemptActive = false })

function start() {
  started.value = true
  idx.value = 0
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
  submitError.value = ''
  wrongIds.value = []
  roundReviewItems.value = []
  finished.value = false
}

async function submitOne() {
  const item = current.value
  if (!item || submitting.value || currentDiff.value) return
  const text = input.value.trim()
  if (!text) return
  const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
  submitting.value = true
  submitError.value = ''
  try {
    attempt.value = await submitDictationAttempt({
      itemId: item.id,
      kind: tabConf?.queueKind,
      text,
    })
    judgeFallback.value = false
    currentDiff.value = attempt.value.diff
  } catch (error) {
    if (!useMock) {
      submitError.value = error instanceof Error ? error.message : '判分请求失败，请稍后重试'
      return
    }
    attempt.value = null
    judgeFallback.value = true
    currentDiff.value = diffChars(item.answer, text)
  } finally {
    submitting.value = false
  }
  const counts = countDiffKinds(currentDiff.value ?? [])
  const hasError = attempt.value ? !attempt.value.correct : counts.wrong + counts.miss + counts.extra > 0
  if (hasError && attemptActive) {
    wrongIds.value.push(item.id)
    if (!roundReviewItems.value.some((reviewItem) => reviewItem.id === item.id)) {
      roundReviewItems.value = [...roundReviewItems.value, { ...item, answer: attempt.value?.answer ?? item.answer, response: text }]
    }
  }
}

const currentCounts = computed(() => {
  if (!currentDiff.value) return { wrong: 0, miss: 0, extra: 0 }
  return countDiffKinds(currentDiff.value)
})

function nextOne() {
  if (idx.value >= items.value.length - 1) {
    finished.value = true
    return
  }
  idx.value++
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
}

const correctCount = computed(() => items.value.length - new Set(wrongIds.value).size)

function reset() {
  started.value = false
  finished.value = false
  idx.value = 0
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
}

function startDue() {
  dueStarted.value = true
  dueDone.value = false
  dueTotal.value = dueItems.value.length
  dueCorrect.value = 0
  dueInput.value = ''
  dueDiff.value = null
  dueAttempt.value = null
  dueSubmitError.value = ''
}

// 到期队列可能混合题型且响应无 kind 字段，作答省略 kind 交由服务端判断
async function submitDue() {
  const current = dueCurrent.value
  if (!current || dueSubmitting.value || dueDiff.value) return
  const text = dueInput.value.trim()
  if (!text) return
  dueSubmitting.value = true
  dueSubmitError.value = ''
  try {
    dueAttempt.value = await submitDictationAttempt({ itemId: current.id, text })
    dueDiff.value = dueAttempt.value.diff
    if (dueAttempt.value.correct) dueCorrect.value++
  } catch (error) {
    if (!useMock) {
      dueSubmitError.value = error instanceof Error ? error.message : '判分请求失败，请稍后重试'
      return
    }
    dueAttempt.value = null
    dueDiff.value = diffChars(current.answer, text)
    const counts = countDiffKinds(dueDiff.value)
    if (counts.wrong + counts.miss + counts.extra === 0) dueCorrect.value++
  } finally {
    dueSubmitting.value = false
  }
}

function dueNext() {
  dueItems.value.shift()
  dueInput.value = ''
  dueDiff.value = null
  dueAttempt.value = null
  dueSubmitError.value = ''
  if (!dueItems.value.length) {
    dueDone.value = true
  }
}

function exitDue() {
  dueStarted.value = false
  dueDone.value = false
  dueInput.value = ''
  dueDiff.value = null
  dueAttempt.value = null
  dueSubmitError.value = ''
}

function exitDueAndRefresh() {
  exitDue()
  loadDue()
}

const dueCounts = computed(() => {
  if (!dueDiff.value) return { wrong: 0, miss: 0, extra: 0 }
  return countDiffKinds(dueDiff.value)
})

const dueWrongTotal = computed(() => dueCounts.value.wrong + dueCounts.value.miss + dueCounts.value.extra)

const diffCharCls: Record<DiffChar['kind'], string> = {
  ok: 'text-ink',
  wrong: 'rounded-sm bg-danger/10 text-danger',
  miss: 'rounded-sm border border-dashed border-danger/60 text-danger/70',
  extra: 'rounded-sm bg-warn/10 text-warn line-through',
}

const wrongCountTotal = computed(() => currentCounts.value.wrong + currentCounts.value.miss + currentCounts.value.extra)
</script>

<template>
  <div class="mx-auto max-w-5xl">
    <StudyWorkspaceHeader
      eyebrow="语文 · 默写"
      :title="pageMeta.title"
      :description="pageMeta.description"
      subject="chinese"
      back-to="/"
      back-label="返回今日学习"
    >
      <button class="btn-ghost mt-3 min-h-11" @click="askAboutCurrent"><Sparkles class="h-4 w-4" aria-hidden="true" />AI 学习提示</button>
    </StudyWorkspaceHeader>

    <nav class="mb-6 mt-4 flex flex-wrap gap-2 border-b border-line pb-4" aria-label="默写学习">
      <RouterLink
        to="/chinese/dictation"
        class="chip min-h-11 border px-3 transition-colors sm:px-4"
        :class="tab === 'answer' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        :aria-current="tab === 'answer' ? 'page' : undefined"
      ><ScrollText class="hidden h-4 w-4 sm:block" aria-hidden="true" />默写训练</RouterLink>
      <RouterLink
        to="/chinese/dictation/review"
        class="chip min-h-11 border px-3 transition-colors sm:px-4"
        :class="tab === 'review' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        :aria-current="tab === 'review' ? 'page' : undefined"
      >本轮错题<span v-if="reviewItems.length" class="tabular-nums">{{ reviewItems.length }}</span></RouterLink>
      <RouterLink
        to="/chinese/dictation/due"
        class="chip min-h-11 border px-3 transition-colors sm:px-4"
        :class="tab === 'due' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        :aria-current="tab === 'due' ? 'page' : undefined"
      ><AlarmClock class="hidden h-4 w-4 sm:block" aria-hidden="true" />到期复习
        <span v-if="dueCount > 0" class="rounded-full bg-chinese px-1.5 text-[11px] font-medium leading-4 text-surface">{{ dueCount }}</span>
      </RouterLink>
    </nav>

    <div v-if="loading && !loaded && tab === 'answer'" class="card p-4">
      <OvenLoader label="正在加载题库…" />
    </div>

    <template v-else-if="tab === 'answer'">
      <div v-if="loadError" class="card p-6 text-center">
        <p class="text-sm text-danger">题库加载失败：{{ loadError }}</p>
        <button class="btn-ink mt-3" @click="load"><RefreshCw class="h-4 w-4" />重试</button>
      </div>

      <div v-else-if="!started" class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-medium text-ink">出题设置</h2>
        <p class="mt-2 text-sm leading-6 text-ink-soft">按教材册次和古文 / 古诗词圈定范围，也可以直接挑篇目，然后开始这一轮。</p>
        <div class="mt-5 flex flex-wrap gap-2">
          <button
            v-for="k in KIND_TABS"
            :key="k.key"
            class="chip min-h-11 border px-4 transition-colors"
            :class="kindTab === k.key ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
            @click="switchKind(k.key)"
          >{{ k.label }}</button>
        </div>
        <div v-if="catalogLoading" class="mt-4 text-xs text-ink-faint" role="status">正在加载篇目目录…</div>
        <div v-else-if="catalogError" class="mt-4 flex flex-wrap items-center gap-2 text-xs text-danger">
          <span>篇目目录加载失败：{{ catalogError }}</span>
          <button class="btn-ghost min-h-11" @click="loadCatalog"><RefreshCw class="h-4 w-4" />重试</button>
        </div>
        <template v-else>
          <div class="mt-4">
            <label class="label">册次</label>
            <div class="flex flex-wrap gap-1.5">
              <button
                class="chip min-h-11 border px-4 transition-colors"
                :class="volumeFilter === 'all' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                :aria-pressed="volumeFilter === 'all'"
                @click="switchVolume('all')"
              >全部</button>
              <button
                v-for="volume in volumeOptions"
                :key="volume"
                class="chip min-h-11 border px-4 transition-colors"
                :class="volumeFilter === volume ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                :aria-pressed="volumeFilter === volume"
                @click="switchVolume(volume)"
              >{{ volume }}</button>
            </div>
          </div>
          <div v-if="genreOptions.length" class="mt-4">
            <label class="label">古文 / 古诗词</label>
            <div class="flex flex-wrap gap-1.5">
              <button
                class="chip min-h-11 border px-4 transition-colors"
                :class="genreFilter === 'all' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                :aria-pressed="genreFilter === 'all'"
                @click="switchGenre('all')"
              >全部</button>
              <button
                v-for="genre in genreOptions"
                :key="genre"
                class="chip min-h-11 border px-4 transition-colors"
                :class="genreFilter === genre ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                :aria-pressed="genreFilter === genre"
                @click="switchGenre(genre)"
              >{{ genreClassLabel(genre) }}</button>
            </div>
          </div>
          <div v-if="showPiecePicker" class="mt-4">
            <label class="label">篇目</label>
            <div class="max-h-72 overflow-y-auto rounded-xl border border-line bg-ink/[0.02] p-2">
              <div class="flex flex-wrap gap-1.5">
                <button
                  class="chip min-h-10 border px-3 text-sm transition-colors"
                  :class="pieceFilter === 'all' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                  :aria-pressed="pieceFilter === 'all'"
                  @click="selectPiece('all')"
                >全部篇目</button>
              </div>
              <TransitionGroup name="catalog" tag="div">
                <div v-for="volumeGroup in pieceGroups" :key="volumeGroup.volume" class="mt-1.5">
                  <p class="px-1 pb-0.5 pt-1.5 text-[11px] font-medium tracking-[0.22em] text-ink-faint">{{ volumeGroup.volume }}</p>
                  <div
                    v-for="lesson in volumeGroup.lessons"
                    :key="`${volumeGroup.volume}-${lesson.unit}-${lesson.lesson}`"
                    class="mt-1"
                  >
                    <p class="px-1 pb-1 text-[11px] text-ink-faint/80">{{ lessonGroupLabel(lesson) }}</p>
                    <div class="flex flex-wrap gap-1.5">
                      <button
                        v-for="entry in lesson.entries"
                        :key="entry.piece"
                        class="chip min-h-10 border px-3 text-sm transition-colors"
                        :class="pieceFilter === entry.piece ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                        :aria-pressed="pieceFilter === entry.piece"
                        @click="selectPiece(entry.piece)"
                      >{{ entry.piece }}<span v-if="entry.author" class="ml-1 text-[11px] opacity-70">{{ entry.author }}</span></button>
                    </div>
                  </div>
                </div>
              </TransitionGroup>
              <p v-if="!pieceGroups.length" class="px-1 py-2 text-xs text-ink-faint">当前分类下没有具体篇目，可改选其他册次或体裁。</p>
            </div>
          </div>
        </template>
        <div v-if="phenomenaVisible" class="mt-4 max-w-sm">
          <label class="label">文言现象</label>
          <select v-model="phenomenonFilter" class="input" aria-label="文言现象" @change="switchPhenomenon">
            <option v-for="p in phenomena" :key="p" :value="p">{{ p === 'all' ? '全部现象' : p }}</option>
          </select>
        </div>
        <button class="btn-ink mt-4" :disabled="items.length === 0 || loading" @click="start"><RefreshCw class="h-4 w-4" />开始默写</button>
        <p v-if="items.length === 0" class="mt-2 text-xs text-ink-faint">当前筛选下暂无题目，可切换册次、体裁或篇目。</p>
        <p v-else-if="loading" class="mt-2 text-xs text-ink-faint">正在更新题目…</p>
      </div>

      <div v-else-if="finished" class="card p-6 text-center">
        <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
        <p class="mt-3 font-display text-xl font-medium text-ink">本轮完成 · 默对 {{ correctCount }} / {{ items.length }} 题</p>
        <p v-if="wrongIds.length" class="mt-1.5 text-[15px] text-ink-faint">
          答错的 {{ new Set(wrongIds).size }} 题可在「本轮错题」回看。{{ useMock ? '' : '明天可在「到期复习」重练。' }}
        </p>
        <p v-else class="mt-1.5 text-[15px] text-ink-faint">这一轮全部答对了。</p>
        <div class="mt-4 flex flex-wrap justify-center gap-2">
          <button class="btn-ghost" @click="reset">再来一轮</button>
          <RouterLink v-if="wrongIds.length" to="/chinese/dictation/review" class="btn-ink">查看本轮错题</RouterLink>
        </div>
      </div>

      <div v-else class="card p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <p class="text-[15px] font-medium text-ink-soft">第 {{ idx + 1 }} / {{ items.length }} 题</p>
          <div class="flex flex-wrap items-center gap-2">
            <span v-if="current?.piece" class="chip border border-chinese/20 text-chinese/80">{{ placementLabel(current ?? {}) }}</span>
            <span v-if="current?.genreClass" class="chip border border-line text-ink-faint">{{ genreClassLabel(current.genreClass) }}</span>
            <span class="chip bg-chinese/[0.06] text-chinese">{{ current?.source || '未标注来源' }}</span>
          </div>
        </div>
        <div class="mt-1.5 h-1 overflow-hidden rounded-full bg-ink/[0.06]">
          <div class="h-full rounded-full bg-chinese" :style="{ width: `${((idx + (currentDiff ? 1 : 0)) / items.length) * 100}%` }" />
        </div>

        <p class="mt-5 text-[17px] leading-8 text-ink">
          <span class="text-ink-faint">{{ KIND_META[kindTab].promptLabel }}：</span>{{ current?.hint || KIND_META[kindTab].emptyHint }}
        </p>

        <div v-if="!currentDiff" class="mt-4">
          <label for="dictation-answer" class="label">我的作答</label>
          <textarea id="dictation-answer" v-model="input" rows="4" class="input min-h-32 text-base leading-8" :disabled="submitting" :placeholder="KIND_META[kindTab].placeholder" aria-describedby="dictation-ocr-hint" @keydown.ctrl.enter="submitOne" />
          <p id="dictation-ocr-hint" class="mb-3 mt-2 text-xs leading-5 text-ink-soft">识别后追加，校对再提交</p>
          <OcrInput :key="current?.id" :disabled="submitting" @recognized="appendOcr" />
          <button class="btn-ink mt-3" :disabled="!input.trim() || submitting" @click="submitOne">
            {{ submitting ? '判分中…' : '提交本题' }}
          </button>
          <p v-if="submitError" class="mt-2 text-[13px] text-danger" role="alert">
            判分未完成，本次作答未保存：{{ submitError }}
          </p>
        </div>

        <div v-else class="mt-4">
          <div v-if="currentDiff.length" class="break-words rounded-xl bg-ink/[0.02] p-4 text-xl leading-10">
            <span
              v-for="(d, i) in currentDiff"
              :key="i"
              class="py-0.5 text-xl"
              :class="diffCharCls[d.kind]"
              :title="d.kind === 'wrong' && d.expected ? `应为：${d.expected}` : undefined"
            >{{ d.char }}</span>
          </div>
          <div class="mt-2.5 flex flex-wrap items-center gap-3 text-xs">
            <template v-if="wrongCountTotal > 0">
              <span class="flex items-center gap-1.5"><span class="rounded-sm bg-danger/10 px-1 text-danger">字</span>错字 {{ currentCounts.wrong }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded-sm border border-dashed border-danger/60 px-1 text-danger/70">字</span>漏字 {{ currentCounts.miss }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded-sm bg-warn/10 px-1 text-warn line-through">字</span>多字 {{ currentCounts.extra }} 个</span>
            </template>
            <span v-else class="font-medium text-success">本题全对</span>
            <span v-if="attempt?.errorType" class="chip bg-danger/10 text-danger">{{ ERROR_TYPE_LABELS[attempt.errorType] ?? attempt.errorType }}</span>
            <span v-if="!useMock && attempt?.nextReviewAt" class="text-ink-faint">已安排明天的「到期复习」</span>
            <span v-if="judgeFallback" class="text-ink-faint">判分接口暂不可用，已切换本地对比</span>
          </div>
          <div v-if="current?.commonErrors.length && wrongCountTotal > 0" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5">
            <p class="text-xs font-medium text-danger">常见错法</p>
            <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ current?.commonErrors.join('；') }}</p>
          </div>
          <div class="mt-3 rounded-xl bg-ink/[0.02] p-3.5">
            <p class="text-xs text-ink-faint">{{ kindTab === 'dictation' ? '正确答案' : '参考答案' }}</p>
            <p class="mt-1 font-display text-[17px] leading-8 text-ink">{{ attempt?.answer ?? current?.answer }}</p>
          </div>
          <button class="btn-ink mt-4" @click="nextOne">
            {{ idx >= items.length - 1 ? '完成本轮' : '下一题' }}
          </button>
        </div>
      </div>
    </template>

    <template v-else-if="tab === 'review'">
      <div class="card p-5" :class="new Set(wrongIds).size ? 'border-chinese/30' : ''">
        <p class="text-[15px] font-medium text-ink-soft">
          {{ reviewItems.length ? `本轮错题 ${reviewItems.length} 题` : '还没有本轮错题' }}
        </p>
        <p class="mt-2 text-sm leading-6 text-ink-soft">本轮记录会清空；跨天去到期复习</p>
        <RouterLink v-if="!reviewItems.length" to="/chinese/dictation" class="btn-ink mt-4">去默写训练</RouterLink>
      </div>
      <div class="mt-3 space-y-3">
        <div
          v-for="item in reviewItems"
          :key="item.id"
          class="card p-4"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-2">
              <span class="chip bg-chinese/[0.06] text-chinese">{{ item.source || '未标注来源' }}</span>
              <span v-if="item.phenomenon" class="chip border border-chinese/20 text-chinese/80">{{ item.phenomenon }}</span>
              <span v-if="item.piece" class="chip border border-line text-ink-faint">{{ placementLabel(item) }}</span>
              <span v-if="item.genreClass" class="chip border border-line text-ink-faint">{{ genreClassLabel(item.genreClass) }}</span>
            </div>
            <span class="chip bg-danger/10 text-danger">本轮有误</span>
          </div>
          <p class="mt-2.5 font-display text-[17px] leading-8 text-ink">{{ item.answer }}</p>
          <p class="mt-1 text-xs text-ink-faint">{{ item.hint }}</p>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <span v-for="e in item.commonErrors" :key="e" class="chip border border-warn/25 bg-warn/[0.05] text-warn">{{ e }}</span>
          </div>
          <button class="btn-ghost mt-3 min-h-11" @click="askCoach(item, item.response)"><Sparkles class="h-4 w-4" aria-hidden="true" />请 AI 帮我复盘这题</button>
        </div>
      </div>
    </template>

    <template v-else>
      <template v-if="!dueStarted">
        <div class="card p-5">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 class="font-display text-xl font-medium text-ink">待复习题目</h2>
              <p v-if="!dueLoading && !dueError && dueCount" class="mt-1 text-sm text-ink-soft">有 {{ dueCount }} 题到期，可以开始重练。</p>
            </div>
            <button class="btn-ghost" :disabled="dueLoading" @click="loadDue">
              <RefreshCw class="h-4 w-4" :class="dueLoading ? 'animate-spin' : ''" />{{ dueLoading ? '刷新中…' : '刷新' }}
            </button>
          </div>
          <button v-if="!dueLoading && !dueError && dueCount" class="btn-ink mt-4" @click="startDue">开始复习（{{ dueCount }} 题）</button>
        </div>
        <div v-if="dueLoading" class="card mt-3 p-8 text-center text-sm text-ink-faint">正在加载到期复习…</div>
        <div v-else-if="dueError" class="card mt-3 p-6 text-center">
          <p class="text-sm text-danger">到期复习加载失败：{{ dueError }}</p>
          <button class="btn-ink mt-3" @click="loadDue">重试</button>
        </div>
        <div v-else-if="dueCount === 0" class="card mt-3 p-8 text-center">
          <CheckCircle2 class="mx-auto h-8 w-8 text-success" />
          <p class="mt-2 text-sm text-ink-faint">
            {{ useMock ? '演示模式没有历史错题记录。' : '当前没有到期的复习任务，答错的题会安排到这里。' }}
          </p>
        </div>
        <template v-else>
          <div class="mt-3 space-y-3">
            <div v-for="item in dueItems" :key="item.taskId" class="card p-4">
              <div class="flex flex-wrap items-center gap-2">
                <span class="chip bg-chinese/[0.06] text-chinese">{{ item.source || '未标注来源' }}</span>
                <span v-if="item.piece" class="chip border border-line text-ink-faint">{{ placementLabel(item) }}</span>
                <span v-if="item.genreClass" class="chip border border-line text-ink-faint">{{ genreClassLabel(item.genreClass) }}</span>
                <span class="chip bg-warn/[0.07] text-warn">{{ dueLabel(item.dueAt) }}</span>
              </div>
              <p class="mt-2.5 text-[15px] leading-7 text-ink-soft">{{ item.hint || '（该题未提供题面提示）' }}</p>
            </div>
          </div>
        </template>
      </template>

      <div v-else-if="dueDone" class="card p-6 text-center">
        <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
        <p class="mt-3 font-display text-xl font-medium text-ink">到期复习完成 · 答对 {{ dueCorrect }} / {{ dueTotal }} 题</p>
        <p class="mt-1.5 text-[15px] text-ink-faint">答对的题已完成复习；答错的题已安排到明天。</p>
        <div class="mt-4 flex flex-wrap justify-center gap-2">
          <button class="btn-ghost" @click="exitDue">返回到期列表</button>
          <button class="btn-ink" @click="exitDueAndRefresh">重新加载列表</button>
        </div>
      </div>

      <div v-else class="card p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <p class="text-[15px] font-medium text-ink-soft">到期复习 · 第 {{ dueTotal - dueItems.length + 1 }} / {{ dueTotal }} 题</p>
          <div class="flex flex-wrap items-center gap-2">
            <span v-if="dueCurrent?.piece" class="chip border border-chinese/20 text-chinese/80">{{ placementLabel(dueCurrent ?? {}) }}</span>
            <span v-if="dueCurrent?.genreClass" class="chip border border-line text-ink-faint">{{ genreClassLabel(dueCurrent.genreClass) }}</span>
            <span class="chip bg-chinese/[0.06] text-chinese">{{ dueCurrent?.source || '未标注来源' }}</span>
          </div>
        </div>
        <div class="mt-1.5 h-1 overflow-hidden rounded-full bg-ink/[0.06]">
          <div class="h-full rounded-full bg-chinese" :style="{ width: `${((dueTotal - dueItems.length + (dueDiff ? 1 : 0)) / dueTotal) * 100}%` }" />
        </div>

        <p class="mt-5 text-[17px] leading-8 text-ink">
          <span class="text-ink-faint">题面：</span>{{ dueCurrent?.hint || '（该题未提供题面提示）' }}
        </p>

        <div v-if="!dueDiff" class="mt-4">
          <label for="dictation-due-answer" class="label">我的作答</label>
          <textarea id="dictation-due-answer" v-model="dueInput" rows="4" class="input min-h-32 text-base leading-8" :disabled="dueSubmitting" placeholder="凭记忆作答，按题面写下答案…" aria-describedby="dictation-due-ocr-hint" @keydown.ctrl.enter="submitDue" />
          <p id="dictation-due-ocr-hint" class="mb-3 mt-2 text-xs leading-5 text-ink-soft">拍照识别会追加文字，保留已输入内容；校对后再提交。</p>
          <OcrInput :key="dueCurrent?.id" :disabled="dueSubmitting" @recognized="appendDueOcr" />
          <button class="btn-ink mt-3" :disabled="!dueInput.trim() || dueSubmitting" @click="submitDue">
            {{ dueSubmitting ? '判分中…' : '提交本题' }}
          </button>
          <p v-if="dueSubmitError" class="mt-2 text-[13px] text-danger" role="alert">
            判分未完成，本次作答未保存：{{ dueSubmitError }}
          </p>
        </div>

        <div v-else class="mt-4">
          <div v-if="dueDiff.length" class="break-words rounded-xl bg-ink/[0.02] p-4 text-xl leading-10">
            <span
              v-for="(d, i) in dueDiff"
              :key="i"
              class="py-0.5 text-xl"
              :class="diffCharCls[d.kind]"
              :title="d.kind === 'wrong' && d.expected ? `应为：${d.expected}` : undefined"
            >{{ d.char }}</span>
          </div>
          <div class="mt-2.5 flex flex-wrap items-center gap-3 text-xs">
            <template v-if="dueWrongTotal > 0">
              <span class="flex items-center gap-1.5"><span class="rounded-sm bg-danger/10 px-1 text-danger">字</span>错字 {{ dueCounts.wrong }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded-sm border border-dashed border-danger/60 px-1 text-danger/70">字</span>漏字 {{ dueCounts.miss }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded-sm bg-warn/10 px-1 text-warn line-through">字</span>多字 {{ dueCounts.extra }} 个</span>
            </template>
            <span v-else class="font-medium text-success">本题全对</span>
            <span v-if="dueAttempt?.errorType" class="chip bg-danger/10 text-danger">{{ ERROR_TYPE_LABELS[dueAttempt.errorType] ?? dueAttempt.errorType }}</span>
            <span v-if="dueAttempt?.correct" class="font-medium text-success">已完结对应复习任务</span>
            <span v-else-if="dueAttempt" class="text-ink-faint">已重新安排明天再来</span>
          </div>
          <div v-if="dueCurrent?.commonErrors.length && dueWrongTotal > 0" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5">
            <p class="text-xs font-medium text-danger">常见错法</p>
            <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ dueCurrent?.commonErrors.join('；') }}</p>
          </div>
          <div class="mt-3 rounded-xl bg-ink/[0.02] p-3.5">
            <p class="text-xs text-ink-faint">参考答案</p>
            <p class="mt-1 font-display text-[17px] leading-8 text-ink">{{ dueAttempt?.answer ?? dueCurrent?.answer }}</p>
          </div>
          <button class="btn-ink mt-4" @click="dueNext">
            {{ dueItems.length <= 1 ? '完成本轮复习' : '下一题' }}
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.catalog-enter-active,
.catalog-leave-active {
  transition: opacity 0.16s ease, transform 0.16s ease;
}

.catalog-enter-from,
.catalog-leave-to {
  opacity: 0;
  transform: translateY(4px);
}

.catalog-move {
  transition: transform 0.2s ease;
}

@media (prefers-reduced-motion: reduce) {
  .catalog-enter-active,
  .catalog-leave-active,
  .catalog-move {
    transition: none;
  }
}
</style>
