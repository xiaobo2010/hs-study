<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import { Check, CheckCircle2, Eye, EyeOff, LogIn, RefreshCw, Sparkles, X } from '@lucide/vue'
import { Skeleton } from 'xiaobo-ui'
import type { WordItem } from '@/mock/types'
import {
  fetchWordBookProgress,
  fetchWordBooks,
  fetchWordPlan,
  fetchWordSession,
  submitWordAttempt,
  updateWordPlan,
  type WordAttemptResult,
  type WordAttemptStage,
  type WordBookOption,
  type WordBookProgress,
} from '@/api/english'
import { fetchTodayBundle } from '@/api/today'
import { isSessionExpired, loginAgain } from '@/api/client'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import WordGoalMeter from '@/components/words/WordGoalMeter.vue'
import WordOrderBar from '@/components/words/WordOrderBar.vue'
import WordPlanCard from '@/components/words/WordPlanCard.vue'
import WordQueueList, { type QueueItemView } from '@/components/words/WordQueueList.vue'
import { browserTtsSupported } from '@/lib/voice'
import { useMock } from '@/lib/mode'
import {
  buildMeaningChoices,
  entryKind,
  kindCounts,
  orderWordIds,
  parseWordPlan,
  queueLimitForPlan,
  spellingAccepts,
  visibleWordIds,
  type KindCounts,
  type WordKindFilter,
  type WordOrderMode,
  type WordPlanPrefs,
} from '@/lib/wordStudy'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useCoachStore } from '@/stores/coach'

const coach = useCoachStore()
const words = ref<WordItem[]>([])
const loading = ref(true)
const loadError = ref('')
const needLogin = ref(false)

interface WordDraft {
  stage: 'recog' | 'choose' | 'spell' | 'done'
  revealed: boolean
  choosePick: number | null
  chooseResult: 'correct' | 'wrong' | null
  spellInput: string
  spellResult: 'correct' | 'wrong' | null
  checkedSpelling: string
  spellAnswerVisible: boolean
  stageStartedAt: number
}

function createDraft(): WordDraft {
  return {
    stage: 'recog',
    revealed: false,
    choosePick: null,
    chooseResult: null,
    spellInput: '',
    spellResult: null,
    checkedSpelling: '',
    spellAnswerVisible: false,
    stageStartedAt: Date.now(),
  }
}

const blankDraft = createDraft()
const drafts = reactive(new Map<string, WordDraft>())
const baseOrderIds = ref<string[]>([])
const orderIds = ref<string[]>([])
const currentId = ref('')
const kindFilter = ref<WordKindFilter>('all')
const orderMode = ref<WordOrderMode>('queue')
const summaryShown = ref(false)
const previousWord = ref('')
const wordHeading = ref<HTMLElement | null>(null)

const itemsById = computed(() => new Map(words.value.map((w) => [w.id, w])))
const current = computed(() => itemsById.value.get(currentId.value) ?? null)
const currentDraft = computed((): WordDraft => drafts.get(currentId.value) ?? blankDraft)
const meanings = computed(() => words.value.map((w) => ({ meaning: w.meaning })))
const currentWordIndex = computed(() => words.value.findIndex((w) => w.id === currentId.value))

const options = computed(() => buildMeaningChoices(meanings.value, currentWordIndex.value))

const counts = computed((): KindCounts => kindCounts(words.value))
const visibleIds = computed(() => visibleWordIds(words.value, orderIds.value, kindFilter.value))
const completedCount = computed(
  () => visibleIds.value.filter((id) => drafts.get(id)?.stage === 'done').length,
)
const queueItems = computed((): QueueItemView[] =>
  visibleIds.value.map((id) => {
    const item = itemsById.value.get(id)
    const draft = drafts.get(id)
    return {
      id,
      word: item?.word ?? id,
      kind: item ? (entryKind(item.word, item.meaning) === 'phrase' ? 'phrase' : 'word') : 'word',
      done: draft?.stage === 'done',
    }
  }),
)
const newCount = computed(() => visibleIds.value.filter((id) => itemsById.value.get(id)?.isNew).length)
const reviewCount = computed(() => visibleIds.value.filter((id) => !itemsById.value.get(id)?.isNew).length)

const kindLabel = computed(() =>
  current.value && entryKind(current.value.word, current.value.meaning) === 'phrase' ? '词组' : '单词',
)
const spellPlaceholder = computed(() =>
  kindLabel.value === '词组' ? '拼写出完整词组…' : '拼写出这个单词…',
)

const steps = [
  { key: 'recog', label: '认词', hint: '先回忆，再看词义' },
  { key: 'choose', label: '回忆', hint: '选出最贴切的意思' },
  { key: 'spell', label: '拼写', hint: '看释义，独立拼写' },
] as const
const stepIndex = computed(() => {
  if (summaryShown.value) return steps.length
  const found = steps.findIndex((step) => step.key === currentDraft.value.stage)
  return found < 0 ? steps.length : found
})

const plan = ref<WordPlanPrefs>(parseWordPlan(null))
const books = ref<WordBookOption[]>([])
const bookProgress = ref<WordBookProgress | null>(null)
const doneToday = ref<number | null>(null)
const planOpen = ref(false)
const planSaving = ref(false)
const planError = ref('')
const planSavedNote = ref('')
const planLoadError = ref('')
const planAnchor = ref<HTMLElement | null>(null)

const attemptStats = reactive({ success: 0, failed: 0, pending: 0 })
const attemptError = ref('')
const attemptNeedLogin = ref(false)
const attemptResults = reactive(new Map<string, WordAttemptResult>())
let attemptRound = 0
let attemptQueue = Promise.resolve()

const wordSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const wordSpeakError = ref('')
const exampleSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const exampleSpeakError = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  needLogin.value = false
  planError.value = ''
  planSavedNote.value = ''
  try {
    const [planRes, booksRes, progressRes, todayRes] = await Promise.allSettled([
      fetchWordPlan(),
      fetchWordBooks(),
      fetchWordBookProgress(),
      fetchTodayBundle(),
    ])
    if (planRes.status === 'fulfilled') {
      plan.value = planRes.value
      planLoadError.value = ''
    } else {
      planLoadError.value = '学习计划读取失败，先按默认计划显示，可稍后重新加载。'
    }
    if (booksRes.status === 'fulfilled') books.value = booksRes.value
    if (progressRes.status === 'fulfilled') bookProgress.value = progressRes.value
    doneToday.value = todayRes.status === 'fulfilled' ? todayRes.value.activity.today.words : null
    words.value = await fetchWordSession({ limit: queueLimitForPlan(plan.value.dailyNewWords) })
    resetAll()
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = error instanceof Error ? error.message : '词单加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  load()
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
})

function focusHeading() {
  void nextTick(() => wordHeading.value?.focus())
}

function knowWord() {
  const draft = drafts.get(currentId.value)
  if (!draft || draft.stage !== 'recog') return
  draft.revealed = false
  startChoose()
}

function startChoose() {
  const draft = drafts.get(currentId.value)
  if (!draft || draft.stage !== 'recog') return
  void submitStage('recognize', !draft.revealed)
  draft.stage = 'choose'
  draft.stageStartedAt = Date.now()
}

function revealMeaning() {
  const draft = drafts.get(currentId.value)
  if (draft) draft.revealed = true
}

function pickOption(i: number) {
  const draft = drafts.get(currentId.value)
  if (!draft || draft.chooseResult) return
  draft.choosePick = i
  const correct = options.value[i]?.correct ?? false
  draft.chooseResult = correct ? 'correct' : 'wrong'
  void submitStage('recall', correct)
}

function enterSpell() {
  const draft = drafts.get(currentId.value)
  if (!draft) return
  draft.stage = 'spell'
  draft.stageStartedAt = Date.now()
}

function checkSpell() {
  const draft = drafts.get(currentId.value)
  const word = current.value
  if (!draft || !word || !draft.spellInput.trim() || draft.spellResult === 'correct') return
  draft.checkedSpelling = draft.spellInput.trim()
  const ok = spellingAccepts(draft.checkedSpelling, word.word, word.meaning)
  draft.spellResult = ok ? 'correct' : 'wrong'
  void submitStage('spell', ok)
}

async function submitStage(stageName: WordAttemptStage, correct: boolean) {
  if (useMock || !current.value) return
  const wordId = current.value.id
  const round = attemptRound
  const durationS = Math.max(0, Math.round((Date.now() - currentDraft.value.stageStartedAt) / 1000))
  attemptStats.pending += 1
  attemptQueue = attemptQueue.then(async () => {
    try {
      const result = await submitWordAttempt({ wordId, correct, stage: stageName, durationS })
      if (round !== attemptRound) return
      attemptResults.set(wordId, result)
      attemptStats.success += 1
    } catch (err) {
      if (round !== attemptRound) return
      attemptStats.failed += 1
      attemptNeedLogin.value = isSessionExpired(err)
      attemptError.value = err instanceof Error ? err.message : '复习状态同步失败'
    } finally {
      if (round === attemptRound) attemptStats.pending = Math.max(0, attemptStats.pending - 1)
    }
  })
}

const currentAttempt = computed(() => {
  const id = current.value?.id
  return id ? (attemptResults.get(id) ?? null) : null
})

function attemptHint(r: WordAttemptResult): string {
  const stateLabel = r.state === 'new' ? '新词' : r.state === 'learning' ? '巩固中' : '复习巩固'
  if (!r.dueAt) return `已同步 · ${stateLabel}，复习时间以服务端为准`
  const days = Math.max(1, Math.ceil((new Date(r.dueAt).getTime() - Date.now()) / 86400000))
  return `${stateLabel} · ${days} 天后复习`
}

function nextWord() {
  const id = currentId.value
  const draft = drafts.get(id)
  if (draft) draft.stage = 'done'
  const ids = visibleIds.value
  const from = ids.indexOf(id)
  let next = ''
  for (let step = 1; step <= ids.length; step += 1) {
    const candidate = ids[(from + step) % ids.length]
    if (drafts.get(candidate)?.stage !== 'done') {
      next = candidate
      break
    }
  }
  if (!next) {
    summaryShown.value = true
    void refreshTodayProgress()
    return
  }
  previousWord.value = itemsById.value.get(id)?.word ?? ''
  currentId.value = next
  const nextDraft = drafts.get(next)
  if (nextDraft) nextDraft.stageStartedAt = Date.now()
  focusHeading()
}

function jumpTo(id: string) {
  if (!visibleIds.value.includes(id)) return
  currentId.value = id
  summaryShown.value = false
  const draft = drafts.get(id)
  if (draft) draft.stageStartedAt = Date.now()
  focusHeading()
}

function resumeUnfinished() {
  const next = visibleIds.value.find((id) => drafts.get(id)?.stage !== 'done')
  if (!next) {
    summaryShown.value = true
    return
  }
  jumpTo(next)
}

function repracticeCurrent() {
  const id = currentId.value
  if (!id) return
  drafts.set(id, createDraft())
  focusHeading()
}

function setKindFilter(filter: WordKindFilter) {
  kindFilter.value = filter
  ensureCurrentVisible()
}

function setOrderMode(mode: WordOrderMode) {
  orderMode.value = mode
  orderIds.value = orderWordIds(words.value, mode)
}

function shuffleOnce() {
  orderMode.value = 'random'
  orderIds.value = orderWordIds(words.value, 'random')
}

function ensureCurrentVisible() {
  const ids = visibleIds.value
  if (!ids.length) return
  if (!ids.includes(currentId.value)) {
    const next = ids.find((id) => drafts.get(id)?.stage !== 'done') ?? ids[0]
    currentId.value = next
    summaryShown.value = false
    focusHeading()
  }
}

function openPlan() {
  planOpen.value = true
  void nextTick(() => planAnchor.value?.scrollIntoView({ block: 'nearest' }))
}

async function savePlan(input: { bookId: string; dailyNewWords: number }) {
  planSaving.value = true
  planError.value = ''
  planSavedNote.value = ''
  try {
    plan.value = await updateWordPlan(input)
    planSavedNote.value = `计划已保存：每日新词目标 ${plan.value.dailyNewWords} 个。本轮词单不变，下一轮生效。`
  } catch (err) {
    planError.value = err instanceof Error ? err.message : '学习计划保存失败，请重试'
  } finally {
    planSaving.value = false
  }
}

async function refreshTodayProgress() {
  try {
    const bundle = await fetchTodayBundle({ force: true })
    doneToday.value = bundle.activity.today.words
  } catch {
  }
}

function resetAll() {
  attemptRound += 1
  attemptResults.clear()
  attemptStats.success = 0
  attemptStats.failed = 0
  attemptStats.pending = 0
  attemptError.value = ''
  attemptNeedLogin.value = false
  previousWord.value = ''
  summaryShown.value = false
  drafts.clear()
  for (const item of words.value) drafts.set(item.id, createDraft())
  baseOrderIds.value = words.value.map((w) => w.id)
  if (!orderIds.value.length || orderMode.value === 'queue') {
    orderIds.value = [...baseOrderIds.value]
  } else {
    orderIds.value = orderWordIds(words.value, orderMode.value)
  }
  currentId.value = visibleIds.value[0] ?? ''
  focusHeading()
}

function onKeydown(event: KeyboardEvent) {
  if (summaryShown.value || !current.value) return
  const target = event.target as HTMLElement | null
  if (target && /^(input|textarea|select)$/i.test(target.tagName)) return
  const draft = drafts.get(currentId.value)
  if (!draft || draft.stage !== 'choose' || draft.chooseResult) return
  if (!/^[1-4]$/.test(event.key)) return
  const index = Number(event.key) - 1
  if (!options.value[index]) return
  event.preventDefault()
  pickOption(index)
}

const spellAnswerHidden = computed(
  () => currentDraft.value.stage === 'spell' && !currentDraft.value.spellAnswerVisible,
)
const canShareWord = computed(() => {
  const draft = currentDraft.value
  if (draft.stage === 'recog') return draft.revealed
  if (draft.stage === 'choose') return draft.chooseResult !== null
  if (draft.stage === 'spell') return draft.spellResult === 'correct' || draft.spellAnswerVisible
  return true
})

function askCoach() {
  const word = canShareWord.value ? current.value : undefined
  const prompt = word
    ? `我正在记单词 ${word.word}。\n词义：${word.meaning}\n${word.example ? `例句：${word.example}\n` : ''}${word.collocation ? `搭配：${word.collocation}\n` : ''}请用词根、联想或一个简短情境帮我记住这个词，并让我用它造句。词源拿不准时请省略。`
    : '我正在练习回忆词义和拼写。请给我一个可以立刻试的记忆方法。'
  void coach.openWithContext({
    subject: 'english',
    title: word ? `单词助记 · ${word.word}` : '单词记忆方法',
    source: word ? `/english/words#${word.id}` : '/english/words',
  }, prompt)
}

const maskedExample = computed(() => {
  if (!current.value) return ''
  const escaped = current.value.word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return current.value.example.replace(new RegExp(escaped, 'ig'), '______')
})

const doneSummary = computed(() => {
  if (useMock) return '这批词将在 2 天后进入下一轮复习。'
  const { success, failed, pending } = attemptStats
  if (pending > 0) return `还有 ${pending} 次作答正在同步，完成后显示复习安排。`
  if (failed > 0 && success === 0) {
    return `本次 ${failed} 次作答均未同步，未记录复习安排；可稍后重试。`
  }
  if (failed > 0) {
    return `已同步 ${success} 次作答，${failed} 次失败未记录；复习时间仅按成功同步的作答计算。`
  }
  if (success === 0) return '本次没有可同步的作答，未记录复习安排。'
  const dueList = [...attemptResults.values()]
    .map((r) => (r.dueAt ? new Date(r.dueAt).getTime() : null))
    .filter((t): t is number => t !== null)
  if (!dueList.length) return `已同步 ${success} 次作答，复习时间以服务端为准。`
  const days = Math.max(1, Math.ceil((Math.min(...dueList) - Date.now()) / 86400000))
  return `已同步 ${success} 次作答；最近的词 ${days} 天后复习。`
})
</script>

<template>
  <div class="mx-auto max-w-5xl space-y-4">
    <StudyWorkspaceHeader
      eyebrow="英语 · 背单词"
      title="背单词"
      description="先认词，再回忆，最后拼出来。词单可按字典序或随机背诵。"
      subject="english"
      back-to="/"
      back-label="返回今日学习"
    >
      <button class="btn-ghost mt-3 min-h-11" @click="askCoach"><Sparkles class="h-4 w-4" aria-hidden="true" />{{ canShareWord && current ? 'AI 助记' : 'AI 记忆方法' }}</button>
    </StudyWorkspaceHeader>

    <Transition name="study-load" mode="out-in">
    <div v-if="loading" class="card overflow-hidden">
      <div class="skeleton h-44 w-full" />
      <div class="space-y-3 p-5">
        <Skeleton variant="text" :lines="3" />
      </div>
    </div>

    <div v-else-if="loadError" class="card p-6">
      <h2 class="font-display text-xl font-medium text-ink">词单暂时没有加载成功</h2>
      <p class="mt-2 text-sm leading-6 text-danger" role="alert">{{ loadError }}</p>
      <button class="btn-ink mt-4" @click="load"><RefreshCw class="h-4 w-4" aria-hidden="true" />重新加载</button>
      <button v-if="needLogin" class="btn-ghost mt-2" type="button" @click="loginAgain">
        <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
      </button>
    </div>

    <div v-else-if="!words.length" class="card p-8 text-center">
      <CheckCircle2 class="mx-auto h-9 w-9 text-english" aria-hidden="true" />
      <h2 class="mt-4 font-display text-2xl font-medium text-ink">暂时没有待练单词</h2>
      <p class="mt-2 text-sm leading-6 text-ink-soft">暂无新词或到期复习，稍后再来，或请 AI 梳理记忆方法。</p>
      <button class="btn-ghost mt-5" @click="load"><RefreshCw class="h-4 w-4" aria-hidden="true" />刷新词单</button>
    </div>

    <div v-else class="space-y-4">
      <WordGoalMeter
        :round-done="completedCount"
        :round-total="visibleIds.length"
        :daily-new-words="plan.dailyNewWords"
        :done-today="doneToday"
        :new-count="newCount"
        :review-count="reviewCount"
        @adjust-plan="openPlan"
      />

      <WordOrderBar
        :counts="counts"
        :filter="kindFilter"
        :mode="orderMode"
        @update:filter="setKindFilter"
        @update:mode="setOrderMode"
        @shuffle="shuffleOnce"
      />

      <p
        v-if="attemptError"
        class="mx-auto max-w-3xl rounded-xl border border-danger/25 bg-surface p-3 text-[13px] text-danger"
        aria-live="polite"
      >
        复习状态同步失败（{{ attemptStats.failed }} 次）：{{ attemptError }}
        <button
          v-if="attemptNeedLogin"
          type="button"
          class="ml-2 inline-flex min-h-8 items-center gap-1 underline underline-offset-2"
          @click="loginAgain"
        >
          <LogIn class="h-3.5 w-3.5" aria-hidden="true" />重新登录
        </button>
      </p>

      <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,1.85fr)_minmax(0,1fr)]">
        <div class="min-w-0 space-y-4">
          <div v-if="!visibleIds.length" class="card p-8 text-center">
            <h2 class="font-display text-xl font-medium text-ink">这个分类下暂时没有词目</h2>
            <p class="mt-2 text-sm leading-6 text-ink-soft">换一个分类看看，或切回「全部」。</p>
            <button class="btn-ghost mt-4" @click="setKindFilter('all')">看全部词目</button>
          </div>

          <div v-else-if="summaryShown" class="card p-8 text-center">
            <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
            <p class="mt-3 font-display text-xl font-medium text-ink">本轮词单完成</p>
            <p class="mt-1.5 text-[15px] text-ink-faint">
              新学 {{ newCount }} 词 · 复习 {{ reviewCount }} 词。{{ doneSummary }}
            </p>
            <p class="mt-1 text-[13px] text-ink-faint">
              今日计划目标 {{ plan.dailyNewWords }} 个新词；要按新计划再取一批，可在右侧学习计划里刷新词单。
            </p>
            <button class="btn-ink mt-5" @click="resetAll"><RefreshCw class="h-4 w-4" />再练这组</button>
          </div>

          <div v-else-if="current && currentDraft.stage === 'done'" class="card p-8 text-center">
            <CheckCircle2 class="mx-auto h-9 w-9 text-success" aria-hidden="true" />
            <p class="mt-3 font-display text-xl font-medium text-ink">{{ current.word }} 这一轮已经练完</p>
            <p class="mt-1.5 text-[15px] text-ink-faint">{{ current.meaning }}</p>
            <div class="mt-5 flex flex-wrap justify-center gap-2">
              <button class="btn-ink" @click="resumeUnfinished">回到没练完的词</button>
              <button class="btn-ghost" @click="repracticeCurrent">重练这个词</button>
            </div>
          </div>

          <div v-else-if="current && currentDraft.stage !== 'done'" class="min-w-0 space-y-4">
            <p v-if="previousWord" class="text-sm leading-6 text-ink-soft" role="status">已完成 {{ previousWord }}，继续下一个词。</p>
            <ol class="grid grid-cols-3 border-y border-line py-4" aria-label="当前单词练习步骤">
              <li v-for="(step, i) in steps" :key="step.key" class="flex min-w-0 items-start gap-2 px-2 sm:px-4" :aria-current="currentDraft.stage === step.key ? 'step' : undefined">
                <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs tabular-nums" :class="i <= stepIndex ? 'bg-ink text-surface' : 'bg-ink/[0.05] text-ink-faint'">
                  <Check v-if="i < stepIndex" class="h-3.5 w-3.5" aria-hidden="true" /><template v-else>{{ i + 1 }}</template>
                </span>
                <div class="min-w-0"><p class="text-sm font-medium" :class="currentDraft.stage === step.key ? 'text-ink' : 'text-ink-faint'">{{ step.label }}</p><p class="mt-1 hidden text-xs leading-5 text-ink-faint sm:block">{{ step.hint }}</p></div>
              </li>
            </ol>
            <div class="card overflow-hidden">
              <div class="relative overflow-hidden border-b border-line bg-ink/[0.02] px-5 pb-8 pt-16 text-center md:pb-10">
                <span
                  class="absolute left-4 top-4 chip"
                  :class="current.isNew ? 'bg-english/[0.06] text-english' : 'bg-warn/10 text-warn'"
                >
                  {{ current.isNew ? '新词' : '到期复习' }} · {{ kindLabel }}
                </span>
                <SpeakButton
                  :key="current.id"
                  ref="wordSpeakRef"
                  class="absolute right-4 top-4"
                  :text="current.word"
                  label="朗读单词"
                  @error="(message: string) => (wordSpeakError = message)"
                />
                <h2 ref="wordHeading" class="scroll-mt-20 break-words font-display text-[clamp(1.6rem,6vw,3.25rem)] font-medium leading-tight tracking-[-0.02em] text-ink" tabindex="-1">
                  <span
                    id="word-spelling-answer"
                    lang="en"
                    :class="{ 'inline-block select-none blur-xl': spellAnswerHidden }"
                    :aria-hidden="spellAnswerHidden"
                  >{{ current.word }}</span>
                </h2>
                <p class="mt-2 text-base text-ink-soft">{{ current.phonetic }} <span class="text-ink-faint">· {{ current.pos }}</span></p>
                <button
                  v-if="currentDraft.stage === 'spell'"
                  type="button"
                  class="btn-ghost mt-3 min-h-11"
                  :aria-pressed="currentDraft.spellAnswerVisible"
                  aria-controls="word-spelling-answer"
                  @click="currentDraft.spellAnswerVisible = !currentDraft.spellAnswerVisible"
                >
                  <EyeOff v-if="currentDraft.spellAnswerVisible" class="h-4 w-4" aria-hidden="true" />
                  <Eye v-else class="h-4 w-4" aria-hidden="true" />
                  {{ currentDraft.spellAnswerVisible ? '隐藏答案' : '显示答案' }}
                </button>
                <p
                  v-if="wordSpeakError"
                  class="mt-2 text-2xs text-danger"
                  aria-live="polite"
                >
                  {{ wordSpeakError }}
                  <button
                    v-if="!useMock && browserTtsSupported"
                    type="button"
                    class="ml-1 underline underline-offset-2 hover:text-danger/80"
                    @click="wordSpeakRef?.speakBrowser()"
                  >改用浏览器朗读</button>
                </p>
              </div>

              <div v-if="currentDraft.stage === 'recog'" class="p-5 text-center">
                <p class="text-[15px] text-ink-faint">先在心里回忆词义，再告诉我结果</p>
                <div v-if="currentDraft.revealed" class="mt-4 space-y-2 rounded-xl bg-ink/[0.02] p-4 text-left">
                  <p class="text-[17px] font-medium text-ink">{{ current.meaning }}</p>
                  <div v-if="current.example" class="flex items-start gap-1.5">
                    <p class="min-w-0 flex-1 break-words text-[15px] leading-7 text-ink-soft" lang="en">{{ current.example }}</p>
                    <SpeakButton
                      :key="current.id"
                      ref="exampleSpeakRef"
                      :text="current.example"
                      label="朗读例句"
                      @error="(message: string) => (exampleSpeakError = message)"
                    />
                  </div>
                  <p
                    v-if="exampleSpeakError"
                    class="text-2xs text-danger"
                    aria-live="polite"
                  >
                    {{ exampleSpeakError }}
                    <button
                      v-if="!useMock && browserTtsSupported"
                      type="button"
                      class="ml-1 underline underline-offset-2 hover:text-danger/80"
                      @click="exampleSpeakRef?.speakBrowser()"
                    >改用浏览器朗读</button>
                  </p>
                  <p class="text-[15px] text-ink-faint">{{ current.exampleZh }}</p>
                  <p class="text-[15px] text-english">{{ current.collocation }}</p>
                </div>
                <div class="mt-4 flex flex-wrap justify-center gap-2">
                  <template v-if="!currentDraft.revealed">
                    <button class="btn-ink" @click="knowWord">认识，进入回忆</button>
                    <button class="btn-ghost" @click="revealMeaning"><Eye class="h-4 w-4" />不认识，看词义</button>
                  </template>
                  <button v-else class="btn-ink" @click="startChoose">进入回忆选义</button>
                </div>
                <p class="mt-3 text-xs leading-5 text-ink-faint">选「认识」按记住算，选「不认识」看词义后继续。</p>
              </div>

              <div v-else-if="currentDraft.stage === 'choose'" class="p-5">
                <p class="text-center text-[15px] text-ink-faint">选出「{{ current.word }}」的核心词义，可按 1-4 键快选</p>
                <div class="mt-4 grid gap-2">
                  <button
                    v-for="(o, i) in options"
                    :key="i"
                    class="flex items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm transition-colors"
                    :class="
                      currentDraft.choosePick === i
                        ? o.correct
                          ? 'border-success/50 bg-success/[0.06] text-success'
                          : 'border-danger/50 bg-danger/[0.06] text-danger'
                        : o.correct && currentDraft.chooseResult
                          ? 'border-success/50 bg-success/[0.06] text-success'
                          : 'border-line text-ink-soft hover:border-english/30 hover:text-ink'
                    "
                    :disabled="currentDraft.chooseResult !== null"
                    :aria-keyshortcuts="String(i + 1)"
                    @click="pickOption(i)"
                  >
                    <span class="flex min-w-0 items-baseline gap-2">
                      <span class="text-xs tabular-nums text-ink-faint">{{ i + 1 }}</span>
                      <span class="min-w-0 break-words">{{ o.text }}</span>
                    </span>
                    <Check
                      v-if="currentDraft.chooseResult && o.correct"
                      class="h-4 w-4 shrink-0 text-success"
                      aria-hidden="true"
                    />
                    <X
                      v-else-if="currentDraft.chooseResult && currentDraft.choosePick === i && !o.correct"
                      class="h-4 w-4 shrink-0 text-danger"
                      aria-hidden="true"
                    />
                  </button>
                </div>
                <div v-if="currentDraft.chooseResult" class="mt-4 flex flex-wrap items-center justify-between gap-3">
                  <p
                    class="flex items-center gap-1.5 text-[15px]"
                    :class="currentDraft.chooseResult === 'correct' ? 'text-success' : 'text-danger'"
                    aria-live="polite"
                  >
                    <Check v-if="currentDraft.chooseResult === 'correct'" class="h-4 w-4" aria-hidden="true" />
                    <X v-else class="h-4 w-4" aria-hidden="true" />
                    {{ currentDraft.chooseResult === 'correct' ? '词义选对了，接下来试试拼写。' : '正确词义已标出，记住后再试试拼写。' }}
                  </p>
                  <button class="btn-ink shrink-0" @click="enterSpell">进入拼写</button>
                </div>
              </div>

              <div v-else-if="currentDraft.stage === 'spell'" class="p-5">
                <p class="text-[17px] font-medium text-ink">{{ current.meaning }}</p>
                <p class="mt-2 text-[16px] leading-8 text-ink-soft">{{ maskedExample }}</p>
                <p class="mt-1 text-[15px] text-ink-faint">{{ current.exampleZh }}</p>
                <label for="word-spelling" class="label mt-4">我的拼写<template v-if="kindLabel === '词组'">（写完整词组）</template></label>
                <div class="flex gap-2">
                  <input
                    id="word-spelling"
                    v-model="currentDraft.spellInput"
                    class="input min-w-0 flex-1"
                    lang="en"
                    autocomplete="off"
                    autocapitalize="off"
                    :spellcheck="false"
                    :placeholder="spellPlaceholder"
                    :disabled="currentDraft.spellResult === 'correct'"
                    aria-label="拼写输入框"
                    @keydown.enter="checkSpell"
                  />
                  <button
                    v-if="currentDraft.spellResult !== 'correct'"
                    class="btn-ink"
                    :disabled="!currentDraft.spellInput.trim()"
                    @click="checkSpell"
                  >检查</button>
                </div>
                <div v-if="currentDraft.spellResult" class="mt-3" aria-live="polite">
                  <p v-if="currentDraft.spellResult === 'correct'" class="flex items-center gap-1.5 text-[15px] font-medium text-success">
                    <Check class="h-4 w-4" aria-hidden="true" />
                    <span>拼写正确<template v-if="currentDraft.spellAnswerVisible"> · {{ current.word }} {{ current.phonetic }} · {{ current.collocation }}</template></span>
                  </p>
                  <div v-else class="rounded-xl bg-danger/[0.04] p-3">
                    <p class="flex items-center gap-1.5 text-[15px] text-danger">
                      <X class="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span class="min-w-0 break-words">拼写有误：{{ currentDraft.checkedSpelling }}<template v-if="currentDraft.spellAnswerVisible"> → 正确为 {{ current.word }}</template></span>
                    </p>
                  </div>
                  <p v-if="!useMock && currentAttempt" class="mt-1.5 text-[13px] text-ink-faint">
                    {{ attemptHint(currentAttempt) }}
                  </p>
                  <div class="mt-4 flex flex-wrap gap-2">
                    <button class="btn-ink" @click="nextWord">
                      {{ completedCount >= visibleIds.length - 1 ? '完成本轮词单' : '下一个词' }}
                    </button>
                    <button v-if="canShareWord" class="btn-ghost" @click="askCoach"><Sparkles class="h-4 w-4" aria-hidden="true" />请 AI 帮我记住</button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div ref="planAnchor" class="min-w-0 space-y-4">
          <WordQueueList :items="queueItems" :current-id="currentId" @jump="jumpTo" />
          <WordPlanCard
            v-model:open="planOpen"
            :books="books"
            :prefs="plan"
            :saving="planSaving"
            :error="planError"
            :saved-note="planSavedNote"
            :load-error="planLoadError"
            :progress="bookProgress"
            @save="savePlan"
            @refresh-round="load"
          />
        </div>
      </div>
    </div>
    </Transition>
  </div>
</template>
