<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowUpRight, BookOpen, FileText, Library, LogIn, MessageCircle, Send } from '@lucide/vue'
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
import EssayReview from '@/components/EssayReview.vue'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { browserTtsSupported, micSupported } from '@/lib/voice'
import { useMock } from '@/lib/mode'
import { ApiError, isSessionExpired, loginAgain } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore } from '@/stores/coach'
import WritingEditor from './WritingEditor.vue'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'

type WritingMode = 'continuation' | 'letter'

const props = defineProps<{ mode?: WritingMode }>()
const route = useRoute()
const auth = useAuthStore()
const coach = useCoachStore()
const base = '/english/writing'
const modes = ['continuation', 'letter'] as const
const exercises = {
  continuation: {
    title: '读后续写',
    english: 'Story continuation',
    desc: '找出人物动机和故事伏笔，为两段续写各定一个走向。',
    framework: '构思情节',
    prompt: '用中文或英文记下每段发生什么、怎样承接前文。',
    icon: BookOpen,
  },
  letter: {
    title: '应用文',
    english: 'Practical writing',
    desc: '想清楚写给谁、为什么写，组织要点写成应用文。',
    framework: '梳理要点',
    prompt: '用中文或英文写下每部分要传达的信息，想想读者需要知道什么。',
    icon: FileText,
  },
}

function newWorkspace() {
  return reactive({
    task: null as WritingTaskWire | null,
    custom: false,
    customMaterial: '',
    customVersion: 0,
    loading: false,
    loadError: '',
    needLogin: false,
    inputs: [] as string[],
    feedback: null as WritingFrameworkFeedback | null,
    reviewedPlans: null as string[] | null,
    submitting: false,
    submitError: '',
    essayText: '',
    submittedEssay: null as string | null,
    essayResult: null as WritingEssayResult | null,
    essaySubmitting: false,
    essayError: '',
  })
}

const workspaces = { continuation: newWorkspace(), letter: newWorkspace() }
const tab = computed(() => props.mode ?? (!useMock && route.query.tab === 'library' ? 'library' : 'continuation'))
const mode = computed(() => props.mode ?? 'continuation')
const workspace = computed(() => workspaces[mode.value])
const exercise = computed(() => exercises[mode.value])
const works = ref<WritingWorkData[]>([])
const worksLoading = ref(false)
const worksError = ref('')
const worksNeedLogin = ref(false)
let worksRequest = 0
let active = true

const materialSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const materialSpeakError = ref('')
const draftScope = computed(() => useMock ? 'demo' : auth.user ? `user-${auth.user.id}` : null)
const plans = computed(() => workspace.value.inputs.map((text) => text.trim()))
const taskMaterial = computed(() => workspace.value.custom ? workspace.value.customMaterial : [workspace.value.task?.title, workspace.value.task?.introZh, workspace.value.task?.material].filter(Boolean).join('\n\n'))
const planComplete = computed(() => taskMaterial.value.trim() !== '' && plans.value.length > 0 && plans.value.every(Boolean))
const planChanged = computed(() => workspace.value.reviewedPlans?.some((text, i) => text !== plans.value[i]) ?? false)
const hasDraft = computed(() => plans.value.some(Boolean) || workspace.value.essayText.trim() !== '' || workspace.value.customMaterial.trim() !== '')

function draftKey(scope: string, kind: WritingMode, id: string) {
  return `hs-study:english-draft:${scope}:${kind}:${id}`
}

for (const kind of modes) {
  const state = workspaces[kind]
  watch([draftScope, () => state.task], ([scope, task], [previousScope]) => {
    if (!scope || !task) return
    if (previousScope && previousScope !== scope) {
      state.inputs = task.framework.map(() => '')
      state.essayText = ''
      state.custom = false
      state.customMaterial = ''
      state.customVersion++
    }
    if (state.inputs.some(Boolean) || state.essayText || state.customMaterial) return
    try {
      const raw = sessionStorage.getItem(draftKey(scope, kind, task.id))
      if (!raw) return
      const saved = JSON.parse(raw)
      if (Array.isArray(saved?.inputs)) {
        state.inputs = task.framework.map((_, i) => typeof saved.inputs[i] === 'string' ? saved.inputs[i] : '')
      }
      if (typeof saved?.essayText === 'string') state.essayText = saved.essayText
      if (typeof saved?.customMaterial === 'string') state.customMaterial = saved.customMaterial.slice(0, 20000)
      state.custom = saved?.custom === true
    } catch {
      return
    }
  }, { flush: 'sync' })
  watch([() => state.inputs.slice(), () => state.essayText, () => state.custom, () => state.customMaterial], ([inputs, essayText, custom, customMaterial]) => {
    const scope = draftScope.value
    if (!scope || !state.task) return
    const key = draftKey(scope, kind, state.task.id)
    try {
      if (inputs.some(Boolean) || essayText || customMaterial) sessionStorage.setItem(key, JSON.stringify({ inputs, essayText, custom, customMaterial }))
      else sessionStorage.removeItem(key)
    } catch {
      return
    }
  })
}

function errMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : '请求失败，请稍后重试'
}

async function loadWorks() {
  const request = ++worksRequest
  worksLoading.value = true
  worksError.value = ''
  worksNeedLogin.value = false
  try {
    const result = await fetchWritingWorks()
    if (active && request === worksRequest) works.value = result
  } catch (err) {
    if (active && request === worksRequest) {
      worksNeedLogin.value = isSessionExpired(err)
      worksError.value = errMessage(err)
    }
  } finally {
    if (request === worksRequest) worksLoading.value = false
  }
}

async function loadTask(kind: WritingMode) {
  const state = workspaces[kind]
  if (state.loading || state.task) return
  state.loading = true
  state.loadError = ''
  state.needLogin = false
  try {
    const task = await fetchWritingTask(kind)
    if (!active || state.custom) return
    state.inputs = task.framework.map(() => '')
    state.task = task
  } catch (err) {
    if (active) {
      state.needLogin = isSessionExpired(err)
      state.loadError = errMessage(err)
    }
  } finally {
    state.loading = false
  }
}

watch(tab, (kind) => {
  materialSpeakError.value = ''
  if (kind === 'library') void loadWorks()
  else void loadTask(kind)
}, { immediate: true })

onBeforeUnmount(() => { active = false })

async function submitFramework() {
  const state = workspace.value
  const task = state.task
  if (!task || state.submitting || state.essaySubmitting || !planComplete.value || (state.reviewedPlans && !planChanged.value)) return
  const taskType = mode.value === 'letter' ? 'application' : 'continuation'
  const paragraphPlans = plans.value.slice()
  state.submitting = true
  state.submitError = ''
  try {
    if (!useMock) {
      const result = await submitWritingFrameworkReview({
        taskType,
        framework: { ...(state.custom ? {} : { taskId: task.id }), type: taskType, paragraphPlans },
        taskMaterial: taskMaterial.value.trim(),
      })
      if (!active) return
      state.feedback = result
    }
    state.reviewedPlans = paragraphPlans
  } catch (err) {
    if (active) state.submitError = errMessage(err)
  } finally {
    state.submitting = false
  }
}

async function submitEssay() {
  const state = workspace.value
  const task = state.task
  const text = state.essayText.trim()
  if (!task || !state.reviewedPlans || !text || state.submitting || state.essaySubmitting || text === state.submittedEssay) return
  const taskType = mode.value === 'letter' ? 'application' : 'continuation'
  state.essaySubmitting = true
  state.essayError = ''
  try {
    if (!useMock) {
      const result = await submitWritingEssay({ taskType, title: state.custom ? `自拟${exercises[mode.value].title}` : task.title, text, taskMaterial: taskMaterial.value.trim() })
      if (!active) return
      state.essayResult = result
      if (tab.value === 'library') void loadWorks()
    }
    state.submittedEssay = text
  } catch (err) {
    if (active) state.essayError = errMessage(err)
  } finally {
    state.essaySubmitting = false
  }
}

function verdictCls(verdict: string): string {
  if (verdict.includes('不成立') || verdict.includes('无效')) return 'bg-danger/10 text-danger'
  if (verdict.includes('需调整') || verdict.includes('待调整')) return 'bg-warn/10 text-warn'
  if (verdict.includes('可行') || verdict.includes('成立')) return 'bg-success/10 text-success'
  return 'bg-ink/[0.06] text-ink-soft'
}

function planLabel(label: string, i: number) {
  if (useMock && mode.value === 'letter' && i === 1) return '第一条建议'
  if (useMock && mode.value === 'letter' && i === 2) return '第二条建议'
  return label
}

function toggleCustom() {
  const state = workspace.value
  if (state.submitting || state.essaySubmitting) return
  if (state.task?.id.startsWith('custom-')) return
  if (!state.task) {
    state.task = {
      id: `custom-${mode.value}`, type: mode.value, title: `自拟${exercise.value.title}`, introZh: '', material: '',
      framework: mode.value === 'continuation' ? [{ label: '第一段情节', answer: '' }, { label: '第二段情节', answer: '' }] : [{ label: '写作目的', answer: '' }, { label: '内容要点', answer: '' }, { label: '结尾', answer: '' }],
    }
    state.inputs = state.task.framework.map(() => '')
    state.loadError = ''
    state.needLogin = false
  }
  state.custom = !state.custom
  state.customVersion++
  invalidateReview()
}

function invalidateReview() {
  const state = workspace.value
  state.feedback = null
  state.reviewedPlans = null
  state.submittedEssay = null
  state.essayResult = null
}

function askCoach() {
  const content = `题目与材料：${taskMaterial.value.slice(0, 1200)}\n当前构思：${plans.value.join('\n').slice(0, 650)}`
  void coach.openWithContext({ subject: 'english', title: exercise.value.title, source: route.fullPath, content }, `请结合题目和原文帮我理清写作思路，先给提示。\n\n${content}`)
}
</script>

<template>
  <div class="mx-auto max-w-5xl space-y-5 md:space-y-6">
    <StudyWorkspaceHeader
      :eyebrow="`英语 · ${props.mode ? exercise.english : 'Writing'}`"
      :title="tab === 'library' ? '英语习作库' : props.mode ? exercise.title : '英语写作'"
      :description="tab === 'library' ? '回看提交过的习作与历史版本。' : props.mode ? exercise.desc : '选一道题，从读材料、搭框架写到成文。'"
      subject="english"
      artwork="/workspace-art/english.webp"
    />

    <nav aria-label="英语写作工作区" class="flex flex-wrap gap-2">
      <RouterLink
        v-for="kind in modes"
        :key="kind"
        :to="`${base}/${kind}`"
        class="inline-flex min-h-10 items-center gap-2 rounded-lg border px-3 text-sm font-medium transition-colors"
        :class="tab === kind ? 'border-english/30 bg-english/[0.08] text-english' : 'border-line bg-surface text-ink-soft hover:border-english/30 hover:text-english'"
      >
        <component :is="exercises[kind].icon" class="h-4 w-4" aria-hidden="true" />
        {{ exercises[kind].title }}
        <ArrowUpRight v-if="props.mode !== kind" class="h-3.5 w-3.5" aria-hidden="true" />
      </RouterLink>
      <RouterLink
        v-if="!useMock"
        :to="{ path: base, query: { tab: 'library' } }"
        :aria-current-value="tab === 'library' ? 'page' : 'false'"
        class="inline-flex min-h-10 items-center gap-2 rounded-lg border px-3 text-sm font-medium transition-colors"
        :class="tab === 'library' ? 'border-english/30 bg-english/[0.08] text-english' : 'border-line bg-surface text-ink-soft hover:border-english/30 hover:text-english'"
      >
        <Library class="h-4 w-4" aria-hidden="true" />
        习作库
      </RouterLink>
    </nav>

    <Transition name="study-load" mode="out-in">
    <div v-if="!useMock && tab === 'library'" class="space-y-4">
      <Transition name="study-load" mode="out-in">
      <p v-if="worksLoading" role="status" class="card p-8 text-center text-sm text-ink-faint">正在载入习作库…</p>
      <div v-else-if="worksError" class="card space-y-3 p-8 text-center text-sm text-danger">
        <p role="alert">{{ worksError }}</p>
        <button type="button" class="btn-ghost" @click="loadWorks">重新载入</button>
        <button v-if="worksNeedLogin" type="button" class="btn-ghost" @click="loginAgain">
          <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
        </button>
      </div>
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
      </Transition>
    </div>

    <p v-else-if="workspace.loading" role="status" class="card p-8 text-center text-sm text-ink-faint">正在载入写作任务…</p>

    <div v-else-if="workspace.loadError" class="card space-y-3 p-8 text-center text-sm text-danger">
      <p role="alert">{{ workspace.loadError }}</p>
      <button type="button" class="btn-ghost" @click="loadTask(mode)">重新载入</button>
      <button v-if="workspace.needLogin" type="button" class="btn-ghost" @click="loginAgain">
        <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
      </button>
      <button type="button" class="btn-ghost" @click="toggleCustom">录入自己的题目</button>
    </div>

    <div v-else-if="workspace.task" :key="mode" class="space-y-4">
      <div class="card paper-workspace min-w-0 p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-xs font-medium text-ink-soft">题目与材料</p>
          <button v-if="!workspace.task.id.startsWith('custom-')" type="button" class="btn-ghost min-h-11 text-xs" :disabled="workspace.submitting || workspace.essaySubmitting" @click="toggleCustom">{{ workspace.custom ? '返回题库题目' : '录入自己的题目' }}</button>
        </div>
        <div v-if="workspace.custom" class="mt-3">
          <label for="english-task-material" class="label">题目、原文与写作要求</label>
          <textarea id="english-task-material" v-model="workspace.customMaterial" rows="8" maxlength="20000" class="input block resize-y text-base" placeholder="输入原文、续写首句或写作要求，也可拍照识别。" :disabled="workspace.submitting || workspace.essaySubmitting" @input="invalidateReview" />
          <OcrInput :target-key="`${mode}:${workspace.customVersion}`" :disabled="workspace.submitting || workspace.essaySubmitting" :current-text="workspace.customMaterial" :max-length="20000" @recognized="workspace.customMaterial = appendOcrText(workspace.customMaterial, $event); invalidateReview()" />
          <p class="mt-2 text-xs leading-6 text-ink-soft">识别内容追加到题面末尾；改题面后需重新提交构思。</p>
        </div>
        <template v-else>
        <h2 class="mt-2 font-display text-2xl font-medium text-ink">{{ workspace.task.title }}</h2>
        <p class="mt-2 text-sm leading-6 text-ink-soft">{{ workspace.task.introZh }}</p>
        <p class="mt-4 whitespace-pre-line break-words border-l-2 border-english/20 pl-3.5 text-[16px] leading-8 text-ink sm:pl-5">{{ workspace.task.material }}</p>
        <div class="mt-3 flex flex-wrap items-center gap-1.5">
          <SpeakButton
            ref="materialSpeakRef"
            :text="workspace.task.material"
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
        </template>
        <button type="button" class="btn-ghost mt-4 min-h-11" :disabled="workspace.submitting || workspace.essaySubmitting || !taskMaterial.trim()" @click="askCoach"><MessageCircle class="h-4 w-4" aria-hidden="true" />问写作教练</button>
      </div>

      <div class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-medium text-ink">第一步 · {{ exercise.framework }}</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">{{ exercise.prompt }}</p>
        <p v-if="hasDraft" class="mt-1 text-xs leading-5 text-ink-faint">
          {{ draftScope ? '草稿暂存在此浏览器标签页，切换题型后可继续。' : '切换题型后仍可继续编辑本页草稿。' }}
        </p>
        <p v-if="micSupported && !useMock" class="mt-1 text-2xs leading-5 text-ink-faint">
          录音会上传转写，填入输入框后可修改。
        </p>
        <form class="mt-5 space-y-5" @submit.prevent="submitFramework">
          <WritingEditor
            v-for="(f, i) in workspace.task.framework"
            :key="`${mode}:${workspace.task.id}:plan:${i}`"
            v-model="workspace.inputs[i]"
            :label="planLabel(f.label, i)"
            :rows="3"
            :disabled="workspace.submitting || workspace.essaySubmitting"
            :target-key="`${mode}:${workspace.task.id}:${workspace.customVersion}:plan:${i}`"
            placeholder="先记下你的想法…"
          />
          <div class="flex flex-wrap items-center justify-between gap-3">
            <p class="text-xs leading-5 text-ink-soft">
              {{ planChanged ? '下方点评对应上次提交的框架。' : '写完所有部分后可以查看框架点评。' }}
            </p>
            <button
              type="submit"
              class="btn-ink w-full sm:ml-auto sm:w-auto"
              :disabled="workspace.submitting || workspace.essaySubmitting || !planComplete || (!!workspace.reviewedPlans && !planChanged)"
            >
              <Send class="h-4 w-4" aria-hidden="true" />
              {{ workspace.submitting ? 'AI 点评中…' : workspace.reviewedPlans ? (planChanged ? '点评修改后的框架' : '框架已提交') : '提交框架，查看点评' }}
            </button>
          </div>
        </form>
        <p v-if="workspace.submitError" role="alert" class="mt-3 text-sm text-danger">{{ workspace.submitError }}</p>

        <div v-if="useMock && workspace.reviewedPlans && !workspace.custom" class="mt-5 space-y-2.5 border-t border-line pt-5">
          <h3 class="text-sm font-medium text-ink">参考框架</h3>
          <p v-for="(f, i) in workspace.task.framework" :key="i" class="rounded-xl bg-english/[0.05] p-3.5 text-[15px] leading-7 text-ink-soft">
            <span class="font-medium text-english">{{ planLabel(f.label, i) }}</span> · {{ f.answer }}
          </p>
        </div>
        <div v-else-if="workspace.feedback" class="mt-5 space-y-3 border-t border-line pt-5">
          <div class="flex items-center gap-2">
            <span class="chip" :class="verdictCls(workspace.feedback.verdict)">{{ workspace.feedback.verdict }}</span>
            <h3 class="text-[15px] font-medium text-ink">框架整体结论</h3>
          </div>
          <div v-for="(s, i) in workspace.feedback.slots" :key="i" class="rounded-xl border border-line p-4">
            <div class="flex flex-wrap items-center gap-2">
              <span class="chip" :class="verdictCls(s.verdict)">{{ s.verdict }}</span>
              <p class="text-[15px] font-medium text-ink">{{ s.key }}</p>
            </div>
            <p class="mt-2 text-[15px] leading-7 text-ink-soft">{{ s.comment }}</p>
          </div>
          <div class="rounded-xl bg-ink/[0.03] p-4">
            <p class="text-xs font-medium text-ink-soft">整体建议</p>
            <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ workspace.feedback.overall }}</p>
          </div>
        </div>
      </div>

      <form class="card space-y-4 p-5 md:p-6" @submit.prevent="submitEssay">
        <div>
          <h2 class="font-display text-xl font-medium text-ink">第二步 · 写成全文</h2>
          <p class="mt-1 text-sm leading-6 text-ink-soft">
            {{ workspace.reviewedPlans ? (useMock ? '写完后可查看示例批改。' : '提交后可查看逐段批注和四维评分。') : '可先写正文，提交框架后再提交全文。' }}
          </p>
        </div>
        <WritingEditor
          v-model="workspace.essayText"
          label="习作全文"
          :rows="10"
          :disabled="workspace.essaySubmitting || workspace.submitting"
          :target-key="`${mode}:${workspace.task.id}:${workspace.customVersion}:essay`"
          placeholder="在此输入或导入你的习作全文…"
        />
        <div class="flex flex-wrap items-center justify-end gap-3">
          <button
            type="submit"
            class="btn-ink w-full sm:w-auto"
            :disabled="workspace.essaySubmitting || workspace.submitting || !workspace.reviewedPlans || !workspace.essayText.trim() || workspace.essayText.trim() === workspace.submittedEssay"
          >
            <Send class="h-4 w-4" aria-hidden="true" />
            {{ workspace.essaySubmitting ? 'AI 批改中…' : useMock ? '查看示例批改' : workspace.essayText.trim() === workspace.submittedEssay ? '习作已提交' : '提交习作，获取批改' }}
          </button>
        </div>
        <p v-if="workspace.essayError" role="alert" class="text-sm text-danger">{{ workspace.essayError }}</p>
      </form>
      <div v-if="workspace.essayResult" class="space-y-3">
        <p class="text-xs leading-5 text-ink-soft">
          {{ workspace.essayText.trim() !== workspace.submittedEssay ? '下方批改对应上次提交的习作。' : '' }} 已存入习作库。
          <RouterLink :to="{ path: base, query: { tab: 'library' } }" class="font-medium text-english underline underline-offset-2">查看习作库</RouterLink>
        </p>
        <EssayReview :review="workspace.essayResult.essay" accent="english" />
      </div>
      <div v-else-if="useMock && workspace.submittedEssay && workspace.task.review" class="space-y-3">
        <p class="text-xs text-ink-soft">示例批改来自演示习作，供你对照自己的稿子。</p>
        <EssayReview :review="workspace.task.review" accent="english" />
      </div>
    </div>
    </Transition>
  </div>
</template>
