<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ArrowRight, CalendarDays, Camera, CheckCircle2, CircleX, Clock3, LoaderCircle, LogIn, MessageCircle, NotebookPen, RefreshCw } from '@lucide/vue'
import { ApiError, isSessionExpired, loginAgain } from '@/api/client'
import { attemptDailyMath, currentDailyDate, fetchDailyMath, type DailyMath, type DailyMathResult } from '@/api/math'
import OcrInput from '@/components/OcrInput.vue'
import { useCoachStore } from '@/stores/coach'
import MathWorkspaceHero from './MathWorkspaceHero.vue'

const coach = useCoachStore()
const maxAnswerLength = 200
const daily = ref<DailyMath | null>(null)
const loading = ref(true)
const loadError = ref(false)
const needLogin = ref(false)
const staleNotice = ref('')
const refreshMessage = ref('')
const answer = ref('')
const answerInput = ref<HTMLTextAreaElement | null>(null)
const submittedAnswer = ref('')
const submitting = ref(false)
const attemptError = ref('')
const result = ref<DailyMathResult | null>(null)
const ocrOpen = ref(false)
const ocrDraft = ref<string | null>(null)
const ocrReviewLength = computed(() => ocrDraft.value?.trim().length ?? 0)
const displayDate = computed(() => daily.value?.date.replace(/-/g, ' / '))
let loadedOn = ''
let clock: number

async function load() {
  loading.value = true
  daily.value = null
  loadError.value = false
  needLogin.value = false
  staleNotice.value = ''
  refreshMessage.value = ''
  answer.value = ''
  submittedAnswer.value = ''
  ocrOpen.value = false
  ocrDraft.value = null
  result.value = null
  attemptError.value = ''
  try {
    const requestedOn = currentDailyDate()
    daily.value = await fetchDailyMath({
      onCacheFallback: ({ storedAt }) => {
        staleNotice.value = `当前为离线缓存（${new Date(storedAt).toLocaleString()}），联网后请重新加载。`
      },
    })
    loadedOn = daily.value.date === currentDailyDate() ? daily.value.date : requestedOn
    checkDay()
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function checkDay() {
  if (!daily.value || currentDailyDate() === loadedOn || refreshMessage.value) return
  refreshMessage.value = '新的一天开始了，加载今天的挑战继续练习。'
}

function addRecognized(text: string) {
  checkDay()
  if (!ocrOpen.value || !daily.value?.problem || refreshMessage.value || submitting.value || !text.trim()) return
  ocrDraft.value = [ocrDraft.value?.trimEnd(), text.trim()].filter(Boolean).join('\n')
}

async function applyRecognized() {
  checkDay()
  const reviewed = ocrDraft.value?.trim()
  if (refreshMessage.value || submitting.value || !reviewed || reviewed.length > maxAnswerLength) return
  answer.value = reviewed
  attemptError.value = ''
  ocrDraft.value = null
  ocrOpen.value = false
  await nextTick()
  answerInput.value?.focus()
}

function askCoach() {
  checkDay()
  const challenge = daily.value
  if (!challenge?.problem || refreshMessage.value || submitting.value) return
  const { date, problem } = challenge
  const feedback = result.value
  const details = [`题目：${problem.stem.slice(0, feedback ? 1150 : 1800)}`]
  if (feedback) {
    details.push(`本次作答：${submittedAnswer.value}`, `核对结果：${feedback.correct ? '正确' : '有误'}`)
    details.push(`参考答案：${feedback.expectedAnswer.slice(0, 180)}`)
    if (feedback.explanation) details.push(`解析：${feedback.explanation.slice(0, 250)}`)
  }
  const content = details.join('\n')
  const prompt = feedback
    ? '请结合我的作答复盘这道题，再问我一个小问题检查理解。'
    : '请只给我一个能继续思考的提示，先别给出参考答案或完整解法。'
  void coach.openWithContext({
    subject: 'math',
    title: `每日挑战${feedback ? '复盘' : '提示'} · ${date} · ${problem.title.slice(0, 200)} (#${problem.id})`,
    source: `/math/daily?date=${date}&problemId=${problem.id}`,
    content,
  }, `${prompt}\n\n${content}`)
}

async function submit() {
  checkDay()
  const challenge = daily.value
  const normalized = answer.value.trim()
  if (!challenge?.problem || !normalized || normalized.length > maxAnswerLength || submitting.value || refreshMessage.value) return
  submitting.value = true
  attemptError.value = ''
  result.value = null
  try {
    const feedback = await attemptDailyMath({ date: challenge.date, problemId: challenge.problem.id, answer: normalized })
    checkDay()
    if (!refreshMessage.value) {
      result.value = feedback
      submittedAnswer.value = normalized
    }
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      refreshMessage.value = '这道题已过期，加载今天的挑战继续练习。'
    } else if (error instanceof ApiError && error.code === 'math_daily_problem_not_found') {
      refreshMessage.value = '这道题已不在今日挑战中，请重新加载。'
    } else if (error instanceof ApiError && error.status === 422) {
      attemptError.value = '答案格式无法提交，请检查后再试。'
    } else {
      attemptError.value = '暂时无法判断答案，请稍后重试。'
    }
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void load()
  clock = window.setInterval(checkDay, 30_000)
  document.addEventListener('visibilitychange', checkDay)
})

onUnmounted(() => {
  window.clearInterval(clock)
  document.removeEventListener('visibilitychange', checkDay)
})
</script>

<template>
  <div class="mx-auto max-w-[78rem] space-y-4 sm:space-y-5">
    <MathWorkspaceHero
      kind="daily"
      eyebrow="数学 · 每日练习"
      title="每日挑战"
      description="每天一道题。先动笔推一遍，再来核对答案。"
    >
      <time v-if="daily" :datetime="daily.date" class="mt-3 inline-flex min-h-8 items-center gap-2 rounded-full border border-white/25 bg-[#101b36]/80 px-3 font-mono text-xs tracking-[0.12em] text-white sm:mt-4">
        <CalendarDays class="h-3.5 w-3.5" aria-hidden="true" />{{ displayDate }}
      </time>
    </MathWorkspaceHero>

    <Transition name="study-load" mode="out-in">
    <section v-if="loading" class="card grid min-h-52 place-items-center p-6 text-center" aria-label="今日题目">
      <p class="flex items-center gap-2 text-sm text-ink-soft" role="status">
        <LoaderCircle class="h-4 w-4 animate-spin text-math" aria-hidden="true" /> 正在加载今日题目…
      </p>
    </section>

    <section v-else-if="loadError || refreshMessage || !daily?.problem" class="card grid min-h-52 justify-items-center gap-3 px-5 py-8 text-center">
      <span class="grid h-11 w-11 place-items-center rounded-2xl bg-math/10 text-math" aria-hidden="true">
        <Clock3 v-if="refreshMessage" class="h-5 w-5" />
        <NotebookPen v-else class="h-5 w-5" />
      </span>
      <div :role="loadError ? 'alert' : 'status'">
        <h2 class="text-xl text-ink">{{ loadError ? '今日题目加载失败' : refreshMessage ? '题目需要更新' : '今天暂时没有挑战题' }}</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">{{ loadError ? '请检查网络后重试。' : refreshMessage || '题库暂无可用题目。' }}</p>
      </div>
      <button type="button" class="btn-ghost mt-1 h-11" :disabled="submitting" @click="load">
        <RefreshCw class="h-4 w-4" aria-hidden="true" />{{ loadError ? '重试' : '重新加载' }}
      </button>
      <button v-if="needLogin" type="button" class="btn-ghost h-11" @click="loginAgain">
        <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
      </button>
    </section>

    <div v-else class="grid items-start gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <p v-if="staleNotice" class="col-span-full rounded-xl border border-warn/30 bg-warn/[0.06] px-4 py-2 text-sm text-ink-soft" role="status">{{ staleNotice }}</p>
      <article class="card min-w-0 overflow-hidden" aria-labelledby="daily-question-title">
        <div class="border-b border-line bg-math/[0.045] px-4 py-3 sm:px-7 sm:py-3.5">
          <p class="flex items-center gap-2 text-sm font-medium text-math"><NotebookPen class="h-4 w-4" aria-hidden="true" /> 今日题目</p>
        </div>
        <div class="p-4 sm:px-7 sm:py-8">
          <h2 id="daily-question-title" class="break-words text-2xl leading-snug text-ink">{{ daily.problem.title }}</h2>
          <p class="mt-2.5 whitespace-pre-wrap break-words text-[17px] leading-8 text-ink sm:mt-3">{{ daily.problem.stem }}</p>
        </div>
      </article>

      <section class="card min-w-0 p-4 sm:p-6" aria-labelledby="daily-answer-title">
        <h2 id="daily-answer-title" class="text-xl text-ink">核对答案</h2>
        <form class="mt-4" @submit.prevent="submit">
          <label for="daily-math-answer" class="label">你的答案</label>
          <textarea
            id="daily-math-answer"
            ref="answerInput"
            v-model="answer"
            rows="2"
            class="input block min-h-20 resize-y text-base"
            placeholder="输入最终答案"
            autocomplete="off"
            autocapitalize="none"
            spellcheck="false"
            :maxlength="maxAnswerLength"
            :disabled="submitting"
            @input="attemptError = ''"
          />
          <button
            type="button"
            class="btn-ghost mt-2 h-11 px-3"
            :disabled="submitting"
            :aria-expanded="ocrOpen"
            :aria-controls="ocrOpen ? 'daily-answer-ocr' : undefined"
            @click="ocrOpen = !ocrOpen"
          >
            <Camera class="h-4 w-4" aria-hidden="true" />{{ ocrOpen ? '收起拍照识别' : ocrDraft === null ? '拍照录入答案' : '继续校对答案' }}
          </button>
          <div v-if="ocrOpen" id="daily-answer-ocr" class="mt-2 space-y-2">
            <p class="text-xs leading-5 text-ink-soft">拍最终答案，校对后填入。</p>
            <OcrInput :key="`${daily.date}:${daily.problem.id}`" :disabled="submitting" @recognized="addRecognized" />
            <div v-if="ocrDraft !== null" class="space-y-2 rounded-xl border border-line p-3">
              <label for="daily-ocr-review" class="label mb-0">识别文字（可校对）</label>
              <textarea
                id="daily-ocr-review"
                v-model="ocrDraft"
                rows="2"
                class="input block resize-y text-base"
                :disabled="submitting"
                :aria-describedby="ocrReviewLength > maxAnswerLength ? 'daily-ocr-length' : undefined"
              />
              <p v-if="ocrReviewLength > maxAnswerLength" id="daily-ocr-length" class="text-xs leading-5 text-warn" role="status">请只保留最终答案，最多 {{ maxAnswerLength }} 个字符。</p>
              <button type="button" class="btn-ghost h-11 px-3" :disabled="submitting || !ocrReviewLength || ocrReviewLength > maxAnswerLength" @click="applyRecognized">
                {{ answer.trim() ? '替换答案' : '填入答案' }}
              </button>
            </div>
          </div>
          <button type="submit" class="btn-ink mt-3 h-11 w-full" :disabled="submitting || !answer.trim()">
            {{ submitting ? '正在判断…' : '提交答案' }}
            <LoaderCircle v-if="submitting" class="h-4 w-4 animate-spin" aria-hidden="true" />
            <ArrowRight v-else class="h-4 w-4" aria-hidden="true" />
          </button>
          <p v-if="attemptError" class="mt-3 text-sm text-danger" role="alert">{{ attemptError }}</p>
        </form>

        <div v-if="result" class="mt-5 rounded-xl border p-4" :class="result.correct ? 'border-success/30 bg-success/[0.06]' : 'border-warn/30 bg-warn/[0.06]'" role="status">
          <p class="flex items-center gap-2 text-sm font-semibold" :class="result.correct ? 'text-success' : 'text-warn'">
            <CheckCircle2 v-if="result.correct" class="h-4 w-4" aria-hidden="true" />
            <CircleX v-else class="h-4 w-4" aria-hidden="true" />
            {{ result.correct ? '回答正确' : '回答有误' }}
          </p>
          <dl class="mt-3 space-y-2 text-sm leading-6">
            <div class="flex items-baseline gap-3">
              <dt class="shrink-0 text-ink-soft">本次作答</dt><dd class="min-w-0 whitespace-pre-wrap break-words text-ink">{{ submittedAnswer }}</dd>
            </div>
            <div class="flex items-baseline gap-3">
              <dt class="shrink-0 text-ink-soft">参考答案</dt><dd class="min-w-0 whitespace-pre-wrap break-words font-medium text-ink">{{ result.expectedAnswer }}</dd>
            </div>
          </dl>
          <div v-if="result.explanation" class="mt-3 border-t border-line pt-3">
            <h3 class="text-base font-medium text-ink">解题解析</h3>
            <p class="mt-1 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ result.explanation }}</p>
          </div>
        </div>
        <button type="button" class="btn-ghost mt-4 h-11 w-full sm:w-auto" :disabled="submitting" @click="askCoach">
          <MessageCircle class="h-4 w-4" aria-hidden="true" />问本题教练
        </button>
      </section>
    </div>
    </Transition>
  </div>
</template>
