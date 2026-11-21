<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { BookOpen, ListChecks, PenLine, Sparkles, SpellCheck, TextCursorInput } from 'lucide-vue-next'
import type { ChoiceQuestion, GrammarBlank, GrammarClozeBlank, PracticeSet } from '@/mock/types'
import {
  fetchPracticeSet,
  generatePractice,
  submitPracticeAnswers,
  type PracticeGenerateType,
  type PracticeSubmitResult,
} from '@/api/english'
import { PageHeader } from 'xiaobo-ui'
import { useMock } from '@/lib/mode'
import { ApiError } from '@/api/client'

const tabs = [
  { key: 'vocab', title: '词汇单选', icon: ListChecks },
  { key: 'grammar', title: '语法填空', icon: SpellCheck },
  { key: 'gcloze', title: '语篇语法', icon: TextCursorInput },
  { key: 'cloze', title: '完形填空', icon: BookOpen },
  { key: 'reading', title: '短篇阅读', icon: PenLine },
] as const

type TabKey = (typeof tabs)[number]['key']
const active = ref<TabKey>('vocab')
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

const genType = ref<PracticeGenerateType>('grammar_cloze')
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

onMounted(async () => {
  set.value = await fetchPracticeSet()
  clozePick.value = new Array(set.value.cloze.questions.length).fill(-1)
  loading.value = false
})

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
    return 'border-line bg-surface text-ink focus:border-english/50 focus:ring-2 focus:ring-english/15'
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
  if (i === answer && (picked !== -1 || submittedNow())) {
    return 'border-success/50 bg-success/[0.06] text-success'
  }
  return 'border-line text-ink-soft hover:border-english/30 hover:text-ink'
}

function submittedNow() {
  return vocabSubmitted.value || readingSubmitted.value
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
  submitting.value = true
  submitError.value = ''
  try {
    const result = await submitPracticeAnswers(answers)
    if (key === 'vocab') vocabResult.value = result
    else if (key === 'grammar') grammarResult.value = result
    else readingResult.value = result
  } catch (err) {
    submitError.value = err instanceof ApiError ? err.message : '判分请求失败，请稍后重试'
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
  if (genLoading.value) return
  genLoading.value = true
  genError.value = ''
  genMessage.value = ''
  try {
    await generatePractice({
      type: genType.value,
      topic: genTopic.value.trim() || undefined,
      difficulty: genDifficulty.value || undefined,
    })
  } catch (err) {
    genError.value =
      err instanceof ApiError
        ? err.status === 429
          ? '今日 AI 出题额度已用完，请明天再试'
          : err.code === 'job_timeout'
            ? '生成时间较长，新题可能稍后就绪，可稍后刷新页面查看'
            : err.message
        : '出题请求失败，请稍后重试'
    genLoading.value = false
    return
  }
  genLoading.value = false
  if (useMock) {
    genMessage.value = '演示模式：已模拟一次出题'
    return
  }
  await reloadGenerated(genType.value)
}

async function reloadGenerated(type: PracticeGenerateType) {
  loading.value = true
  try {
    const fresh = await fetchPracticeSet()
    set.value = fresh
    if (type === 'reading_cloze') {
      clozePick.value = new Array(fresh.cloze.questions.length).fill(-1)
      clozeSubmitted.value = false
    } else {
      gclozeInput.value = {}
      gclozeSubmitted.value = false
    }
  } catch {
    genError.value = '练习卷刷新失败，请稍后重试'
    loading.value = false
    return
  }
  loading.value = false
  active.value = type === 'reading_cloze' ? 'cloze' : 'gcloze'
  genMessage.value = '新题已生成，已更新下方练习卷'
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="英语 · 出题训练"
      title="出题训练"
      desc="词汇、语法、语篇、完形、阅读多种题型，做完即判，AI 还能按主题生成新卷。"
      accent="english"
    />

    <div class="mb-5 flex gap-1.5 overflow-x-auto pb-1">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="chip shrink-0 border transition-colors"
        :class="active === t.key ? 'border-english/30 bg-english/[0.06] font-medium text-english' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        @click="active = t.key"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.title }}
      </button>
    </div>

    <div v-if="!loading && (active === 'gcloze' || active === 'cloze')" class="card mb-4 p-4">
      <div class="flex flex-wrap items-end gap-3">
        <div>
          <span class="label">AI 出题</span>
          <div class="flex gap-1.5">
            <button
              type="button"
              class="chip border transition-colors"
              :class="genType === 'grammar_cloze' ? 'border-english/30 bg-english/[0.06] font-medium text-english' : 'border-line bg-surface text-ink-faint hover:text-ink'"
              :disabled="genLoading"
              @click="genType = 'grammar_cloze'"
            >语篇语法填空</button>
            <button
              type="button"
              class="chip border transition-colors"
              :class="genType === 'reading_cloze' ? 'border-english/30 bg-english/[0.06] font-medium text-english' : 'border-line bg-surface text-ink-faint hover:text-ink'"
              :disabled="genLoading"
              @click="genType = 'reading_cloze'"
            >完形填空</button>
          </div>
        </div>
        <div>
          <span class="label">难度</span>
          <div class="flex gap-1.5">
            <button
              v-for="d in genDifficulties"
              :key="d"
              type="button"
              class="chip border transition-colors"
              :class="genDifficulty === d ? 'border-english/30 bg-english/[0.06] font-medium text-english' : 'border-line bg-surface text-ink-faint hover:text-ink'"
              :disabled="genLoading"
              @click="genDifficulty = d"
            >{{ d || '不限' }}</button>
          </div>
        </div>
        <div class="min-w-[180px] flex-1">
          <label class="label">主题（选填）</label>
          <input
            v-model="genTopic"
            class="input"
            placeholder="如：校园生活 / 传统文化"
            :disabled="genLoading"
            @keydown.enter="runGenerate"
          />
        </div>
        <button class="btn-ink shrink-0" :disabled="genLoading" @click="runGenerate">
          <Sparkles class="h-4 w-4" />
          {{ genLoading ? '出题中…' : '生成新题' }}
        </button>
      </div>
      <p v-if="genLoading" class="mt-3 text-xs leading-5 text-ink-faint">AI 正在出题，通常需要一两分钟，请勿重复点击。</p>
      <p v-if="genMessage" class="mt-3 text-xs leading-5 text-success">{{ genMessage }}</p>
      <p v-if="genError" class="mt-3 text-xs leading-5 text-danger">{{ genError }}</p>
    </div>

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在生成题目…</div>

    <div v-else-if="set && active === 'vocab'" class="space-y-4">
      <div v-for="(q, qi) in set.vocab" :key="q.id" class="card p-4 md:p-5">
        <p class="text-[17px] leading-8 text-ink">{{ qi + 1 }}. {{ q.stem }}</p>
        <div class="mt-3 grid gap-2 sm:grid-cols-2">
          <button
            v-for="(o, i) in q.options"
            :key="i"
            class="rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors"
            :class="
              vocabSubmitted
                ? optionCls(vocabPick[q.id] ?? -1, vocabAnswer(q), i)
                : vocabPick[q.id] === i
                  ? 'border-english/50 bg-english/[0.06] text-english'
                  : 'border-line text-ink-soft hover:border-english/30'
            "
            :disabled="vocabSubmitted"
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
          class="btn-ink"
          :disabled="Object.keys(vocabPick).length < set.vocab.length || submitting"
          @click="submitVocab"
        >
          {{ submitting ? '判分中…' : vocabSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>

    <div v-else-if="set && active === 'grammar'" class="space-y-4">
      <div v-for="(q, qi) in set.grammar" :key="q.id" class="card p-4 md:p-5">
        <p class="text-[17px] leading-8 text-ink">
          {{ qi + 1 }}. {{ q.sentence.replace('______', q.given ? `(${q.answer.slice(0, -3)}…)` : '______') }}
        </p>
        <div class="mt-3 flex gap-2">
          <input
            v-model="grammarInput[q.id]"
            class="input max-w-[240px]"
            :placeholder="q.given ? '填入括号内词汇的正确形式' : '填入一个虚词'"
            :disabled="grammarSubmitted"
          />
        </div>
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
        <button class="btn-ink" :disabled="grammarSubmitted || submitting" @click="submitGrammar">
          {{ submitting ? '判分中…' : grammarSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>

    <div v-else-if="set && active === 'gcloze'" class="space-y-4">
      <template v-if="set.grammarCloze">
        <div class="card p-5 md:p-6">
          <p class="mb-3 text-xs font-medium text-ink-soft">语篇语法填空 · 通读全文再动笔；无提示词每空限填一词，有提示词填其正确形式</p>
          <p class="text-[17px] leading-9 text-ink-soft">
            <template v-for="(seg, si) in gclozeSegments" :key="si">
              <span v-if="seg.kind === 'text'">{{ seg.text }}</span>
              <span v-else class="mx-1 inline-flex items-baseline gap-1">
                <span class="text-xs font-semibold text-english">{{ seg.no }}</span>
                <span v-if="blankByNo(seg.no)?.given" class="text-xs text-ink-faint">({{ blankByNo(seg.no)?.given }})</span>
                <input
                  v-model="gclozeInput[seg.no]"
                  class="w-28 rounded-lg border px-2 py-0.5 text-center text-[15px] outline-none transition-colors disabled:cursor-default"
                  :class="blankInputCls(seg.no)"
                  :disabled="gclozeSubmitted"
                />
              </span>
            </template>
          </p>
          <p v-if="!useMock" class="mt-3 text-xs leading-5 text-ink-faint">本节按随卷参考答案本地判分。</p>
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
            class="btn-ink"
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
        <p class="text-[17px] leading-9 text-ink-soft">{{ set.cloze.passage }}</p>
        <p v-if="!useMock" class="mt-3 text-xs leading-5 text-ink-faint">
          后端 practice/submit 以题目 id 判分，完形逐空暂无服务端 id，本节按参考答案本地判分。
        </p>
      </div>
      <div v-for="(q, i) in set.cloze.questions" :key="i" class="card p-4">
        <p class="text-[16px] font-medium text-ink">第 {{ i + 1 }} 空</p>
        <div class="mt-2.5 grid gap-2 sm:grid-cols-4">
          <button
            v-for="(o, oi) in q.options"
            :key="oi"
            class="rounded-xl border px-3 py-2 text-left text-sm transition-colors"
            :class="
              clozeSubmitted
                ? optionCls(clozePick[i] ?? -1, q.answer, oi)
                : clozePick[i] === oi
                  ? 'border-english/50 bg-english/[0.06] text-english'
                  : 'border-line text-ink-soft hover:border-english/30'
            "
            :disabled="clozeSubmitted"
            @click="clozePick[i] = oi"
          >{{ String.fromCharCode(65 + oi) }}. {{ o }}</button>
        </div>
        <div v-if="clozeSubmitted" class="mt-2.5 text-[15px] leading-7 text-ink-soft">
          <span :class="clozePick[i] === q.answer ? 'text-success' : 'text-danger'">
            {{ clozePick[i] === q.answer ? '答对' : '答错' }}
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
          class="btn-ink"
          :disabled="clozePick.some((p) => p < 0)"
          @click="clozeSubmitted = true"
        >提交答案</button>
      </div>
    </div>

    <div v-else-if="set && active === 'reading'" class="space-y-4">
      <div class="card p-5 md:p-6">
        <p class="mb-3 text-xs font-medium text-ink-soft">阅读理解 · Sleep and Teenagers</p>
        <p class="text-[17px] leading-9 text-ink-soft">{{ set.reading.passage }}</p>
      </div>
      <div v-for="(q, qi) in set.reading.questions" :key="q.id" class="card p-4">
        <p class="text-[16px] font-medium leading-8 text-ink">{{ qi + 1 }}. {{ q.stem }}</p>
        <div class="mt-2.5 grid gap-2">
          <button
            v-for="(o, i) in q.options"
            :key="i"
            class="rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors"
            :class="
              readingSubmitted
                ? optionCls(readingPick[q.id] ?? -1, readingAnswer(q), i)
                : readingPick[q.id] === i
                  ? 'border-english/50 bg-english/[0.06] text-english'
                  : 'border-line text-ink-soft hover:border-english/30'
            "
            :disabled="readingSubmitted"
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
        <button class="btn-ink" :disabled="readingSubmitted || submitting" @click="submitReading">
          {{ submitting ? '判分中…' : readingSubmitted ? '已提交' : '提交答案' }}
        </button>
      </div>
    </div>
  </div>
</template>
