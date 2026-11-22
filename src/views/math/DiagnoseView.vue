<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { AlertTriangle, ArrowLeft, ArrowRight, Camera, Check, FileText, Lightbulb, LoaderCircle, MessageCircle, PenLine, Sparkles } from 'lucide-vue-next'
import type { MathProblem } from '@/mock/types'
import { ApiError } from '@/api/client'
import { diagnoseProblem, recognizeProblem, uploadMathImage, type DiagnoseOutcome } from '@/api/math'
import { useMock } from '@/lib/mode'
import { useCoachStore } from '@/stores/coach'
import MathWorkspaceHero from './MathWorkspaceHero.vue'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'

type Stage = 'capture' | 'confirm' | 'teach'

const router = useRouter()
const coach = useCoachStore()
const stage = ref<Stage>('capture')
const busy = ref<'image' | 'text' | 'confirm' | null>(null)
const error = ref<ApiError | null>(null)
const problem = ref<MathProblem | null>(null)
const contentItemId = ref<number | null>(null)
const originalImageId = ref<number | null>(null)
const draft = ref('')
const editText = ref('')
const stageHeading = ref<HTMLElement | null>(null)
const openedCount = ref(0)
let requestVersion = 0
let controller: AbortController | null = null
let disposed = false

function beginRequest() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  const version = ++requestVersion
  return { signal: request.signal, current: () => !disposed && !request.signal.aborted && version === requestVersion }
}

function cancelRequest() {
  requestVersion++
  controller?.abort()
  controller = null
  busy.value = null
}

onBeforeRouteLeave(cancelRequest)
onBeforeUnmount(() => { disposed = true; cancelRequest() })

const steps = [
  { key: 'capture', label: '录入题目' },
  { key: 'confirm', label: '确认题面' },
  { key: 'teach', label: '分层讲解' },
] as const
const levelIcons = [Lightbulb, Sparkles, FileText]
const levelActions = ['看解题思路', '看解题提示', '看完整解法']

function recordError(cause: unknown, fallback: string) {
  error.value = cause instanceof ApiError ? cause : new ApiError('diagnose_failed', fallback, 0)
}

async function showStage(next: Stage) {
  stage.value = next
  await nextTick()
  stageHeading.value?.focus()
}

function saveOutcome(outcome: DiagnoseOutcome) {
  problem.value = outcome.problem
  contentItemId.value = outcome.contentItemId
  editText.value = outcome.problem.stem
  openedCount.value = 0
}

async function runCapture() {
  if (busy.value || !useMock) return
  busy.value = 'image'
  error.value = null
  const run = beginRequest()
  try {
    if (useMock) {
      const example = await recognizeProblem()
      if (!run.current()) return
      originalImageId.value = null
      saveOutcome({ problem: { ...example }, contentItemId: null })
    }
    await showStage('confirm')
  } catch (cause) {
    recordError(cause, '图片识别或诊断失败，请重试。')
  } finally {
    if (run.current()) busy.value = null
  }
}

async function diagnoseOriginal(file: File) {
  if (busy.value || useMock) return
  if (draft.value.trim() && !window.confirm('将题面文字与原图一起诊断，结果在下一步校对。继续吗？')) return
  busy.value = 'image'
  error.value = null
  const run = beginRequest()
  try {
    const imageAssetId = await uploadMathImage(file, { signal: run.signal })
    if (!run.current()) return
    const outcome = await diagnoseProblem({ imageAssetId, ...(draft.value.trim() ? { text: draft.value.trim() } : {}) }, { signal: run.signal })
    if (!run.current()) return
    originalImageId.value = imageAssetId
    saveOutcome(outcome)
    await showStage('confirm')
  } catch (cause) {
    if (run.current()) recordError(cause, '原图诊断失败，请重试。')
  } finally {
    if (run.current()) busy.value = null
  }
}

async function submitText() {
  const text = draft.value.trim()
  if (!text || busy.value || useMock) return
  busy.value = 'text'
  error.value = null
  const run = beginRequest()
  try {
    const outcome = await diagnoseProblem({ text }, { signal: run.signal })
    if (!run.current()) return
    originalImageId.value = null
    saveOutcome(outcome)
    await showStage('teach')
  } catch (cause) {
    if (run.current()) recordError(cause, '题目诊断失败，请重试。')
  } finally {
    if (run.current()) busy.value = null
  }
}

async function confirm() {
  const corrected = editText.value.trim()
  if (!problem.value || !corrected || busy.value) return
  error.value = null
  if (useMock || corrected === problem.value.stem.trim()) {
    problem.value.stem = corrected
    await showStage('teach')
    return
  }
  busy.value = 'confirm'
  const run = beginRequest()
  try {
    const outcome = await diagnoseProblem({ text: corrected, ...(originalImageId.value === null ? {} : { imageAssetId: originalImageId.value }) }, { signal: run.signal })
    if (!run.current()) return
    saveOutcome(outcome)
    await showStage('teach')
  } catch (cause) {
    if (run.current()) recordError(cause, '按修正后的题面重新诊断失败，请重试。')
  } finally {
    if (run.current()) busy.value = null
  }
}

function reset() {
  if (busy.value) return
  if (stage.value === 'teach') draft.value = ''
  error.value = null
  problem.value = null
  editText.value = ''
  openedCount.value = 0
  contentItemId.value = null
  originalImageId.value = null
  void showStage('capture')
}

function goVariant() {
  const query = useMock || contentItemId.value === null ? {} : { source: String(contentItemId.value) }
  void router.push({ path: '/math/variant', query })
}

function askCoach() {
  const current = problem.value
  const shown = current?.levels[openedCount.value - 1]
  if (!current || !shown) return
  const title = current.stem.trim().replace(/\s+/g, ' ')
  const content = `题目：${current.stem.slice(0, 1100)}\n已展开的讲解（${shown.title}）：${shown.content.slice(0, 760)}`
  const prompt = openedCount.value < current.levels.length
    ? '请换一种方式讲清刚展开的这一步，再给我一个思考方向，先别给完整解法。'
    : '请帮我复盘这道题，讲清最容易卡住的一步，再问我一个小问题检查理解。'
  const id = contentItemId.value
  void coach.openWithContext({
    subject: 'math',
    title: `解题 · ${title.length > 34 ? `${title.slice(0, 34)}…` : title}${id === null ? '' : ` (#${id})`}`,
    source: '/math/diagnose',
    content,
    ref: id === null ? undefined : { kind: 'problem', id },
  }, `${prompt}\n\n${content}`)
}

async function openLevel(index: number) {
  if (index !== openedCount.value) return
  openedCount.value = index + 1
  await nextTick()
  document.getElementById(`diagnose-level-${index}`)?.focus()
}
</script>

<template>
  <div class="mx-auto max-w-[78rem] space-y-4 sm:space-y-5">
    <MathWorkspaceHero
      kind="diagnose"
      eyebrow="数学 · 解题工作区"
      title="解题"
      description="输入或拍下卡住的题。先看思路和提示，需要时再展开完整解法。"
    />

    <ol class="grid grid-cols-3 gap-1 rounded-xl border border-line bg-surface p-1.5 sm:gap-2" aria-label="解题步骤">
      <li
        v-for="step in steps"
        :key="step.key"
        class="flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-1 text-center text-xs font-medium sm:min-h-10 sm:gap-2 sm:text-sm"
        :class="stage === step.key ? 'bg-math/10 text-math' : 'text-ink-faint'"
        :aria-current="stage === step.key ? 'step' : undefined"
      >
        {{ step.label }}
      </li>
    </ol>

    <template v-if="stage === 'capture'">
      <div class="min-w-0">
        <section class="card min-w-0 p-4 sm:p-6" aria-labelledby="diagnose-entry-title">
          <div class="flex items-center gap-3">
            <span class="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-math/10 text-math" aria-hidden="true"><PenLine class="h-5 w-5" /></span>
            <h2 id="diagnose-entry-title" ref="stageHeading" tabindex="-1" class="scroll-mt-16 text-xl text-ink">输入题目</h2>
          </div>
          <form class="mt-3 sm:mt-4" @submit.prevent="submitText">
            <label for="diagnose-draft" class="sr-only">完整题面</label>
            <textarea
              id="diagnose-draft"
              v-model="draft"
              rows="3"
              maxlength="6000"
              class="input block resize-y text-base sm:min-h-36"
              placeholder="输入或粘贴题目，尽量写全已知条件和问题。"
              :disabled="busy !== null"
              @input="error = null"
            />
            <OcrInput :target-key="stage" :disabled="busy !== null" :current-text="draft" :max-length="6000" :preserve-image="!useMock" @recognized="draft = appendOcrText(draft, $event); error = null" @image-selected="diagnoseOriginal" />
            <p v-if="!useMock" class="mt-2 text-xs leading-6 text-ink-soft">几何图、函数图等含图题，可选一张图片后使用「按原图解题」，保留图形信息。</p>
            <p v-if="useMock" class="mt-3 text-xs leading-6 text-ink-soft">演示模式可体验图片转文字；点击下方按钮查看固定示例讲解。</p>
            <button v-if="useMock" type="button" class="btn-ink mt-3 min-h-11" :disabled="busy !== null" @click="runCapture">
              <Camera class="h-4 w-4" aria-hidden="true" />{{ busy === 'image' ? '正在识别…' : '查看拍题讲解演示' }}
            </button>
            <button v-else type="submit" class="btn-ink mt-3 h-11 w-full sm:mt-4 sm:w-auto" :disabled="busy !== null || !draft.trim()">
              {{ busy === 'text' ? '正在生成讲解…' : '开始解题' }}
              <ArrowRight v-if="busy !== 'text'" class="h-4 w-4" aria-hidden="true" />
            </button>
          </form>
        </section>

      </div>
    </template>

    <section v-else-if="stage === 'confirm'" class="card p-5 sm:p-6" aria-labelledby="diagnose-confirm-title">
      <h2 id="diagnose-confirm-title" ref="stageHeading" tabindex="-1" class="scroll-mt-16 text-2xl text-ink">确认识别结果</h2>
      <p class="mt-2 text-sm leading-6 text-ink-soft">请检查公式与条件。{{ useMock ? '演示题的讲解内容固定。' : '修改题面后，会根据修正内容重新生成讲解与变式来源。' }}</p>
      <form class="mt-4" @submit.prevent="confirm">
        <label for="diagnose-corrected-stem" class="label">题面（可编辑）</label>
        <textarea id="diagnose-corrected-stem" v-model="editText" rows="4" maxlength="6000" class="input block resize-y text-base" :disabled="busy !== null" @input="error = null" />
        <OcrInput :target-key="stage" :disabled="busy !== null" :current-text="editText" :max-length="6000" @recognized="editText = appendOcrText(editText, $event); error = null" />
        <div class="mt-4 flex flex-col gap-2.5 sm:flex-row">
          <button type="submit" class="btn-ink h-11" :disabled="busy !== null || !editText.trim()">
            {{ busy === 'confirm' ? '正在按修正题面诊断…' : '确认题目，开始讲解' }}
            <ArrowRight v-if="!busy" class="h-4 w-4" aria-hidden="true" />
          </button>
          <button type="button" class="btn-ghost h-11" :disabled="busy !== null" @click="reset">
            <ArrowLeft class="h-4 w-4" aria-hidden="true" />重新录入
          </button>
        </div>
      </form>
    </section>

    <div v-else-if="problem" class="grid items-start gap-4 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
      <article class="card min-w-0 overflow-hidden" aria-labelledby="diagnose-problem-title">
        <div class="border-b border-line bg-math/[0.045] px-5 py-3.5 sm:px-6">
          <h2 id="diagnose-problem-title" ref="stageHeading" tabindex="-1" class="flex scroll-mt-16 items-center gap-2 text-sm font-medium text-math">
            <FileText class="h-4 w-4" aria-hidden="true" /> 题面
          </h2>
        </div>
        <div class="p-5 sm:p-6">
          <p class="whitespace-pre-wrap break-words text-[17px] leading-8 text-ink">{{ problem.stem }}</p>
          <div v-if="problem.knowledge || problem.source" class="mt-4 flex flex-wrap items-center gap-2 text-xs text-ink-soft">
            <span v-if="problem.knowledge" class="chip h-auto min-h-8 whitespace-normal bg-math/[0.075] py-1 text-math">{{ problem.knowledge }}</span>
            <span v-if="problem.source" class="break-words">{{ problem.source }}</span>
          </div>
          <button type="button" class="btn-ghost mt-5 h-11 w-full sm:w-auto" @click="reset">
            <PenLine class="h-4 w-4" aria-hidden="true" />解下一题
          </button>
        </div>
      </article>

      <section class="card min-w-0 p-5 sm:p-6" aria-labelledby="diagnose-guide-title">
        <h2 id="diagnose-guide-title" class="mb-4 text-2xl text-ink">分层讲解</h2>
        <ol class="space-y-3">
          <li v-for="(level, index) in problem.levels" :key="level.title" class="rounded-xl border border-line p-3.5 sm:p-4" :class="index === openedCount ? 'border-math/40 bg-math/[0.045]' : ''">
            <div class="flex flex-wrap items-center justify-between gap-2.5">
              <div class="flex items-center gap-2.5">
                <span class="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-math/10 text-math" aria-hidden="true">
                  <component :is="levelIcons[index] ?? FileText" class="h-4 w-4" />
                </span>
                <h3 class="text-[16px] font-medium text-ink">{{ level.title }}</h3>
              </div>
              <button
                v-if="index >= openedCount"
                type="button"
                class="btn-ghost h-10 px-3"
                :disabled="index !== openedCount"
                :aria-controls="`diagnose-level-${index}`"
                aria-expanded="false"
                @click="openLevel(index)"
              >
                {{ levelActions[index] ?? '展开' }}
              </button>
              <span v-else class="flex items-center gap-1.5 text-xs text-math"><Check class="h-3.5 w-3.5" aria-hidden="true" />已展开</span>
            </div>
            <p v-show="index < openedCount" :id="`diagnose-level-${index}`" tabindex="-1" class="mt-3 scroll-mt-16 whitespace-pre-wrap break-words text-[15px] leading-8 text-ink-soft">{{ level.content }}</p>
          </li>
        </ol>
        <div v-if="openedCount || !problem.levels.length" class="mt-5 border-t border-line pt-4">
          <p v-if="openedCount >= problem.levels.length && problem.finalQuestion" class="mb-3 whitespace-pre-wrap break-words text-[15px] leading-7 text-ink-soft">{{ problem.finalQuestion }}</p>
          <div class="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap">
            <button v-if="openedCount >= problem.levels.length" type="button" class="btn-ink h-11" @click="goVariant">
              去变式训练<ArrowRight class="h-4 w-4" aria-hidden="true" />
            </button>
            <button v-if="openedCount" type="button" class="btn-ghost h-11" @click="askCoach">
              <MessageCircle class="h-4 w-4" aria-hidden="true" />问本题教练
            </button>
          </div>
        </div>
      </section>
    </div>

    <p v-if="busy" class="flex items-center gap-2.5 rounded-xl border border-math/25 bg-math/[0.045] px-4 py-3 text-sm text-ink-soft" role="status">
      <LoaderCircle class="h-4 w-4 shrink-0 animate-spin text-math" aria-hidden="true" />
      {{ busy === 'image' ? '正在识别题目并生成讲解，可能需要几十秒。' : '正在生成分层讲解，可能需要几十秒。' }}
      <button type="button" class="btn-ghost ml-auto min-h-11 shrink-0 text-xs" @click="cancelRequest">取消等待</button>
    </p>
    <div v-if="error" class="flex items-start gap-2.5 rounded-xl border border-danger/25 bg-danger/[0.045] px-4 py-3 text-sm" role="alert">
      <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <div class="min-w-0 break-words">
        <p class="font-medium text-danger">{{ error.message }}</p>
        <p v-if="error.code !== 'diagnose_failed'" class="mt-0.5 text-xs text-ink-soft">{{ error.code }}</p>
      </div>
    </div>
  </div>
</template>
