<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, Camera, ChevronRight, FileText, Lightbulb, RefreshCw, Sparkles, TrendingUp } from 'lucide-vue-next'
import type { MathProblem } from '@/mock/types'
import { ApiError } from '@/api/client'
import { diagnoseProblem, fetchSocraticProblem, recognizeProblem, uploadMathImage } from '@/api/math'
import { useMock } from '@/lib/mode'
import { PageHeader } from 'xiaobo-ui'

const router = useRouter()

const stage = ref<'capture' | 'confirm' | 'teach'>('capture')
const recognizing = ref(false)
const confirming = ref(false)
const confirmError = ref('')
const problem = ref<MathProblem | null>(null)
const editText = ref('')
const loading = ref(true)
const captureError = ref<ApiError | null>(null)
const contentItemId = ref<number | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const levelIcons = [Lightbulb, Sparkles, FileText]
const openedLevels = ref<number[]>([])

onMounted(async () => {
  if (useMock) {
    problem.value = await fetchSocraticProblem()
  }
  loading.value = false
})

async function simulateCapture() {
  recognizing.value = true
  problem.value = await recognizeProblem()
  editText.value = problem.value.stem
  recognizing.value = false
  stage.value = 'confirm'
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (useMock) {
    await simulateCapture()
    return
  }
  await runCapture(file)
}

async function runCapture(file: File) {
  recognizing.value = true
  captureError.value = null
  try {
    const imageAssetId = await uploadMathImage(file)
    const outcome = await diagnoseProblem({ imageAssetId })
    problem.value = outcome.problem
    contentItemId.value = outcome.contentItemId
    editText.value = outcome.problem.stem
    openedLevels.value = []
    stage.value = 'confirm'
  } catch (error) {
    captureError.value =
      error instanceof ApiError ? error : new ApiError('capture_failed', '拍题诊断失败', 0)
  } finally {
    recognizing.value = false
  }
}

async function confirm() {
  if (!problem.value || confirming.value) return
  const corrected = editText.value.trim()
  if (!corrected) {
    confirmError.value = '题目文本不能为空'
    return
  }
  if (useMock || corrected === problem.value.stem) {
    problem.value.stem = corrected
    stage.value = 'teach'
    return
  }
  confirming.value = true
  confirmError.value = ''
  try {
    const outcome = await diagnoseProblem({ text: corrected })
    problem.value = outcome.problem
    contentItemId.value = outcome.contentItemId
    editText.value = outcome.problem.stem
    openedLevels.value = []
    stage.value = 'teach'
  } catch (error) {
    confirmError.value = error instanceof Error ? error.message : '按修正后的题目重新诊断失败'
  } finally {
    confirming.value = false
  }
}

function goVariant() {
  const query =
    useMock || contentItemId.value === null ? {} : { source: String(contentItemId.value) }
  router.push({ path: '/math/variant', query })
}

function openLevel(i: number) {
  if (!openedLevels.value.includes(i)) {
    openedLevels.value.push(i)
  }
}

function isLevelOpen(i: number) {
  return openedLevels.value.includes(i)
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="数学 · 拍题诊断"
      title="拍题诊断与分层讲解"
      desc="AI 只提问、不代笔：先思路，再提示，最后才是完整解法。"
      accent="math"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载…</div>

    <div v-else-if="stage === 'capture'" class="card p-5 md:p-6">
      <input
        ref="fileInput"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        class="hidden"
        @change="onFileChange"
      />
      <div
        class="grid cursor-pointer place-items-center rounded-xl border-2 border-dashed border-line py-12 transition-colors hover:border-math/40 hover:bg-math/[0.02]"
        @click="fileInput?.click()"
      >
        <Camera class="h-9 w-9 text-ink-faint" />
        <p class="mt-3 text-sm text-ink-soft">拍照或上传题目图片，AI 识别题目后进入讲解</p>
        <p class="mt-1 text-xs text-ink-faint">支持印刷体与手写公式，识别结果可手动修正</p>
      </div>
      <div
        v-if="captureError"
        class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5"
      >
        <div class="flex items-center gap-1.5">
          <AlertTriangle class="h-4 w-4 text-danger" />
          <p class="text-xs font-medium text-danger">{{ captureError.code }}</p>
        </div>
        <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ captureError.message }}</p>
      </div>
      <button class="btn-ink mt-4 w-full" :disabled="recognizing" @click="fileInput?.click()">
        <Camera class="h-4 w-4" />
        {{ recognizing ? '上传识别中…（可能需要几十秒）' : useMock ? '模拟拍照识别' : '选择图片开始识别' }}
      </button>
      <p class="mt-3 text-center text-xs text-ink-faint">
        {{ useMock ? '演示模式：直接载入一道导数恒成立真题' : '支持 JPG / PNG / WebP，超出格式或大小限制会提示具体错误' }}
      </p>
    </div>

    <div v-else-if="stage === 'confirm'" class="card p-5 md:p-6">
      <h2 class="font-display text-xl font-semibold text-ink">识别结果（可编辑）</h2>
      <textarea v-model="editText" rows="3" class="input mt-3" />
      <div class="mt-3 flex flex-wrap gap-2">
        <span class="chip bg-math/[0.06] text-math">{{ problem?.knowledge }}</span>
        <span class="chip border border-line text-ink-faint">{{ problem?.source }}</span>
      </div>
      <div class="mt-4 flex gap-2">
        <button class="btn-ghost" :disabled="confirming" @click="stage = 'capture'"><RefreshCw class="h-4 w-4" />重新识别</button>
        <button class="btn-ink" :disabled="confirming" @click="confirm">
          {{ confirming ? '按修正题目重新诊断中…' : '确认题目，开始讲解' }}
        </button>
      </div>
      <p class="mt-2 text-xs text-ink-faint">修改题面后会按修正内容重新生成讲解与变式来源。</p>
      <p v-if="confirmError" class="mt-2 text-[13px] text-danger" role="alert">{{ confirmError }}</p>
    </div>

    <div v-else class="space-y-4">
      <div class="card overflow-hidden">
        <div class="h-1 bg-math" />
        <div class="p-5 md:p-6">
          <div class="flex items-center gap-2 text-xs text-ink-faint">
            <span class="chip bg-math/[0.06] text-math">{{ problem?.knowledge }}</span>
            <span>{{ problem?.source }}</span>
          </div>
          <p class="mt-3 text-[18px] leading-8 text-ink">{{ problem?.stem }}</p>
        </div>
      </div>

      <div v-for="(lv, i) in problem?.levels" :key="i" class="card p-5">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2.5">
            <span class="grid h-8 w-8 place-items-center rounded-lg bg-math/[0.07]">
              <component :is="levelIcons[i]" class="h-4 w-4 text-math" />
            </span>
            <p class="text-[17px] font-medium text-ink">{{ lv.title }}</p>
          </div>
          <button
            v-if="!isLevelOpen(i)"
            class="btn-soft h-8 text-math"
            :disabled="i > 0 && !isLevelOpen(i - 1)"
            @click="openLevel(i)"
          >
            {{ i === 0 ? '先自己想 3 分钟' : i === 1 ? '还是没思路，要提示' : '看完整解法' }}
          </button>
        </div>
        <p v-if="isLevelOpen(i)" class="mt-3 whitespace-pre-line text-[16px] leading-8 text-ink-soft">{{ lv.content }}</p>
        <p v-else-if="i === 0" class="mt-2 text-xs text-ink-faint">建议先自己推一步，再看思路不迟。</p>
        <p v-else-if="i === 1" class="mt-2 text-xs text-ink-faint">看完思路并尝试后，再打开提示。</p>
      </div>

      <div v-if="isLevelOpen((problem?.levels.length ?? 0) - 1)" class="card overflow-hidden">
        <div class="h-1 bg-math" />
        <div class="p-5">
          <div class="flex items-start gap-2.5">
            <TrendingUp class="mt-0.5 h-4 w-4 shrink-0 text-math" />
            <p class="text-[16px] leading-8 text-ink-soft">{{ problem?.finalQuestion }}</p>
          </div>
          <button class="btn-ink mt-4" @click="goVariant">
            检验掌握：去变式训练<ChevronRight class="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
