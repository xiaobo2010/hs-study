<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { BookOpen, ListChecks, LogIn, PenLine, Sparkles, SpellCheck, TextCursorInput } from '@lucide/vue'
import type { ChoiceQuestion, GrammarBlank, GrammarClozeBlank, PracticeSet } from '@/mock/types'
import {
  fetchPracticeSet,
  generatePractice,
  submitPracticeAnswers,
  type PracticeGenerateType,
  type PracticeSubmitResult,
} from '@/api/english'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import OcrInput from '@/components/OcrInput.vue'
import { useCoachStore } from '@/stores/coach'
import { questionCoachDraft } from '@/views/questionCoachDraft'
import { useMock } from '@/lib/mode'
import { ApiError, isSessionExpired, loginAgain } from '@/api/client'

const tabs = [
  { key: 'vocab', title: '词汇单选', icon: ListChecks },
  { key: 'grammar', title: '语法填空', icon: SpellCheck },
  { key: 'gcloze', title: '语篇语法', icon: TextCursorInput },
  { key: 'cloze', title: '完形填空', icon: BookOpen },
  { key: 'reading', title: '短篇阅读', icon: PenLine },
] as const

type TabKey = (typeof tabs)[number]['key']
const route = useRoute()
const router = useRouter()
const coach = useCoachStore()
const active = computed<TabKey>(() => tabs.find((tab) => tab.key === route.query.exercise)?.key ?? 'vocab')
const inWorkspace = computed(() => tabs.some((tab) => tab.key === route.query.exercise))
const questionIndex = ref(0)
const loadError = ref('')
const needLogin = ref(false)
let alive = true
let setSequence = 0
onBeforeUnmount(() => { alive = false; setSequence++ })
watch(() => route.query.exercise, () => {
  questionIndex.value = 0
  submitError.value = ''
  if (active.value === 'gcloze' || active.value === 'cloze') {
    genType.value = active.value === 'gcloze' ? 'grammar_cloze' : 'reading_cloze'
  }
})

function enterExercise(key: TabKey) {
  void router.push({ path: '/english/practice', query: { exercise: key } })
}
const set = ref<PracticeSet | null>(null)
const loading = ref(true)

const vocabPick = ref<Record<string, number>>({})
const vocabSubmitted = ref(false)
const grammarInput = ref<Record<string, string>>({})
const grammarSubmitted = ref(false)
const gclozeInput = ref<Record<number, string>>({})
const gclozeSubmitted = ref(false)
const clozePick = ref<number[]>([])
const clozeSubmitted = ref(false)
const readingPick = ref<Record<string, number>>({})
const readingSubmitted = ref(false)

const genType = ref<PracticeGenerateType>(active.value === 'cloze' ? 'reading_cloze' : 'grammar_cloze')
const genTopic = ref('')
const genDifficulty = ref('')
const genDifficulties = ['', '基础', '中档', '拔高']
const genLoading = ref(false)
const genError = ref('')
const genMessage = ref('')

const submitting = ref(false)
const submitError = ref('')
const vocabResult = ref<PracticeSubmitResult | null>(null)
const grammarResult = ref<PracticeSubmitResult | null>(null)
const readingResult = ref<PracticeSubmitResult | null>(null)

async function loadSet() {
  const sequence = ++setSequence
  loading.value = true
  loadError.value = ''
  needLogin.value = false
  try {
    const fresh = await fetchPracticeSet()
    if (!alive || sequence !== setSequence) return
    set.value = fresh
    clozePick.value = new Array(fresh.cloze.questions.length).fill(-1)
  } catch (error) {
    if (alive && sequence === setSequence) {
      needLogin.value = isSessionExpired(error)
      loadError.value = error instanceof ApiError ? error.message : '练习加载失败，请重试'
    }
  } finally {
    if (alive && sequence === setSequence) loading.value = false
  }
}
onMounted(loadSet)

const questionCount = computed(() => {
  if (!set.value) return 0
  if (active.value === 'vocab') return set.value.vocab.length
  if (active.value === 'grammar') return set.value.grammar.length
  if (active.value === 'reading') return set.value.reading.questions.length
  if (active.value === 'cloze') return set.value.cloze.questions.length
  return set.value.grammarCloze?.blanks.length ? 1 : 0
})
const canGenerate = computed(() => active.value === 'gcloze' || active.value === 'cloze')
const currentTitle = computed(() => tabs.find((tab) => tab.key === active.value)?.title ?? '英语练习')
const currentContext = computed(() => {
  const paper = set.value
  if (!paper) return ''
  const i = questionIndex.value
  if (active.value === 'grammar') {
    const q = paper.grammar[i]
    return q ? `题目：${q.sentence}\n我的答案：${grammarInput.value[q.id] || '尚未作答'}` : ''
  }
  if (active.value === 'gcloze') {
    const exercise = paper.grammarCloze
    if (!exercise?.blanks.length) return ''
    const filled = exercise.blanks
      .map((blank) => `第 ${blank.no} 空${blank.given ? `（提示词 ${blank.given}）` : ''}：${gclozeInput.value[blank.no] || '尚未作答'}`)
      .join('\n')
    return `我的填空：\n${filled}\n题篇：${exercise.passage}`
  }
  if (active.value === 'cloze') {
    const q = paper.cloze.questions[i]
    return q ? `第 ${i + 1} 空，选项：${q.options.join(' / ')}\n我的选项：${clozePick.value[i] >= 0 ? q.options[clozePick.value[i]] : '尚未作答'}\n文章：${paper.cloze.passage}` : ''
  }
  const q = active.value === 'vocab' ? paper.vocab[i] : paper.reading.questions[i]
  if (!q) return ''
  const picked = active.value === 'vocab' ? vocabPick.value[q.id] : readingPick.value[q.id]
  return `题目：${q.stem}\n选项：${q.options.join(' / ')}\n我的选项：${picked === undefined ? '尚未作答' : q.options[picked]}${active.value === 'reading' ? `\n文章：${paper.reading.passage}` : ''}`
})

function askCoach() {
  const content = currentContext.value
  if (!content) return
  const title = active.value === 'gcloze' ? currentTitle.value : `${currentTitle.value} · 第 ${questionIndex.value + 1} 题`
  void coach.openWithContext({ subject: 'english', title, source: route.fullPath, content },
    questionCoachDraft('请围绕下面这道题引导我思考，先给一个可操作的提示。', content))
}

function appendGrammar(id: string, text: string) {
  if (grammarSubmitted.value || submitting.value || active.value !== 'grammar' || !inWorkspace.value) return
  if (set.value?.grammar[questionIndex.value]?.id !== id) return
  grammarInput.value[id] = [grammarInput.value[id], text].filter(Boolean).join(' ')
}

const ocrBlank = ref(1)
watch(() => set.value?.grammarCloze, (exercise) => { ocrBlank.value = exercise?.blanks[0]?.no ?? 1 })
function appendCloze(text: string) {
  if (gclozeSubmitted.value || active.value !== 'gcloze' || !inWorkspace.value) return
  gclozeInput.value[ocrBlank.value] = [gclozeInput.value[ocrBlank.value], text].filter(Boolean).join(' ')
}

const vocabScore = computed(() => {
  if (!set.value) return 0
  return set.value.vocab.filter((q) => vocabPick.value[q.id] === q.answer).length
})

const grammarScore = computed(() => {
  if (!set.value) return 0
  return set.value.grammar.filter(
    (q) => (grammarInput.value[q.id] ?? '').trim().toLowerCase() === q.answer.toLowerCase(),
  ).length
})

const clozeScore = computed(() => {
  if (!set.value) return 0
  return set.value.cloze.questions.filter((q, i) => clozePick.value[i] === q.answer).length
})

type GclozeSegment = { kind: 'text'; text: string } | { kind: 'blank'; no: number }

const gclozeSegments = computed<GclozeSegment[]>(() => {
  const gc = set.value?.grammarCloze
  if (!gc) return []
  const segments: GclozeSegment[] = []
  const pattern = /___(\d+)___/g
  let cursor = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(gc.passage)) !== null) {
    if (match.index > cursor) segments.push({ kind: 'text', text: gc.passage.slice(cursor, match.index) })
    segments.push({ kind: 'blank', no: Number(match[1]) })
    cursor = match.index + match[0].length
  }
  if (cursor < gc.passage.length) segments.push({ kind: 'text', text: gc.passage.slice(cursor) })
  return segments
})

function blankByNo(no: number): GrammarClozeBlank | undefined {
  return set.value?.grammarCloze?.blanks.find((b) => b.no === no)
}

function blankCorrect(b: GrammarClozeBlank): boolean {
  return (gclozeInput.value[b.no] ?? '').trim().toLowerCase() === b.answer.trim().toLowerCase()
}

const gclozeFilled = computed(() => {
  const gc = set.value?.grammarCloze
  if (!gc) return 0
  return gc.blanks.filter((b) => (gclozeInput.value[b.no] ?? '').trim() !== '').length
})

const gclozeScore = computed(() => {
  const gc = set.value?.grammarCloze
  if (!gc) return 0
  return gc.blanks.filter((b) => blankCorrect(b)).length
})

function blankInputCls(no: number): string {
  const blank = blankByNo(no)
  if (!blank || !gclozeSubmitted.value) {
    return 'border-line bg-surface text-ink focus:border-focus/60 focus:ring-2 focus:ring-focus/15'
  }
  return blankCorrect(blank) ? 'border-success/50 bg-success/[0.06] text-success' : 'border-danger/50 bg-danger/[0.06] text-danger'
}

const readingScore = computed(() => {
  if (!set.value) return 0
  return set.value.reading.questions.filter((q) => readingPick.value[q.id] === q.answer).length
})

const vocabScoreShown = computed(() => (vocabResult.value ? vocabResult.value.score : vocabScore.value))
const vocabTotalShown = computed(() =>
  vocabResult.value ? vocabResult.value.total : (set.value?.vocab.length ?? 0),
)
const grammarScoreShown = computed(() => (grammarResult.value ? grammarResult.value.score : grammarScore.value))
const grammarTotalShown = computed(() =>
  grammarResult.value ? grammarResult.value.total : (set.value?.grammar.length ?? 0),
)
const readingScoreShown = computed(() => (readingResult.value ? readingResult.value.score : readingScore.value))
const readingTotalShown = computed(() =>
  readingResult.value ? readingResult.value.total : (set.value?.reading.questions.length ?? 0),
)

function detailOf(result: PracticeSubmitResult | null, id: string) {
  return result?.details.find((d) => d.id === id) ?? null
}

function feedbackText(result: PracticeSubmitResult | null, id: string, explanation: string): string {
  const errorType = result?.details.find((d) => d.id === id)?.errorType
  return [errorType, explanation].filter(Boolean).join(' · ')
}

function recommendedText(result: PracticeSubmitResult | null): string {
  if (result?.recommendedNext === 'repractice') return '错题过半，建议重做本组练习'
  if (result?.recommendedNext === 'words') return '词汇丢分较多，建议先去巩固单词'
  return ''
}

function optionCls(picked: number, answer: number, i: number) {
  if (picked === i) {
    return i === answer ? 'border-success/50 bg-success/[0.06] text-success' : 'border-danger/50 bg-danger/[0.06] text-danger'
  }
  if (i === answer) {
    return 'border-success/50 bg-success/[0.06] text-success'
  }
  return 'border-line text-ink-soft'
}

function vocabAnswer(q: ChoiceQuestion): number {
  const detail = detailOf(vocabResult.value, q.id)
  return detail && typeof detail.expected === 'number' ? detail.expected : q.answer
}

function vocabCorrect(q: ChoiceQuestion): boolean {
  const detail = detailOf(vocabResult.value, q.id)
  return detail ? detail.correct : vocabPick.value[q.id] === q.answer
}

function grammarCorrect(q: GrammarBlank): boolean {
  const detail = detailOf(grammarResult.value, q.id)
  if (detail) return detail.correct
  return (grammarInput.value[q.id] ?? '').trim().toLowerCase() === q.answer.toLowerCase()
}

function grammarExpected(q: GrammarBlank): string {
  const detail = detailOf(grammarResult.value, q.id)
  return detail && typeof detail.expected === 'string' ? detail.expected : q.answer
}

function readingAnswer(q: ChoiceQuestion): number {
  const detail = detailOf(readingResult.value, q.id)
  return detail && typeof detail.expected === 'number' ? detail.expected : q.answer
}

function readingCorrect(q: ChoiceQuestion): boolean {
  const detail = detailOf(readingResult.value, q.id)
  return detail ? detail.correct : readingPick.value[q.id] === q.answer
}

async function grade(key: 'vocab' | 'grammar' | 'reading', answers: Record<string, number | string>) {
  if (submitting.value || genLoading.value || loading.value) return
  submitting.value = true
  submitError.value = ''
  try {
    const result = await submitPracticeAnswers(answers)
    if (!alive) return
    if (key === 'vocab') vocabResult.value = result
    else if (key === 'grammar') grammarResult.value = result
    else readingResult.value = result
  } catch (err) {
    if (alive && active.value === key && inWorkspace.value) {
      submitError.value = err instanceof ApiError ? err.message : '判分请求失败，请稍后重试'
    }
    return
  } finally {
    submitting.value = false
  }
  if (key === 'vocab') vocabSubmitted.value = true
  else if (key === 'grammar') grammarSubmitted.value = true
  else readingSubmitted.value = true
}

async function submitVocab() {
  if (useMock) {
    vocabSubmitted.value = true
    return
  }
  const answers: Record<string, number | string> = {}
  for (const q of set.value?.vocab ?? []) answers[q.id] = vocabPick.value[q.id] ?? -1
  await grade('vocab', answers)
}

async function submitGrammar() {
  if (useMock) {
    grammarSubmitted.value = true
    return
  }
  const answers: Record<string, number | string> = {}
  for (const q of set.value?.grammar ?? []) answers[q.id] = (grammarInput.value[q.id] ?? '').trim()
  await grade('grammar', answers)
}

async function submitReading() {
  if (useMock) {
    readingSubmitted.value = true
    return
  }
  const answers: Record<string, number | string> = {}
  for (const q of set.value?.reading.questions ?? []) answers[q.id] = readingPick.value[q.id] ?? -1
  await grade('reading', answers)
}

async function runGenerate() {
  if (genLoading.value || submitting.value || loading.value) return
  const requestedType = genType.value
  const origin = route.fullPath
  genLoading.value = true
  genError.value = ''
  genMessage.value = ''
  try {
    await generatePractice({
      type: requestedType,
      topic: genTopic.value.trim() || undefined,
      difficulty: genDifficulty.value || undefined,
    })
    if (!alive) return
    if (useMock) genMessage.value = '演示模式：已模拟一次出题'
    else await reloadGenerated(requestedType, origin)
  } catch (err) {
    if (!alive) return
    genError.value =
      err instanceof ApiError
        ? err.status === 429
          ? '今日 AI 出题额度已用完，请明天再试'
          : err.code === 'job_timeout'
            ? '生成较慢，新题可能稍后就绪，稍后刷新看看'
            : err.message
        : '出题请求失败，请稍后重试'
  } finally {
    if (alive) genLoading.value = false
  }
}

async function reloadGenerated(type: PracticeGenerateType, origin: string) {
  const sequence = ++setSequence
  loading.value = true
  try {
    const fresh = await fetchPracticeSet()
    if (!alive || sequence !== setSequence) return
    const previous = set.value
    if (type === 'reading_cloze' || JSON.stringify(previous?.cloze) !== JSON.stringify(fresh.cloze)) {
      clozePick.value = new Array(fresh.cloze.questions.length).fill(-1)
      clozeSubmitted.value = false
    }
    if (type === 'grammar_cloze' || JSON.stringify(previous?.grammarCloze) !== JSON.stringify(fresh.grammarCloze)) {
      gclozeInput.value = {}
      gclozeSubmitted.value = false
    }
    set.value = previous ? { ...previous, cloze: fresh.cloze, grammarCloze: fresh.grammarCloze } : fresh
    if (active.value === 'cloze') questionIndex.value = Math.min(questionIndex.value, Math.max(fresh.cloze.questions.length - 1, 0))
    if (route.fullPath === origin) {
      questionIndex.value = 0
      enterExercise(type === 'reading_cloze' ? 'cloze' : 'gcloze')
    }
    genMessage.value = '新题已生成，练习卷已更新。'
  } catch {
    if (alive && sequence === setSequence) genError.value = '练习卷刷新失败，请稍后重试'
  } finally {
    if (alive && sequence === setSequence) loading.value = false
  }
}
</script>

<template>
  <div class="practice-page space-y-5">
    <StudyWorkspaceHeader
      eyebrow="英语 · 出题训练"
      :title="inWorkspace ? currentTitle : '英语练习'"
      :description="inWorkspace ? '读懂题意再作答，提交后回看解析。' : '选一个题型开始练习；语篇和完形可按主题出新题。'"
      subject="english"
      artwork="/workspace-art/english.webp"
      :back-to="inWorkspace ? '/english/practice' : '/'"
      :back-label="inWorkspace ? '返回题型' : '今日学习'"
    >
      <button v-if="inWorkspace && !loading && currentContext" type="button" class="btn-ghost mt-2 min-h-11" @click="askCoach">
        <Sparkles class="h-4 w-4" />{{ active === 'gcloze' ? '请教这篇语法题' : '请教这一题' }}
      </button>
    </StudyWorkspaceHeader>

    <div v-if="!inWorkspace" class="mb-6 grid gap-3 sm:grid-cols-2">
      <RouterLink
        v-for="t in tabs"
        :key="t.key"
        class="card flex min-h-28 items-center gap-4 p-5 text-left transition-colors hover:bg-sand/30"
        :to="{ path: '/english/practice', query: { exercise: t.key } }"
      >
        <component :is="t.icon" class="h-5 w-5 text-ink-soft" />
        <span class="flex-1"><span class="block font-display text-xl text-ink">{{ t.title }}</span><span class="mt-1 block text-sm text-ink-soft">{{ t.key === 'gcloze' || t.key === 'cloze' ? '通读语篇 · 按空作答 · 支持 AI 出题' : '逐题练习 · 整组提交 · 回看解析' }}</span></span>
        <span class="text-sm text-ink-soft">开始 →</span>
      </RouterLink>
    </div>

    <template v-if="inWorkspace">
    <nav v-if="!loading && questionCount > 1" class="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4" aria-label="练习题目导航">
      <button class="btn-ghost" :disabled="questionIndex === 0 || submitting" @click="questionIndex--">上一题</button>
      <label class="flex items-center gap-2 text-sm text-ink-soft">当前题目<select v-model="questionIndex" class="input w-auto" :disabled="submitting"><option v-for="n in questionCount" :key="n" :value="n - 1">第 {{ n }} / {{ questionCount }} 题</option></select></label>
      <button class="btn-ghost" :disabled="questionIndex >= questionCount - 1 || submitting" @click="questionIndex++">下一题</button>
    </nav>

    <details v-if="canGenerate" class="card px-4 sm:px-5" :open="!loading && !questionCount || undefined">
      <summary class="min-h-11 cursor-pointer py-3 text-sm font-medium text-ink">按主题生成练习</summary>
      <form class="grid items-end gap-3 border-t border-line py-4 sm:grid-cols-[1fr_0.7fr_1.4fr_auto]" @submit.prevent="runGenerate">
        <label class="min-w-0 text-sm text-ink-soft">题型
          <select v-model="genType" class="input mt-1 min-h-11" :disabled="genLoading">
            <option value="grammar_cloze">语篇语法填空</option>
            <option value="reading_cloze">完形填空</option>
          </select>
        </label>
        <label class="min-w-0 text-sm text-ink-soft">难度
          <select v-model="genDifficulty" class="input mt-1 min-h-11" :disabled="genLoading">
            <option v-for="d in genDifficulties" :key="d" :value="d">{{ d || '不限' }}</option>
          </select>
        </label>
        <label class="min-w-0 text-sm text-ink-soft">主题（选填）
          <input v-model="genTopic" class="input mt-1 min-h-11" placeholder="如：校园生活" :disabled="genLoading" />
        </label>
        <button type="submit" class="btn-soft min-h-11" :disabled="genLoading || loading || submitting">
          {{ genLoading ? '出题中…' : '生成新题' }}
        </button>
      </form>
    </details>
    <p v-if="genLoading" class="text-sm leading-6 text-ink-soft" role="status">正在出题，约一两分钟。</p>
    <p v-if="genMessage" class="text-sm leading-6 text-success" role="status">{{ genMessage }}</p>
    <p v-if="genError" class="text-sm leading-6 text-danger" role="alert">{{ genError }}</p>

    <Transition name="study-load" mode="out-in">
    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint" role="status">正在加载题目…</div>
    <div v-else-if="loadError" class="card p-6" role="alert"><p class="text-sm text-danger">{{ loadError }}</p><button class="btn-ghost mt-3" @click="loadSet">重新加载</button><button v-if="needLogin" class="btn-ghost mt-2" type="button" @click="loginAgain"><LogIn class="h-4 w-4" aria-hidden="true" />重新登录</button></div>
    <p v-else-if="!questionCount" class="card p-6 text-sm text-ink-soft" role="status">{{ canGenerate ? '暂无可用练习，可在上方生成一组。' : '这个题型暂时还没有练习。' }}</p>

    <div v-else-if="set && active === 'vocab'" class="space-y-4">
      <div v-for="q in set.vocab.slice(questionIndex, questionIndex + 1)" :key="q.id" class="card p-4 md:p-5">
        <p class="text-[17px] leading-8 text-ink">{{ questionIndex + 1 }}. {{ q.stem }}</p>
        <div class="mt-3 grid gap-2 sm:grid-cols-2">
          <button
            v-for="(o, i) in q.options"
            :key="i"
            class="min-h-11 break-words rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors"
            :class="
              vocabSubmitted
                ? optionCls(vocabPick[q.id] ?? -1, vocabAnswer(q), i)
                : vocabPick[q.id] === i
                  ? 'border-ink-soft bg-sand/50 text-ink'
                  : 'border-line text-ink-soft hover:bg-sand/30'
            "
            :disabled="vocabSubmitted || submitting"
            :aria-pressed="vocabPick[q.id] === i"
            @click="vocabPick[q.id] = i"
          >{{ String.fromCharCode(65 + i) }}. {{ o }}</button>
        </div>
        <div v-if="vocabSubmitted" class="mt-3 rounded-xl bg-ink/[0.02] p-3.5 text-[15px] leading-7 text-ink-soft">
          <span :class="vocabCorrect(q) ? 'text-success' : 'text-danger'">
            {{ vocabCorrect(q) ? '答对' : '答错' }}
          </span>
          · {{ feedbackText(vocabResult, q.id, q.explanation) }}
        </div>
      </div>
      <div class="card flex flex-wrap items-center justify-between gap-3 p-4">
        <p v-if="vocabSubmitted" class="text-sm font-medium" :class="vocabScoreShown >= 3 ? 'text-success' : 'text-warn'">
          得分 {{ vocabScoreShown }} / {{ vocabTotalShown }}
        </p>
        <p v-else class="text-xs text-ink-faint">已选 {{ Object.keys(vocabPick).length }} / {{ set.vocab.length }} 题</p>
        <p v-if="vocabSubmitted && recommendedText(vocabResult)" class="w-full text-sm text-warn">
          {{ recommendedText(vocabResult) }}
        </p>
        <p v-if="submitError" class="w-full text-sm text-danger">{{ submitError }}</p>
        <button
          class="btn-brand"
          :disabled="Object.keys(vocabPick).length < set.vocab.length || submitting || vocabSubmitted || genLoading"
          @click="submitVocab"
        >
          {{ submitting ? '判分中…' : vocabSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>

    <div v-else-if="set && active === 'grammar'" class="space-y-4">
      <div v-for="q in set.grammar.slice(questionIndex, questionIndex + 1)" :key="q.id" class="card p-4 md:p-5">
        <p class="text-[17px] leading-8 text-ink">
          {{ questionIndex + 1 }}. {{ q.sentence }}
        </p>
        <div class="mt-3 flex gap-2">
          <input
            v-model="grammarInput[q.id]"
            :aria-label="`第 ${questionIndex + 1} 题答案`"
            class="input min-h-11 max-w-xs text-base"
            :placeholder="q.given ? '填入括号内词汇的正确形式' : '填入一个虚词'"
            :disabled="grammarSubmitted || submitting"
          />
        </div>
        <OcrInput :key="q.id" class="mt-4" :disabled="grammarSubmitted || submitting" @recognized="appendGrammar(q.id, $event)" />
        <p class="mt-2 text-xs leading-5 text-ink-soft">识别文字追加到答案，校对单词和标点后提交。</p>
        <div v-if="grammarSubmitted" class="mt-3 rounded-xl bg-ink/[0.02] p-3.5 text-[15px] leading-7">
          <span :class="grammarCorrect(q) ? 'text-success' : 'text-danger'">
            {{ grammarCorrect(q) ? '答对' : '答错' }}
          </span>
          · 正确答案：{{ grammarExpected(q) }} · {{ feedbackText(grammarResult, q.id, q.explanation) }}
        </div>
      </div>
      <div class="card flex flex-wrap items-center justify-between gap-3 p-4">
        <p v-if="grammarSubmitted" class="text-sm font-medium" :class="grammarScoreShown >= 3 ? 'text-success' : 'text-warn'">
          得分 {{ grammarScoreShown }} / {{ grammarTotalShown }}
        </p>
        <p v-else class="text-xs text-ink-faint">语法填空共 {{ set.grammar.length }} 题，有提示词与纯空格两种</p>
        <p v-if="grammarSubmitted && recommendedText(grammarResult)" class="w-full text-sm text-warn">
          {{ recommendedText(grammarResult) }}
        </p>
        <p v-if="submitError" class="w-full text-sm text-danger">{{ submitError }}</p>
        <button class="btn-brand" :disabled="grammarSubmitted || submitting || genLoading" @click="submitGrammar">
          {{ submitting ? '判分中…' : grammarSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>

    <div v-else-if="set && active === 'gcloze'" class="space-y-4">
      <template v-if="set.grammarCloze">
        <div class="card p-5 md:p-6">
          <p class="mb-3 text-xs font-medium text-ink-soft">语篇语法填空 · 通读全文再动笔；无提示词每空限填一词，有提示词填其正确形式</p>
          <p class="max-w-[65ch] whitespace-pre-wrap break-words font-display text-[17px] leading-9 text-ink-soft" lang="en">
            <template v-for="(seg, si) in gclozeSegments" :key="si">
              <span v-if="seg.kind === 'text'">{{ seg.text }}</span>
              <span v-else class="mx-1 inline-flex max-w-full items-baseline gap-1">
                <span class="text-xs font-medium text-ink">{{ seg.no }}</span>
                <span v-if="blankByNo(seg.no)?.given" class="text-xs text-ink-faint">({{ blankByNo(seg.no)?.given }})</span>
                <input
                   v-model="gclozeInput[seg.no]"
                  :aria-label="`第 ${seg.no} 空答案`"
                  class="min-h-11 w-24 rounded-lg border px-2 py-0.5 text-center font-sans text-base outline-hidden transition-colors disabled:cursor-default"
                  :class="blankInputCls(seg.no)"
                  :disabled="gclozeSubmitted"
                />
              </span>
            </template>
          </p>
          <p v-if="!useMock" class="mt-3 text-xs leading-5 text-ink-faint">本节按随卷参考答案本地判分。</p>
        </div>
        <div v-if="!gclozeSubmitted" class="card space-y-3 p-4">
          <label class="flex flex-wrap items-center gap-2 text-sm text-ink-soft">图片答案填入<select v-model="ocrBlank" class="input w-auto"><option v-for="b in set.grammarCloze.blanks" :key="b.no" :value="b.no">第 {{ b.no }} 空</option></select></label>
          <OcrInput :key="`${set.grammarCloze.passage}:${ocrBlank}`" @recognized="appendCloze" />
          <p class="text-xs leading-5 text-ink-soft">识别文字追加到所选空格，逐空校对后提交。</p>
        </div>
        <div v-if="gclozeSubmitted" class="card p-4 md:p-5">
          <p class="mb-2 text-xs font-medium text-ink-soft">逐空解析</p>
          <div class="space-y-2">
            <p v-for="b in set.grammarCloze.blanks" :key="b.no" class="text-[15px] leading-7 text-ink-soft">
              <span :class="blankCorrect(b) ? 'text-success' : 'text-danger'">
                {{ b.no }}. {{ blankCorrect(b) ? '答对' : '答错' }}
              </span>
              · 正确答案：{{ b.answer }} · 考点：{{ b.point }} · {{ b.explanation }}
            </p>
          </div>
        </div>
        <div class="card flex flex-wrap items-center justify-between gap-3 p-4">
          <p
            v-if="gclozeSubmitted"
            class="text-sm font-medium"
            :class="gclozeScore >= 6 ? 'text-success' : 'text-warn'"
          >
            得分 {{ gclozeScore }} / {{ set.grammarCloze.blanks.length }}
          </p>
          <p v-else class="text-xs text-ink-faint">已填 {{ gclozeFilled }} / {{ set.grammarCloze.blanks.length }} 空</p>
          <button
            class="btn-brand"
            :disabled="gclozeFilled < set.grammarCloze.blanks.length || gclozeSubmitted"
            @click="gclozeSubmitted = true"
          >提交答案</button>
        </div>
      </template>
      <div v-else class="card p-8 text-center text-sm text-ink-faint">暂无语篇语法填空题，可用上方「AI 出题」生成一组。</div>
    </div>

    <div v-else-if="set && active === 'cloze'" class="space-y-4">
      <div class="card p-5 md:p-6">
        <p class="mb-3 text-xs font-medium text-ink-soft">完形填空 · 读懂主线再选词</p>
        <p class="max-w-[65ch] whitespace-pre-wrap break-words font-display text-[17px] leading-8 text-ink-soft" lang="en">{{ set.cloze.passage }}</p>
        <p v-if="!useMock" class="mt-3 text-xs leading-5 text-ink-faint">
          本组按随卷参考答案判分，提交后可查看逐空解析。
        </p>
      </div>
      <div v-for="q in set.cloze.questions.slice(questionIndex, questionIndex + 1)" :key="questionIndex" class="card p-4">
        <p class="text-[16px] font-medium text-ink">第 {{ questionIndex + 1 }} 空</p>
        <div class="mt-2.5 grid gap-2 sm:grid-cols-4">
          <button
            v-for="(o, oi) in q.options"
            :key="oi"
            class="min-h-11 break-words rounded-xl border px-3 py-2 text-left text-sm transition-colors"
            :class="
              clozeSubmitted
                ? optionCls(clozePick[questionIndex] ?? -1, q.answer, oi)
                : clozePick[questionIndex] === oi
                  ? 'border-ink-soft bg-sand/50 text-ink'
                  : 'border-line text-ink-soft hover:bg-sand/30'
            "
            :disabled="clozeSubmitted"
            :aria-pressed="clozePick[questionIndex] === oi"
            @click="clozePick[questionIndex] = oi"
          >{{ String.fromCharCode(65 + oi) }}. {{ o }}</button>
        </div>
        <div v-if="clozeSubmitted" class="mt-2.5 text-[15px] leading-7 text-ink-soft">
          <span :class="clozePick[questionIndex] === q.answer ? 'text-success' : 'text-danger'">
            {{ clozePick[questionIndex] === q.answer ? '答对' : '答错' }}
          </span>
          · {{ q.explanation }}
        </div>
      </div>
      <div class="card flex flex-wrap items-center justify-between gap-3 p-4">
        <p v-if="clozeSubmitted" class="text-sm font-medium" :class="clozeScore >= 4 ? 'text-success' : 'text-warn'">
          得分 {{ clozeScore }} / {{ set.cloze.questions.length }}
        </p>
        <p v-else class="text-xs text-ink-faint">已选 {{ clozePick.filter((p) => p >= 0).length }} / {{ set.cloze.questions.length }} 空</p>
        <button
          class="btn-brand"
          :disabled="clozePick.some((p) => p < 0) || clozeSubmitted"
          @click="clozeSubmitted = true"
        >提交答案</button>
      </div>
    </div>

    <div v-else-if="set && active === 'reading'" class="space-y-4">
      <div class="card p-5 md:p-6">
        <p class="mb-3 text-xs font-medium text-ink-soft">阅读理解 · 通读文章，回到原文寻找依据</p>
        <p class="max-w-[65ch] whitespace-pre-wrap break-words font-display text-[17px] leading-8 text-ink-soft" lang="en">{{ set.reading.passage }}</p>
      </div>
      <div v-for="q in set.reading.questions.slice(questionIndex, questionIndex + 1)" :key="q.id" class="card p-4">
        <p class="text-[16px] font-medium leading-8 text-ink">{{ questionIndex + 1 }}. {{ q.stem }}</p>
        <div class="mt-2.5 grid gap-2">
          <button
            v-for="(o, i) in q.options"
            :key="i"
            class="min-h-11 break-words rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors"
            :class="
              readingSubmitted
                ? optionCls(readingPick[q.id] ?? -1, readingAnswer(q), i)
                : readingPick[q.id] === i
                  ? 'border-ink-soft bg-sand/50 text-ink'
                  : 'border-line text-ink-soft hover:bg-sand/30'
            "
            :disabled="readingSubmitted || submitting"
            :aria-pressed="readingPick[q.id] === i"
            @click="readingPick[q.id] = i"
          >{{ String.fromCharCode(65 + i) }}. {{ o }}</button>
        </div>
        <div v-if="readingSubmitted" class="mt-2.5 text-[15px] leading-7 text-ink-soft">
          <span :class="readingCorrect(q) ? 'text-success' : 'text-danger'">
            {{ readingCorrect(q) ? '答对' : '答错' }}
          </span>
          · {{ feedbackText(readingResult, q.id, q.explanation) }}
        </div>
      </div>
      <div class="card flex flex-wrap items-center justify-between gap-3 p-4">
        <p v-if="readingSubmitted" class="text-sm font-medium" :class="readingScoreShown >= 2 ? 'text-success' : 'text-warn'">
          得分 {{ readingScoreShown }} / {{ readingTotalShown }}
        </p>
        <p v-else class="text-xs text-ink-faint">先读文章再看题，带着定位词回原文找答案</p>
        <p v-if="readingSubmitted && recommendedText(readingResult)" class="w-full text-sm text-warn">
          {{ recommendedText(readingResult) }}
        </p>
        <p v-if="submitError" class="w-full text-sm text-danger">{{ submitError }}</p>
        <button class="btn-brand" :disabled="readingSubmitted || submitting || genLoading" @click="submitReading">
          {{ submitting ? '判分中…' : readingSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>
    </Transition>
    </template>
  </div>
</template>

<style scoped>
.practice-page { max-width: 960px; margin-inline: auto; padding-bottom: max(24px, env(safe-area-inset-bottom)); }
.practice-page button, .practice-page select { min-height: 44px; }
@media (max-width: 639px) {
  .card.flex > .btn-brand { width: 100%; }
}
</style>
