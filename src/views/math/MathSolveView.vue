<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { AlertTriangle, ArrowLeft, ArrowRight, Check, FileCheck2, LoaderCircle, RotateCcw } from 'lucide-vue-next'
import { gradeMathSolution, MathSolutionJobFailed, uploadMathImage, type MathSolutionGrade } from '@/api/math'
import { ApiError } from '@/api/client'
import { useMock } from '@/lib/mode'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import SolutionCanvas from '@/components/math/SolutionCanvas.vue'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'

type Stage = 'write' | 'preview' | 'result'
const stage = ref<Stage>('write')
const problemText = ref('')
const solutionCanvas = ref<InstanceType<typeof SolutionCanvas> | null>(null)
const hasAnswer = ref(false)
const preparing = ref(false)
const busy = ref<'upload' | 'grade' | null>(null)
const previewUrl = ref('')
const previewBlob = ref<Blob | null>(null)
const confirmedProblem = ref('')
const result = ref<MathSolutionGrade | null>(null)
const error = ref('')
const assetId = ref<number | null>(null)
let idempotencyKey = ''
let activeController: AbortController | null = null
let generation = 0
let disposed = false
const locked = computed(() => preparing.value || busy.value !== null)
const steps = ['写下答案', '预览确认', '查看批改']
const stepLabels = { correct: '正确', partial: '还可补充', incorrect: '需要修改', unknown: '暂无法判断' }
const currentStep = computed(() => ({ write: 0, preview: 1, result: 2 })[stage.value])

function clearPreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
  previewBlob.value = null
}

async function focusHeading() {
  await nextTick()
  const id = { write: 'solve-answer-title', preview: 'solve-preview-title', result: 'solve-result-title' }[stage.value]
  if (!disposed) document.getElementById(id)?.focus()
}

async function preparePreview() {
  if (locked.value || !hasAnswer.value) return
  error.value = ''
  preparing.value = true
  const current = generation
  try {
    const blob = await solutionCanvas.value?.exportPng()
    if (!blob || disposed || current !== generation) return
    clearPreview()
    previewBlob.value = blob
    previewUrl.value = URL.createObjectURL(blob)
    confirmedProblem.value = problemText.value.trim()
    assetId.value = null
    idempotencyKey = crypto.randomUUID()
    result.value = null
    stage.value = 'preview'
    await focusHeading()
  } catch (cause) {
    if (!disposed && current === generation) error.value = cause instanceof Error ? cause.message : '图片生成失败，请重试。'
  } finally {
    if (!disposed && current === generation) preparing.value = false
  }
}

function editAnswer() {
  if (busy.value) return
  stage.value = 'write'
  error.value = ''
  void focusHeading()
}

async function submit() {
  if (busy.value || !previewBlob.value || stage.value !== 'preview') return
  error.value = ''
  const current = ++generation
  const controller = new AbortController()
  activeController = controller
  const isCurrent = () => !disposed && !controller.signal.aborted && current === generation
  try {
    if (assetId.value === null) {
      busy.value = 'upload'
      const id = await uploadMathImage(new File([previewBlob.value], 'math-answer.png', { type: 'image/png' }), { signal: controller.signal })
      if (!isCurrent()) return
      assetId.value = id
    }
    busy.value = 'grade'
    const outcome = await gradeMathSolution({
      ...(confirmedProblem.value ? { problemText: confirmedProblem.value } : {}),
      answerAssetId: assetId.value,
      idempotencyKey,
    }, { signal: controller.signal })
    if (!isCurrent()) return
    result.value = outcome
    stage.value = 'result'
    await focusHeading()
  } catch (cause) {
    if (!isCurrent()) return
    if (cause instanceof MathSolutionJobFailed) idempotencyKey = crypto.randomUUID()
    error.value = cause instanceof ApiError || cause instanceof Error ? cause.message : '批改失败，请重试。'
  } finally {
    if (isCurrent()) {
      busy.value = null
      activeController = null
    }
  }
}

function stop() {
  generation++
  activeController?.abort()
  activeController = null
  busy.value = null
  preparing.value = false
}

onBeforeRouteLeave(stop)
onBeforeUnmount(() => {
  disposed = true
  stop()
  clearPreview()
})
</script>

<template>
  <div class="math-solve mx-auto min-w-0 max-w-[76rem] space-y-4 sm:space-y-5">
    <StudyWorkspaceHeader title="手写解答评分" eyebrow="数学 · 写下你的解法" description="拍下作答，或直接手写。先检查答案图片，再逐步看看哪里做对、哪里还可以补充。" :back-to="'/math/diagnose'" back-label="返回解题" />

    <p v-if="useMock" class="rounded-xl border border-line bg-sand/40 px-4 py-3 text-sm leading-7 text-ink-soft" role="note"><strong class="font-medium text-ink">演示模式</strong> · 可以体验拍照、手写与预览；批改展示固定示例，不会真实识别或评分。</p>

    <ol class="flex min-w-0 gap-2 border-b border-line pb-3 sm:gap-5" aria-label="作答进度">
      <li v-for="(label, index) in steps" :key="label" class="flex min-w-0 flex-1 flex-col items-center gap-1 text-xs leading-6 sm:flex-none sm:flex-row sm:gap-2 sm:text-sm" :class="index === currentStep ? 'text-ink' : 'text-ink-soft'" :aria-current="index === currentStep ? 'step' : undefined">
        <span class="grid size-6 shrink-0 place-items-center rounded-full border text-xs" :class="index === currentStep ? 'border-ink-soft bg-sand' : 'border-line'">{{ index + 1 }}</span>
        <span>{{ label }}</span>
      </li>
    </ol>

    <div v-show="stage === 'write'" class="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(15rem,0.7fr)_minmax(0,1.3fr)]">
      <section class="min-w-0 rounded-2xl border border-line bg-surface p-4 sm:p-6" aria-labelledby="solve-problem-title" data-od-id="solve-problem">
        <h2 id="solve-problem-title" class="font-display text-2xl font-medium leading-[1.4] text-ink">这道题是什么？</h2>
        <label for="solve-problem" class="mb-2 mt-3 block text-sm leading-7 text-ink-soft">题面文字 <span class="text-xs">· 选填</span></label>
        <textarea id="solve-problem" v-model="problemText" class="input block min-h-28 w-full resize-y text-base leading-7" rows="4" maxlength="6000" placeholder="可粘贴完整题目；题面已在照片中时可以留空。" :disabled="locked" />
        <OcrInput :disabled="locked || stage !== 'write'" :current-text="problemText" :max-length="6000" @recognized="problemText = appendOcrText(problemText, $event)" />
        <p class="mt-3 text-sm leading-7 text-ink-soft">答案请写在右侧手写板，或上传包含解题步骤的照片。只有题面文字还不能批改。</p>
      </section>

      <section class="min-w-0 rounded-2xl border border-line bg-surface p-4 sm:p-6" aria-labelledby="solve-answer-title" data-od-id="solve-answer">
        <h2 id="solve-answer-title" tabindex="-1" class="mb-2 scroll-mt-20 font-display text-2xl font-medium leading-[1.4] text-ink focus:outline-none">把解题过程留下来</h2>
        <p class="mb-4 text-sm leading-7 text-ink-soft">答案图片必填。拍照时请保留题目和完整步骤。</p>
        <SolutionCanvas ref="solutionCanvas" :disabled="locked || stage !== 'write'" @change="hasAnswer = $event; error = ''" @error="error = $event" />
        <div class="mt-5 border-t border-line pt-4">
          <button type="button" class="btn-brand min-h-11 w-full sm:w-auto" :disabled="locked || !hasAnswer" @click="preparePreview">
            <LoaderCircle v-if="preparing" class="size-4 animate-spin" aria-hidden="true" />{{ preparing ? '正在合成图片…' : '预览答案图片' }}<ArrowRight v-if="!preparing" class="size-4" aria-hidden="true" />
          </button>
          <p v-if="!hasAnswer" class="mt-2 text-xs leading-6 text-ink-soft">先写一笔，或选择作答照片，即可预览。</p>
        </div>
      </section>
    </div>

    <section v-if="stage === 'preview'" class="rounded-2xl border border-line bg-surface p-4 sm:p-6" aria-labelledby="solve-preview-title" data-od-id="solve-preview">
      <div class="grid min-w-0 items-start gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <div class="min-w-0">
          <h2 id="solve-preview-title" tabindex="-1" class="font-display text-2xl font-medium leading-[1.4] text-ink focus:outline-none">检查一下，再交卷</h2>
          <p class="mb-4 mt-2 text-sm leading-7 text-ink-soft">这是即将提交的完整图片，请确认照片清晰、笔迹和步骤没有缺失。</p>
          <img :src="previewUrl" alt="合成后的答案预览，包含照片底图和全部手写笔迹" class="block max-h-[70vh] w-full rounded-lg border border-line bg-white object-contain" />
        </div>
        <div class="min-w-0 rounded-xl bg-paper p-4 sm:p-5">
          <h3 class="font-display text-xl font-medium leading-[1.4] text-ink">本次提交</h3>
          <p class="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ confirmedProblem || '题面文字未填写，将从答案图片中读取题目。' }}</p>
          <p v-if="useMock" class="mt-4 text-sm leading-7 text-ink-soft">当前为演示模式，确认后显示固定示例。</p>
          <div class="mt-5 flex flex-col gap-2">
            <button type="button" class="btn-brand min-h-11" :disabled="busy !== null" @click="submit"><LoaderCircle v-if="busy" class="size-4 animate-spin" aria-hidden="true" /><Check v-else class="size-4" aria-hidden="true" />{{ busy === 'upload' ? '正在上传答案…' : busy === 'grade' ? '正在逐步批改…' : error ? '重试批改' : useMock ? '确认，查看演示批改' : '确认图片，开始批改' }}</button>
            <button type="button" class="btn-ghost min-h-11" :disabled="busy !== null" @click="editAnswer"><ArrowLeft class="size-4" aria-hidden="true" />返回修改</button>
            <button v-if="busy" type="button" class="btn-ghost min-h-11" @click="stop">取消等待</button>
          </div>
          <p v-if="busy" class="mt-3 text-sm leading-7 text-ink-soft" role="status">{{ busy === 'upload' ? '正在上传你确认的图片。' : '正在读取解答并检查步骤，可能需要几十秒。' }}</p>
        </div>
      </div>
    </section>

    <section v-if="stage === 'result' && result" class="min-w-0 rounded-2xl border border-line bg-surface p-4 sm:p-6" aria-labelledby="solve-result-title" data-od-id="solve-result">
      <div class="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5">
        <div class="min-w-0">
          <p class="mb-2 flex items-center gap-2 text-xs leading-6 text-ink-soft"><FileCheck2 class="size-4" aria-hidden="true" />{{ useMock ? '演示批改结果' : '作答批改结果' }}</p>
          <h2 id="solve-result-title" tabindex="-1" class="font-display text-2xl font-medium leading-[1.4] text-ink focus:outline-none">{{ result.status === 'needs_clearer_image' ? '这张图片还不够清楚' : result.status === 'insufficient_context' ? '还需要完整题目' : '看看你的解题过程' }}</h2>
        </div>
        <div v-if="result.status === 'graded' && result.score !== null" class="text-right text-ink" aria-label="得分"><span class="font-display text-4xl font-medium leading-[1.3]">{{ result.score }}</span><span class="ml-1 text-sm text-ink-soft">/ {{ result.maxScore }} 分</span></div>
        <p v-else class="rounded-lg bg-sand/50 px-3 py-2 text-sm text-ink-soft">{{ result.status !== 'graded' ? '暂不评分' : '本次未提供分数' }}</p>
      </div>
      <div v-if="result.status !== 'graded'" class="mt-5 flex items-start gap-3 text-sm leading-7 text-ink-soft" role="status"><AlertTriangle class="mt-1 size-5 shrink-0" aria-hidden="true" /><p class="text-ink">{{ result.status === 'needs_clearer_image' ? '请重新拍摄，确保对焦清楚、光线均匀、完整保留解答。' : '请补充题面文字，或重新拍摄包含完整题目与解答的照片。' }}</p></div>
      <div class="mt-5 grid min-w-0 gap-6 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
        <div class="min-w-0 space-y-5">
          <div><h3 class="font-display text-xl font-medium leading-[1.4] text-ink">整体反馈</h3><p class="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ result.feedback || '本次未提供整体反馈。' }}</p></div>
          <details class="rounded-xl border border-line p-4"><summary class="cursor-pointer text-sm font-medium leading-7 text-ink">识别到的作答</summary><p class="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ result.transcription || '本次未返回作答转写。' }}</p></details>
        </div>
        <div class="min-w-0"><h3 class="font-display text-xl font-medium leading-[1.4] text-ink">逐步检查</h3><ol v-if="result.steps.length" class="mt-3 divide-y divide-line"><li v-for="(step, index) in result.steps" :key="index" class="min-w-0 py-4 first:pt-0"><div class="flex flex-wrap items-start justify-between gap-2 text-sm leading-7"><h4 class="min-w-0 font-medium text-ink">{{ index + 1 }}. {{ step.title }}</h4><span class="text-ink-soft">{{ stepLabels[step.status] || '暂无法判断' }}</span></div><p v-if="step.feedback" class="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ step.feedback }}</p></li></ol><p v-else class="mt-3 text-sm leading-7 text-ink-soft">本次未返回分步反馈。</p></div>
      </div>
      <div class="mt-6 flex flex-wrap gap-2 border-t border-line pt-4"><button type="button" class="btn-ink min-h-11" @click="editAnswer"><RotateCcw class="size-4" aria-hidden="true" />{{ result.status === 'needs_clearer_image' ? '重新拍照或补写' : result.status === 'insufficient_context' ? '补充题目' : '修改答案，再批一次' }}</button><details class="w-full"><summary class="cursor-pointer py-3 text-sm leading-7 text-ink-soft">查看本次提交的图片</summary><img :src="previewUrl" alt="本次批改提交的答案图片" class="mt-2 max-h-[70vh] w-full rounded-lg border border-line bg-white object-contain" /></details></div>
    </section>

    <div v-if="error" class="flex min-w-0 items-start gap-2.5 rounded-xl border border-danger/30 bg-surface px-4 py-3 text-sm leading-7 text-danger" role="alert"><AlertTriangle class="mt-1 size-4 shrink-0" aria-hidden="true" /><p class="min-w-0 break-words">{{ error }}</p></div>
  </div>
</template>

<style scoped>
.math-solve { overflow-wrap: anywhere; }
.math-solve :deep(button), .math-solve :deep(select) { letter-spacing: 0.02em; }
</style>
