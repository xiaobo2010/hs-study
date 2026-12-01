<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowRight, CheckCircle2, CircleX, ClipboardCheck, ImageOff, LoaderCircle, LogIn, RefreshCw, Scale } from '@lucide/vue'
import { ApiError, isSessionExpired, loginAgain } from '@/api/client'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import MathContent from '@/components/math/MathContent.vue'
import { displayAlt } from '@/components/math/MathContent'
import MathQuestion from '@/components/math/MathQuestion.vue'
import {
  buildFillAnswer,
  buildMultipleAnswer,
  buildSingleAnswer,
  buildSolutionAnswer,
  checkSelfGrade,
  difficultyLabel,
  fillSummaryLine,
  objectiveGradeDisabled,
  optionReveal,
  parseSelfScoreInput,
  scoreLine,
  selfAssessedLine,
  type BankFigure,
  type SelfSubcheck,
} from '@/components/math/MathGrading'
import {
  fetchBankQuestion,
  submitBankAttempt,
  type BankAttemptResult,
  type BankQuestionDetail,
  type ExpectedAnswer,
} from '@/api/mathBank'

const route = useRoute()
const sourceKey = String(route.params.sourceKey ?? '')

const detail = ref<BankQuestionDetail | null>(null)
const loading = ref(true)
const loadError = ref(false)
const needLogin = ref(false)
const staleNotice = ref('')
const selectedKeys = ref<string[]>([])
const fillInputs = ref<string[]>([])
const solutionText = ref('')
const submitting = ref(false)
const attemptError = ref('')
const result = ref<BankAttemptResult | null>(null)
const startedAt = ref(Date.now())

const selfChecks = ref<Record<string, boolean>>({})
const selfScoreInput = ref<string | number | null>('')
const selfError = ref('')
const selfSubmitting = ref(false)
const selfResult = ref<BankAttemptResult | null>(null)

const formatLabel = computed(() => {
  if (!detail.value) return ''
  return { single_choice: '单选题', multiple_choice: '多选题', fill_blank: '填空题', solution: '解答题' }[detail.value.questionFormat]
})

const canSubmit = computed(() => {
  const item = detail.value
  if (!item || submitting.value || result.value || gradeBlocked.value) return false
  if (item.questionFormat === 'single_choice') return selectedKeys.value.length === 1
  if (item.questionFormat === 'multiple_choice') return selectedKeys.value.length >= 1
  if (item.questionFormat === 'fill_blank') return fillInputs.value.length === item.stem.blankCount && fillInputs.value.every((value) => value.trim())
  return solutionText.value.trim().length > 0
})

const selfScoreKnown = computed(() => Boolean(detail.value?.scoring.ruleKnown && detail.value.scoring.maxScore !== null))

const gradeBlocked = computed(() => {
  const item = detail.value
  if (!item) return false
  return objectiveGradeDisabled(item.answerable)
})

const canSubmitSelf = computed(() => {
  if (!detail.value || selfSubmitting.value || selfResult.value || gradeBlocked.value) return false
  if (!selfScoreKnown.value) return true
  return parseSelfScoreInput(selfScoreInput.value).status === 'value'
})

const expectedText = computed(() => {
  const expected = result.value?.expected
  if (!expected) return null
  return describeExpected(expected)
})

function describeExpected(expected: ExpectedAnswer): string {
  if (expected.kind === 'single') return expected.value ?? ''
  if (expected.kind === 'multiple') return (expected.values ?? []).join('、')
  if (expected.kind === 'fill') return (expected.blanks ?? []).map((group) => group.join(' 或 ')).join('；')
  return ''
}

function toggleKey(key: string) {
  if (result.value || !detail.value) return
  if (detail.value.questionFormat === 'single_choice') {
    selectedKeys.value = [key]
    return
  }
  const index = selectedKeys.value.indexOf(key)
  if (index >= 0) selectedKeys.value.splice(index, 1)
  else selectedKeys.value.push(key)
}

function figureList(figures: BankFigure[] | null | undefined): BankFigure[] {
  return figures ?? []
}

async function load() {
  loading.value = true
  loadError.value = false
  needLogin.value = false
  staleNotice.value = ''
  try {
    const item = await fetchBankQuestion(sourceKey, {
      onCacheFallback: ({ storedAt }) => {
        staleNotice.value = `当前为离线缓存（${new Date(storedAt).toLocaleString()}），联网后请重新加载。`
      },
    })
    detail.value = item
    fillInputs.value = Array.from({ length: item.stem.blankCount }, () => '')
    selfChecks.value = Object.fromEntries(item.subquestionLabels.map((label) => [label, false]))
    startedAt.value = Date.now()
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function submit() {
  const item = detail.value
  if (!item || !canSubmit.value) return
  submitting.value = true
  attemptError.value = ''
  try {
    const answer =
      item.questionFormat === 'single_choice'
        ? buildSingleAnswer(selectedKeys.value[0])
        : item.questionFormat === 'multiple_choice'
          ? buildMultipleAnswer(selectedKeys.value)
          : item.questionFormat === 'fill_blank'
            ? buildFillAnswer(fillInputs.value.map((value) => value.trim()))
            : buildSolutionAnswer(solutionText.value)
    result.value = await submitBankAttempt({
      sourceKey,
      durationS: Math.max(1, Math.round((Date.now() - startedAt.value) / 1000)),
      answer,
    })
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) attemptError.value = '这道题已不存在，请返回题库重新选择。'
    else if (error instanceof ApiError && error.code === 'bank_question_not_answerable') attemptError.value = '本题结构待补（如缺答案、选项重复），暂不可作答。'
    else if (error instanceof ApiError && error.status === 409) attemptError.value = '提交的答案类型与题目不符，请刷新后重试。'
    else if (error instanceof ApiError && error.status === 422) attemptError.value = '答案格式无法提交，请检查后再试。'
    else attemptError.value = '暂时无法判断答案，请稍后重试。'
  } finally {
    submitting.value = false
  }
}

async function submitSelfGrade() {
  const item = detail.value
  if (!item || !canSubmitSelf.value) return
  selfError.value = ''
  const labels = item.subquestionLabels
  const subchecks: SelfSubcheck[] = labels.map((label) => ({ label, correct: selfChecks.value[label] ?? false }))
  let selfScore: number | null = null
  if (selfScoreKnown.value) {
    const parsed = parseSelfScoreInput(selfScoreInput.value)
    if (parsed.status !== 'value') {
      selfError.value = `请输入 0–${item.scoring.maxScore} 之间的数字。`
      return
    }
    selfScore = parsed.value
  }
  const check = checkSelfGrade(selfScore, subchecks, item.scoring)
  if ('error' in check) {
    selfError.value =
      check.error === 'self_score_out_of_range'
        ? `自评分需在 0–${item.scoring.maxScore} 之间，请修改后再提交。`
        : check.error === 'self_score_without_max'
          ? '本卷评分规则未提供，只记录小问勾选，不打自评分。'
          : '自评分格式无法提交，请检查后再试。'
    return
  }
  selfSubmitting.value = true
  try {
    selfResult.value = await submitBankAttempt({
      sourceKey,
      answer: buildSolutionAnswer(solutionText.value, check.grade),
    })
  } catch (error) {
    if (error instanceof ApiError && error.code === 'bank_self_score_out_of_range') {
      selfError.value = `自评分需在 0–${item.scoring.maxScore} 之间，请修改后再提交。`
    } else if (error instanceof ApiError && error.code === 'bank_self_score_without_max') {
      selfError.value = '本卷评分规则未提供，只记录小问勾选，不打自评分。'
    } else {
      selfError.value = '自评提交失败，请稍后重试。'
    }
  } finally {
    selfSubmitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-[78rem] space-y-4 sm:space-y-5">
    <StudyWorkspaceHeader
      subject="math"
      eyebrow="数学 · 高考真题"
      :title="detail ? `${detail.paperName} · 第 ${detail.number} 题` : '真题作答'"
      :description="detail ? `${formatLabel} · 提交后显示参考答案与解析` : ''"
      artwork="/workspace-art/daily.webp"
      :back-to="{ name: 'math-bank' }"
      back-label="返回题库"
    />

    <Transition name="study-load" mode="out-in">
    <section v-if="loading" class="card grid min-h-52 place-items-center p-6 text-center" aria-label="题目">
      <p class="flex items-center gap-2 text-sm text-ink-soft" role="status">
        <LoaderCircle class="h-4 w-4 animate-spin text-math" aria-hidden="true" /> 正在加载题目…
      </p>
    </section>

    <section v-else-if="loadError || !detail" class="card grid min-h-52 justify-items-center gap-3 px-5 py-8 text-center">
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

    <div v-else class="grid items-start gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <p v-if="staleNotice" class="col-span-full rounded-xl border border-warn/30 bg-warn/[0.06] px-4 py-2 text-sm text-ink-soft" role="status">{{ staleNotice }}</p>
      <article class="card min-w-0 p-4 sm:px-7 sm:py-8" aria-labelledby="bank-question-title">
        <div v-if="detail.practiceReady === false" class="mb-4 rounded-xl border border-dashed border-warn/50 bg-warn/[0.05] px-4 py-3" role="note">
          <p class="text-sm font-medium text-warn">本题尚未达到完整可用状态</p>
          <p class="mt-1 text-xs leading-5 text-ink-soft">图形或复核信息待补，作答时请以原卷为准。</p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <h2 id="bank-question-title" class="text-sm font-medium text-math">{{ formatLabel }}</h2>
          <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">
            {{ detail.scoring.maxScore === null ? '分值待定' : `${detail.scoring.maxScore} 分` }}
          </span>
          <span v-if="!detail.scoring.ruleKnown" class="rounded-full border border-warn/40 bg-warn/[0.06] px-2 py-0.5 text-2xs text-warn">评分规则未提供</span>
          <span v-if="detail.needsReview" class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">待复核</span>
          <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">
            {{ difficultyLabel(detail.difficulty, detail.stem.difficultyStatus) ?? '难度未标注' }}
          </span>
        </div>
        <p
          v-if="detail.stem.difficultyStatus === 'estimated' && difficultyLabel(detail.difficulty, detail.stem.difficultyStatus)"
          class="mt-2 text-2xs leading-5 break-words text-ink-faint"
        >
          {{ (detail.stem.difficultySource?.trim() || detail.difficultySource?.trim()) ? `估算依据：${detail.stem.difficultySource?.trim() || detail.difficultySource?.trim()}` : '非官方估算' }}
        </p>
        <div class="mt-4">
          <MathQuestion
            :format="detail.questionFormat"
            :text="detail.stem.text"
            :options="detail.stem.options"
            :figures="detail.stem.figures"
            :selected-keys="selectedKeys"
            :reveal="optionReveal(result)"
            :disabled="Boolean(result)"
            @toggle="toggleKey"
          />
        </div>
      </article>

      <section class="card min-w-0 p-4 sm:p-6" aria-labelledby="bank-answer-title">
        <h2 id="bank-answer-title" class="text-xl text-ink">{{ result ? '作答结果' : '作答' }}</h2>

        <form v-if="!result" class="mt-4 space-y-4" @submit.prevent="submit">
          <div v-if="detail.questionFormat === 'fill_blank'" class="space-y-3">
            <div v-for="(_, index) in fillInputs" :key="index" class="space-y-1.5">
              <label :for="`bank-blank-${index}`" class="label mb-0">第 {{ index + 1 }} 空</label>
              <input
                :id="`bank-blank-${index}`"
                v-model="fillInputs[index]"
                class="input block"
                autocomplete="off"
                spellcheck="false"
                maxlength="500"
                :disabled="submitting"
                @input="attemptError = ''"
              />
            </div>
            <p class="text-xs leading-5 text-ink-soft">答案写最终结果即可，等价写法按对处理。</p>
          </div>

          <div v-else-if="detail.questionFormat === 'solution'" class="space-y-2">
            <label for="bank-solution" class="label mb-0">你的解答</label>
            <textarea
              id="bank-solution"
              v-model="solutionText"
              rows="10"
              class="input block resize-y text-base"
              placeholder="写出推导过程与最终结果"
              spellcheck="false"
              maxlength="4000"
              :disabled="submitting"
              @input="attemptError = ''"
            />
            <p class="text-xs leading-5 text-ink-soft">本题不自动评分：提交后对照参考解析自评。</p>
          </div>

          <p v-else class="text-sm leading-6 text-ink-soft">
            {{ detail.questionFormat === 'multiple_choice' ? '点选 1 项或多项后提交，错选不得分。' : '点选 1 个选项后提交。' }}
          </p>

          <p v-if="gradeBlocked" class="rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="alert">
            本题暂不可作答：题目结构待补（如缺答案、选项重复），已禁提交。
          </p>

          <button type="submit" class="btn-ink h-11 w-full" :disabled="!canSubmit">
            {{ submitting ? '正在判分…' : '提交答案' }}
            <LoaderCircle v-if="submitting" class="h-4 w-4 animate-spin" aria-hidden="true" />
            <ArrowRight v-else class="h-4 w-4" aria-hidden="true" />
          </button>
          <p v-if="attemptError" class="text-sm text-danger" role="alert">{{ attemptError }}</p>
        </form>

        <div
          v-if="result"
          class="mt-5 rounded-xl border p-4"
          :class="result.correct === false ? 'border-warn/30 bg-warn/[0.06]' : 'border-success/30 bg-success/[0.06]'"
          role="status"
        >
          <p class="flex items-center gap-2 text-sm font-semibold" :class="result.correct === false ? 'text-warn' : 'text-success'">
            <CheckCircle2 v-if="result.correct === true" class="h-4 w-4" aria-hidden="true" />
            <CircleX v-else-if="result.correct === false" class="h-4 w-4" aria-hidden="true" />
            <Scale v-else class="h-4 w-4" aria-hidden="true" />
            {{ result.correct === true ? '回答正确' : result.correct === false ? '回答有误' : detail.questionFormat === 'solution' ? '已提交，本题不自动判分' : '已提交，本题暂无可用答案，不做客观判分' }}
          </p>
          <p class="mt-2 text-sm font-medium text-ink">{{ scoreLine(result) }}</p>
          <p v-if="fillSummaryLine(result)" class="mt-1 text-sm text-ink-soft">{{ fillSummaryLine(result) }}</p>

          <dl v-if="expectedText !== null && detail.questionFormat !== 'solution'" class="mt-3 space-y-2 text-sm leading-6">
            <div class="flex items-baseline gap-3">
              <dt class="shrink-0 text-ink-soft">参考答案</dt>
              <dd class="min-w-0 break-words font-medium text-ink">{{ expectedText }}</dd>
            </div>
          </dl>

          <div
            v-if="result.expected && result.expected.kind === 'solution' && ((result.expected.subanswers ?? []).length > 0 || result.expected.final)"
            class="mt-3 space-y-2 border-t border-line pt-3 text-sm leading-6"
          >
            <p class="text-ink-soft">参考小问答案</p>
            <div v-for="(sub, subIndex) in result.expected.subanswers ?? []" :key="subIndex" class="flex items-baseline gap-3">
              <span class="shrink-0 text-ink-soft">（{{ sub.label }}）</span>
              <MathContent class="min-w-0 flex-1 text-sm" :source="sub.text" />
            </div>
            <p v-if="result.expected.final" class="break-words text-ink">最终结果：{{ result.expected.final }}</p>
          </div>

          <div v-if="result.detail?.perBlank?.length" class="mt-3 space-y-1 text-sm leading-6">
            <p v-for="blank in result.detail?.perBlank ?? []" :key="blank.index" class="flex items-baseline gap-2">
              <span class="shrink-0" :class="blank.matched ? 'text-success' : 'text-warn'">{{ blank.matched ? '✓' : '✗' }}</span>
              <span class="text-ink-soft">第 {{ blank.label || blank.index + 1 }} 空</span>
              <span class="min-w-0 break-words text-ink">{{ blank.accepted.join(' 或 ') }}</span>
            </p>
          </div>

          <div v-if="result.explanation && (result.explanation.solutionLatex || result.explanation.text)" class="mt-3 border-t border-line pt-3">
            <h3 class="text-base font-medium text-ink">解题解析</h3>
            <MathContent v-if="result.explanation.solutionLatex" class="mt-1 text-sm leading-7" :source="result.explanation.solutionLatex" />
            <MathContent v-if="result.explanation.text" class="mt-1 text-sm leading-7 text-ink-soft" :source="result.explanation.text" />
            <figure v-for="figure in figureList(result.explanation.figures)" :key="figure.path" class="mt-2">
              <img v-if="figure.status === 'ready'" :src="figure.path" :alt="displayAlt(figure.alt, '解析图')" class="mx-auto max-w-md rounded-xl border border-line" loading="eager" decoding="sync" />
              <p v-else class="flex items-center justify-center gap-2 rounded-xl border border-dashed border-warn/50 bg-warn/[0.05] px-4 py-4 text-xs text-warn">
                <ImageOff class="h-3.5 w-3.5" aria-hidden="true" /> 解析图待补
              </p>
            </figure>
          </div>
        </div>

        <div v-if="detail.questionFormat === 'solution' && result && !selfResult" class="mt-5 rounded-xl border border-line p-4">
          <h3 class="flex items-center gap-2 text-base font-medium text-ink">
            <ClipboardCheck class="h-4 w-4 text-math" aria-hidden="true" /> 对照解析自评
          </h3>
          <p class="mt-1 text-xs leading-5 text-ink-soft">自评得分由你自己填写，用于错题统计，不是官方评分。</p>
          <div class="mt-3 space-y-2">
            <label v-for="label in detail.subquestionLabels" :key="label" class="flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border border-line px-4 py-3">
              <input v-model="selfChecks[label]" type="checkbox" class="h-4 w-4 accent-[rgb(var(--c-math))]" :disabled="selfSubmitting" />
              <span class="text-sm text-ink">第 {{ label }} 问做对了</span>
            </label>
          </div>
          <div v-if="selfScoreKnown" class="mt-3 space-y-1.5">
            <label for="bank-self-score" class="label mb-0">自评分（0–{{ detail.scoring.maxScore }}）</label>
            <input
              id="bank-self-score"
              v-model="selfScoreInput"
              type="number"
              inputmode="decimal"
              min="0"
              :max="detail.scoring.maxScore ?? undefined"
              step="0.5"
              class="input block"
              :disabled="selfSubmitting"
              @input="selfError = ''"
            />
          </div>
          <p v-else class="mt-3 rounded-lg bg-sand/50 px-3 py-2 text-sm text-ink-soft">本卷评分规则未提供，只记录小问勾选，不打分。</p>
          <button type="button" class="btn-ink mt-3 h-11 w-full" :disabled="!canSubmitSelf" @click="submitSelfGrade">
            {{ selfSubmitting ? '正在提交…' : '提交自评' }}
            <LoaderCircle v-if="selfSubmitting" class="h-4 w-4 animate-spin" aria-hidden="true" />
          </button>
          <p v-if="selfError" class="mt-2 text-sm text-danger" role="alert">{{ selfError }}</p>
        </div>

        <div v-if="selfResult" class="mt-5 rounded-xl border border-math/30 bg-math/[0.05] p-4" role="status">
          <p class="text-sm font-semibold text-math">自评结果</p>
          <p class="mt-2 text-sm text-ink">{{ scoreLine(selfResult) }}</p>
          <p v-if="selfAssessedLine(selfResult.selfAssessedCorrect)" class="mt-1 text-sm text-ink">{{ selfAssessedLine(selfResult.selfAssessedCorrect) }}</p>
          <div v-if="selfResult.detail?.perSub?.length" class="mt-2 space-y-1 text-sm">
            <p v-for="sub in selfResult.detail?.perSub ?? []" :key="sub.label" class="flex items-baseline gap-2">
              <span class="shrink-0" :class="sub.correct ? 'text-success' : 'text-warn'">{{ sub.correct ? '✓' : '✗' }}</span>
              <span class="text-ink">第 {{ sub.label }} 问</span>
            </p>
          </div>
          <p class="mt-2 text-xs leading-5 text-ink-soft">自评得分由你自己填写，用于错题统计；本题不做客观判分。</p>
        </div>

        <p v-if="detail.attribution" class="mt-5 border-t border-line pt-3 text-2xs leading-5 text-ink-faint">来源：{{ detail.attribution }}</p>
      </section>
    </div>
    </Transition>
  </div>
</template>
