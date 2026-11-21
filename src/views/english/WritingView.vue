<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { BookOpen, FileText, Library, Send } from 'lucide-vue-next'
import {
  fetchWritingTask,
  fetchWritingWorks,
  submitWritingEssay,
  submitWritingFrameworkReview,
  type WritingEssayResult,
  type WritingFrameworkFeedback,
  type WritingTaskWire,
  type WritingWorkData,
} from '@/api/english'
import { PageHeader } from 'xiaobo-ui'
import EssayReview from '@/components/EssayReview.vue'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import DictateButton from '@/components/audio/DictateButton.vue'
import { appendTranscript, browserTtsSupported, micSupported } from '@/lib/voice'
import { useMock } from '@/lib/mode'
import { ApiError } from '@/api/client'

const tab = ref<'continuation' | 'letter' | 'library'>('continuation')
const task = ref<WritingTaskWire | null>(null)
const loading = ref(true)
const loadError = ref('')
const inputs = ref<string[]>([])
const submitted = ref(false)
const submitting = ref(false)
const submitError = ref('')
const feedback = ref<WritingFrameworkFeedback | null>(null)
const essayText = ref('')
const essayResult = ref<WritingEssayResult | null>(null)
const essaySubmitting = ref(false)
const essayError = ref('')
const works = ref<WritingWorkData[]>([])
const worksLoading = ref(false)
const worksError = ref('')

const materialSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const materialSpeakError = ref('')

// mock 模式保留原两标签演示；真实模式追加「习作库」（GET /english/writing/works）
const tabs = computed(() => {
  const base = [
    { key: 'continuation' as const, title: '读后续写', icon: BookOpen },
    { key: 'letter' as const, title: '应用文', icon: FileText },
  ]
  return useMock ? base : [...base, { key: 'library' as const, title: '习作库', icon: Library }]
})

const wireTaskType = computed<'continuation' | 'application'>(() =>
  tab.value === 'letter' ? 'application' : 'continuation',
)

function errMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : '请求失败，请稍后重试'
}

async function loadWorks() {
  worksLoading.value = true
  worksError.value = ''
  try {
    works.value = await fetchWritingWorks()
  } catch (err) {
    worksError.value = errMessage(err)
  } finally {
    worksLoading.value = false
  }
}

async function load() {
  const key = tab.value
  if (key === 'library') {
    await loadWorks()
    return
  }
  loading.value = true
  loadError.value = ''
  submitted.value = false
  feedback.value = null
  essayResult.value = null
  essayError.value = ''
  submitError.value = ''
  essayText.value = ''
  try {
    task.value = await fetchWritingTask(key)
    inputs.value = task.value.framework.map((f) => (useMock ? f.answer : ''))
  } catch (err) {
    task.value = null
    loadError.value = errMessage(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(tab, load)

async function submitFramework() {
  if (useMock) {
    submitting.value = true
    await new Promise((r) => setTimeout(r, 700))
    submitting.value = false
    submitted.value = true
    return
  }
  submitting.value = true
  submitError.value = ''
  try {
    feedback.value = await submitWritingFrameworkReview({
      taskType: wireTaskType.value,
      framework: {
        taskId: task.value?.id,
        type: wireTaskType.value,
        paragraphPlans: inputs.value.map((t) => t.trim()).filter((t) => t !== ''),
      },
    })
    submitted.value = true
  } catch (err) {
    submitError.value = errMessage(err)
  } finally {
    submitting.value = false
  }
}

async function submitEssay() {
  essaySubmitting.value = true
  essayError.value = ''
  try {
    essayResult.value = await submitWritingEssay({
      taskType: wireTaskType.value,
      title: task.value?.title,
      text: essayText.value,
    })
  } catch (err) {
    essayError.value = errMessage(err)
  } finally {
    essaySubmitting.value = false
  }
}

function verdictCls(verdict: string): string {
  if (verdict.includes('不成立') || verdict.includes('无效')) return 'bg-danger/10 text-danger'
  if (verdict.includes('需调整') || verdict.includes('待调整')) return 'bg-warn/10 text-warn'
  if (verdict.includes('可行') || verdict.includes('成立')) return 'bg-success/10 text-success'
  return 'bg-ink/[0.06] text-ink-soft'
}

function appendFrameworkTranscript(i: number, text: string) {
  inputs.value[i] = appendTranscript(inputs.value[i] ?? '', text)
}

function appendEssayTranscript(text: string) {
  essayText.value = appendTranscript(essayText.value, text)
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="英语 · 写作"
      title="读后续写与应用文"
      desc="先交情节框架，AI 点评走向是否成立，再给逐段批改。"
      accent="english"
    />

    <div class="mb-5 flex gap-1.5 overflow-x-auto pb-1">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="chip shrink-0 border transition-colors"
        :class="tab === t.key ? 'border-english/30 bg-english/[0.06] font-medium text-english' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        @click="tab = t.key"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.title }}
      </button>
    </div>

    <div v-if="!useMock && tab === 'library'" class="space-y-4">
      <div v-if="worksLoading" class="card p-8 text-center text-sm text-ink-faint">正在载入习作库…</div>
      <p v-else-if="worksError" class="card p-8 text-center text-sm text-danger">{{ worksError }}</p>
      <p v-else-if="works.length === 0" class="card p-8 text-center text-sm text-ink-faint">
        还没有英语习作记录，提交第一篇习作后会在这里留档。
      </p>
      <div v-else class="space-y-3">
        <div v-for="w in works" :key="w.id" class="card p-4 md:p-5">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <p class="font-display text-[17px] font-medium text-ink">{{ w.title }}</p>
            <span class="text-xs text-ink-faint">{{ w.workType }} · {{ w.createdAt.slice(0, 10) }}</span>
          </div>
          <div v-for="v in w.versions" :key="v.id" class="mt-3 rounded-xl border border-line p-3.5">
            <p class="text-xs font-medium text-ink-soft">版本 {{ v.versionNo }} · {{ v.createdAt.slice(0, 10) }}</p>
            <p class="mt-1.5 line-clamp-3 whitespace-pre-line text-[15px] leading-7 text-ink-soft">{{ v.text }}</p>
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在载入写作任务…</div>

    <div v-else-if="loadError" class="card p-8 text-center text-sm text-danger">{{ loadError }}</div>

    <div v-else-if="task" class="space-y-4">
      <div class="card p-5 md:p-6">
        <div class="flex items-center justify-between gap-2">
          <h2 class="font-display text-xl font-medium text-ink">{{ task.title }}</h2>
        </div>
        <p class="mt-1 text-xs text-english">{{ task.introZh }}</p>
        <p class="mt-3 whitespace-pre-line text-[16px] leading-8 text-ink-soft">{{ task.material }}</p>
        <div class="mt-3 flex flex-wrap items-center gap-1.5">
          <SpeakButton
            ref="materialSpeakRef"
            :text="task.material"
            label="朗读材料"
            @error="(message: string) => (materialSpeakError = message)"
          />
        </div>
        <p
          v-if="materialSpeakError"
          class="mt-1.5 text-2xs text-danger"
          aria-live="polite"
        >
          {{ materialSpeakError }}
          <button
            v-if="!useMock && browserTtsSupported"
            type="button"
            class="ml-1 underline underline-offset-2 hover:text-danger/80"
            @click="materialSpeakRef?.speakBrowser()"
          >改用浏览器朗读</button>
        </p>
      </div>

      <div class="card p-5 md:p-6">
        <h3 class="text-[17px] font-medium text-ink">第一步 · 提交情节框架</h3>
        <p class="mt-1 text-xs text-ink-faint">不用写成文，先用中文或英文把两段情节走向说清楚。</p>
        <p v-if="micSupported && !useMock" class="mt-1 text-2xs leading-5 text-ink-faint">
          支持录音转写：录音上传到语音转写服务，转写结果先填入输入框，可修改后再提交。
        </p>
        <div class="mt-4 space-y-4">
          <div v-for="(f, i) in task.framework" :key="i">
            <div class="flex items-center justify-between gap-2">
              <label class="label mb-0">{{ f.label }}</label>
              <DictateButton @transcript="(text: string) => appendFrameworkTranscript(i, text)" />
            </div>
            <textarea v-model="inputs[i]" rows="2" class="input" />
          </div>
          <div class="flex justify-end">
            <button class="btn-ink" :disabled="submitting" @click="submitFramework">
              <Send class="h-4 w-4" />{{ submitting ? 'AI 点评中…' : submitted ? '已提交，可查看批改' : '提交框架，查看点评' }}
            </button>
          </div>
        </div>

        <div v-if="useMock && submitted" class="mt-5 space-y-2.5 border-t border-line pt-5">
          <p v-for="(f, i) in task.framework" :key="i" class="rounded-xl bg-english/[0.03] p-3.5 text-[15px] leading-7 text-ink-soft">
            <span class="font-medium text-english">{{ f.label }}</span> · 参考走向：{{ f.answer }}
          </p>
        </div>
        <div v-else-if="feedback" class="mt-5 space-y-3 border-t border-line pt-5">
          <div class="flex items-center gap-2">
            <span class="chip" :class="verdictCls(feedback.verdict)">{{ feedback.verdict }}</span>
            <p class="text-[15px] font-medium text-ink">框架整体结论</p>
          </div>
          <div v-for="(s, i) in feedback.slots" :key="i" class="rounded-xl border border-line p-4">
            <div class="flex items-center gap-2">
              <span class="chip" :class="verdictCls(s.verdict)">{{ s.verdict }}</span>
              <p class="text-[15px] font-medium text-ink">{{ s.key }}</p>
            </div>
            <p class="mt-2 text-[15px] leading-7 text-ink-soft">{{ s.comment }}</p>
          </div>
          <div class="rounded-xl bg-ink/[0.03] p-4">
            <p class="text-xs font-medium text-ink-soft">整体建议</p>
            <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ feedback.overall }}</p>
          </div>
        </div>
        <p v-if="submitError" class="mt-3 text-sm text-danger">{{ submitError }}</p>
      </div>

      <div v-if="submitted">
        <div class="mb-3 flex items-center gap-2">
          <span class="h-px flex-1 bg-line" />
          <span class="text-xs text-ink-faint">第二步 · 习作批改</span>
          <span class="h-px flex-1 bg-line" />
        </div>

        <template v-if="useMock">
          <EssayReview v-if="task.review" :review="task.review" accent="english" />
        </template>
        <template v-else>
          <div class="card p-5 md:p-6">
            <h3 class="text-[17px] font-medium text-ink">提交习作全文</h3>
            <div class="mt-4 grid gap-4">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="label mb-0">习作全文</span>
                <DictateButton
                  hint="录音上传到语音转写服务，转写结果先填入输入框，可修改后再提交"
                  @transcript="appendEssayTranscript"
                />
              </div>
              <textarea v-model="essayText" rows="10" class="input" placeholder="粘贴或口述你的习作全文，AI 将逐段批注并按四个维度评分…" />
              <div class="flex flex-wrap items-center justify-between gap-3">
                <p class="text-xs leading-5 text-ink-faint">
                  批改为异步任务：逐段批注 · Content / Organization / Language / Cohesion 四维评分。
                </p>
                <button class="btn-ink" :disabled="essaySubmitting || essayText.trim() === ''" @click="submitEssay">
                  <Send class="h-4 w-4" />{{ essaySubmitting ? 'AI 批改中…' : '提交习作，获取批改' }}
                </button>
              </div>
              <p v-if="essayError" class="text-sm text-danger">{{ essayError }}</p>
            </div>
          </div>
          <div v-if="essayResult" class="space-y-3">
            <p class="text-xs text-ink-faint">
              已存入习作库（作品 #{{ essayResult.workId }} · 版本 #{{ essayResult.versionId }}），可在「习作库」标签页查看。
            </p>
            <EssayReview :review="essayResult.essay" accent="english" />
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
