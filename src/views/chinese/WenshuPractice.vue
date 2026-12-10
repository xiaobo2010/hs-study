<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteUpdate } from 'vue-router'
import { BookOpenText, ChevronLeft, ChevronRight, Eye, FileText, ListTree, PenLine } from '@lucide/vue'
import { fetchWritingPractice } from '@/api/writingPractice'
import { useAuthStore } from '@/stores/auth'
import type { EssayReviewData } from '@/mock/types'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { flushWenshuMe, setHandoff, takeHandoff, showToast, useWenshuMe } from './wenshuStore'
import { brief, count, typeName } from './wenshuEngine'
import { useWritingLeaveGuard } from './writingDraft'
import {
  adoptLegacyFlowDoc,
  createFlowDoc,
  emptyFlowReviewSession,
  FLOW_CLAIM_MAX,
  FLOW_OUTLINE_DRAFT_MAX,
  FLOW_STEPS,
  FLOW_TITLE_MAX,
  FLOW_TOPIC_MAX,
  flowFullText,
  flowDocHasContent,
  flowParasFromText,
  flowStepReady,
  flowWordCount,
  isFlowStep,
  normalizeFlowDoc,
  restoreFlowFromSaved,
  type FlowStep,
} from './compositionFlow'
import type { WenshuFlowDoc, WenshuFlowPara, WenshuFlowReviewSession, WenshuHandoff, WenshuQuestion } from './wenshuTypes'
import FlowTopicBanner from './FlowTopicBanner.vue'
import FlowOutlinePanel from './FlowOutlinePanel.vue'
import FlowWritePanel from './FlowWritePanel.vue'
import FlowFullTextPanel from './FlowFullTextPanel.vue'
import FlowReviewPanel from './FlowReviewPanel.vue'
import CompositionExitHeader from './CompositionExitHeader.vue'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import type { FeedbackState, MindmapDoc } from './outlineMindmap'
import { autofillFlowFromOutline } from './flowOutline'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { state: lib, ensure } = useWenshuLibrary()
const { state: meStatus, me, ensure: ensureMe, mutate, overwriteWithLocal, useRemoteDiscardLocal } = useWenshuMe()

const STEP_META: Record<FlowStep, { n: number; label: string; icon: typeof FileText }> = {
  topic: { n: 1, label: '审题', icon: FileText },
  outline: { n: 2, label: '提纲', icon: ListTree },
  write: { n: 3, label: '写作', icon: PenLine },
  fulltext: { n: 4, label: '全文预览', icon: Eye },
  review: { n: 5, label: '点评归档', icon: BookOpenText },
}

const reviewed = ref(false)
const archived = ref(false)
const restored = ref(false)
const exiting = ref(false)
const restoreBlocked = ref('')
const intakeError = ref('')
const resetEpoch = ref(0)
const reviewSessions = reactive<Record<string, WenshuFlowReviewSession<EssayReviewData>>>({})

let alive = true
let epoch = 0
let intakeRunning = false
const leaveConfirmed: { confirmed: boolean } = { confirmed: false }

function sessionFor(key: string): WenshuFlowReviewSession<EssayReviewData> {
  if (!reviewSessions[key]) reviewSessions[key] = emptyFlowReviewSession<EssayReviewData>()
  return reviewSessions[key]!
}

watch(() => auth.user?.id ?? '', () => {
  epoch += 1
  Object.keys(reviewSessions).forEach((key) => { delete reviewSessions[key] })
  reviewed.value = false
  archived.value = false
})

function intakeTicket(): number {
  return epoch
}

function intakeStale(ticket: number): boolean {
  return !alive || ticket !== epoch
}

function guardLeave(): boolean {
  if (meStatus.saving) return false
  if (leaveConfirmed.confirmed) {
    leaveConfirmed.confirmed = false
    return true
  }
  if (!meStatus.dirty) return true
  const ok = window.confirm('流程草稿还没同步到云端，确定离开吗？')
  if (ok) leaveConfirmed.confirmed = true
  return ok
}

useWritingLeaveGuard(() => meStatus.dirty, '流程草稿还没同步到云端，确定离开吗？', () => meStatus.saving, leaveConfirmed)
onBeforeRouteUpdate((to, from) => {
  const leaving = from.query.w === 'practice' && to.query.w !== 'practice'
  return leaving ? guardLeave() : true
})

async function exitFlow(): Promise<void> {
  if (exiting.value) return
  exiting.value = true
  let flushed = false
  try {
    flushed = await flushWenshuMe()
  } finally {
    exiting.value = false
  }
  if (!alive) return
  if (!flushed && (meStatus.dirty || meStatus.error || meStatus.conflict)) {
    const ok = window.confirm('同步没成功，流程草稿还没存到云端。确定离开？点「取消」留在本页继续改。')
    if (!ok) return
    leaveConfirmed.confirmed = true
  }
  void router.push('/chinese').catch(() => {
    leaveConfirmed.confirmed = false
  })
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  const target = event.target as HTMLElement | null
  if (target?.closest('[role="dialog"], input, textarea, select, [contenteditable="true"]')) return
  void exitFlow()
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  document.querySelector('[data-testid="composition-flow"]')?.scrollTo?.(0, 0)
})
onBeforeUnmount(() => {
  alive = false
  epoch += 1
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
})

const step = computed<FlowStep>(() => {
  const raw = route.query.step
  return isFlowStep(raw) ? raw : 'topic'
})

function setStep(next: FlowStep): void {
  if (step.value === next) return
  void router.replace({ query: { ...route.query, w: 'practice', step: next } })
}

const questions = computed<WenshuQuestion[]>(() => {
  const libQs = lib.data?.questions ?? []
  const adds = Object.values(me.questionEdits).filter((q) => q.mine)
  const merged = libQs.map((q) => {
    const edit = me.questionEdits[q.id]
    return edit ? { ...q, ...edit, edited: true } : q
  })
  return [...adds, ...merged]
})

const motherFilter = computed(() => me.practice.mother)

const qlist = computed(() => {
  const out = questions.value.filter((q) => !motherFilter.value || q.mother === motherFilter.value)
  return out.length ? out : questions.value
})

const customMode = computed(() => me.practice.questionId === '')
const currentQ = computed(() => questions.value.find((q) => q.id === me.practice.questionId) ?? null)
const flowKey = computed(() => me.practice.questionId || 'custom')

const emptyDoc = createFlowDoc('custom')
const flowDoc = computed<WenshuFlowDoc>(() => me.drafts.flowDocs[flowKey.value] ?? { ...emptyDoc, questionId: flowKey.value })

function patchFlow(fn: (doc: WenshuFlowDoc) => WenshuFlowDoc): void {
  const key = flowKey.value
  mutate((m) => {
    const cur = m.drafts.flowDocs[key] ?? createFlowDoc(key)
    const next = fn(cur)
    m.drafts.flowDocs[key] = { ...next, questionId: next.questionId || key }
  })
}

function ensureFlowDoc(key: string): void {
  if (me.drafts.flowDocs[key]) return
  const question = questions.value.find((q) => q.id === key)
  const blocks = me.drafts.practiceBlocks[key] ?? {}
  const claim = me.practice.claim && me.practice.questionId === key ? me.practice.claim : ''
  let doc = createFlowDoc(key)
  if (question) doc.topicText = question.material.slice(0, FLOW_TOPIC_MAX)
  doc = adoptLegacyFlowDoc(doc, { blocks, claim })
  mutate((m) => {
    if (!m.drafts.flowDocs[key]) m.drafts.flowDocs[key] = doc
  })
}

watch(flowKey, (key) => ensureFlowDoc(key))

const topicText = computed({
  get: () => flowDoc.value.topicText,
  set: (v: string) => patchFlow((d) => ({ ...d, topicText: v.slice(0, FLOW_TOPIC_MAX) })),
})
const claim = computed({
  get: () => flowDoc.value.claim,
  set: (v: string) => patchFlow((d) => ({ ...d, claim: v.slice(0, FLOW_CLAIM_MAX) })),
})
const outlineDoc = computed({
  get: () => flowDoc.value.outline,
  set: (v: MindmapDoc) => patchFlow((d) => ({ ...d, outline: v })),
})
const outlineDraft = computed({
  get: () => flowDoc.value.outlineDraft,
  set: (v: string) => patchFlow((d) => ({ ...d, outlineDraft: v.slice(0, FLOW_OUTLINE_DRAFT_MAX) })),
})
const outlineFeedback = computed({
  get: () => flowDoc.value.outlineFeedback,
  set: (v: FeedbackState | null) => patchFlow((d) => ({ ...d, outlineFeedback: v })),
})
const flowTitle = computed({
  get: () => flowDoc.value.title,
  set: (v: string) => patchFlow((d) => ({ ...d, title: v })),
})
const flowIntro = computed({
  get: () => flowDoc.value.intro,
  set: (v: string) => patchFlow((d) => ({ ...d, intro: v })),
})
const flowParas = computed({
  get: () => flowDoc.value.paras,
  set: (v: WenshuFlowPara[]) => patchFlow((d) => ({ ...d, paras: v })),
})
const flowOutro = computed({
  get: () => flowDoc.value.outro,
  set: (v: string) => patchFlow((d) => ({ ...d, outro: v })),
})

const wordCount = computed(() => flowWordCount(flowDoc.value))
const ready = computed(() => flowStepReady(flowDoc.value))
const stepIndex = computed(() => FLOW_STEPS.indexOf(step.value))
const prevStep = computed<FlowStep | null>(() => (stepIndex.value > 0 ? FLOW_STEPS[stepIndex.value - 1]! : null))
const nextStep = computed<FlowStep | null>(() => (stepIndex.value < FLOW_STEPS.length - 1 ? FLOW_STEPS[stepIndex.value + 1]! : null))
const animatedStep = ref<FlowStep | null>(null)
const stepMotionDirection = ref<'forward' | 'backward'>('forward')
let stepMotionEpoch = 0

watch(step, async (next, previous) => {
  const ticket = ++stepMotionEpoch
  stepMotionDirection.value = FLOW_STEPS.indexOf(next) >= FLOW_STEPS.indexOf(previous) ? 'forward' : 'backward'
  animatedStep.value = null
  await nextTick()
  if (ticket !== stepMotionEpoch) return
  animatedStep.value = next
})

function flowStepPanelClass(key: FlowStep): Record<string, boolean> {
  return {
    'flow-step-panel': true,
    'flow-step-panel--enter': animatedStep.value === key,
    'flow-step-panel--forward': animatedStep.value === key && stepMotionDirection.value === 'forward',
    'flow-step-panel--backward': animatedStep.value === key && stepMotionDirection.value === 'backward',
  }
}
const linkedCard = computed(() => {
  const id = me.practice.cardId
  return id ? (lib.data?.cards ?? []).find((card) => card.id === id) ?? null : null
})
const restoreFallbackHref = computed(() => {
  const raw = route.query.practice
  const id = typeof raw === 'string' ? raw.trim() : ''
  return id ? `/chinese/practices?edit=${encodeURIComponent(id)}` : '/chinese/practices'
})

watch([step, flowKey, restored], () => {
  if (!restored.value || step.value !== 'write') return
  const result = autofillFlowFromOutline(flowDoc.value)
  if (!result.filled) return
  patchFlow(() => result.doc)
  const skipped = result.skipped.length ? `；${result.skipped.length} 条因主体段已满没带入，未覆盖原文` : ''
  showToast(`已按提纲补全 ${result.filled} 处空白，原有正文未动${skipped}`)
})

const relatedEssays = computed(() => {
  const pool = [...(me.myEssays ?? []), ...(lib.data?.essays ?? [])]
  const q = currentQ.value
  if (!q) return pool.filter((e) => e.mine).slice(0, 4)
  const exact = pool.filter((e) => e.questionId === q.id)
  if (exact.length) return exact.slice(0, 4)
  return pool.filter((e) => (e.themes || []).some((t) => (q.keywords || []).includes(t))).slice(0, 3)
})

function questionDone(q: WenshuQuestion): boolean {
  const doc = me.drafts.flowDocs[q.id]
  if (doc && (flowFullText(doc).trim() || doc.outline.root.children.length)) return true
  const blocks = me.drafts.practiceBlocks[q.id] ?? {}
  return Object.values(blocks).some((v) => (v || '').trim().length > 6)
}

function selectQuestion(q: WenshuQuestion | null): void {
  mutate((m) => {
    m.practice.questionId = q?.id ?? ''
    m.practice.mother = q?.mother || motherFilter.value
    m.practice.cardId = ''
  })
  ensureFlowDoc(q?.id ?? 'custom')
  reviewed.value = false
  archived.value = false
}

function useCustomTopic(): void {
  selectQuestion(null)
}

function resetCurrent(): void {
  if (!window.confirm('清空这题的流程草稿（题面、提纲、正文）？此操作不可恢复。')) return
  const key = flowKey.value
  mutate((m) => {
    delete m.drafts.flowDocs[key]
    delete m.drafts.practiceBlocks[key]
    m.practice.claim = ''
    m.practice.cardId = ''
  })
  ensureFlowDoc(key)
  resetEpoch.value += 1
  reviewed.value = false
  archived.value = false
  showToast('本题流程草稿已清空')
}

function stepDone(key: FlowStep): boolean {
  if (key === 'review') return reviewed.value || archived.value
  return ready.value[key]
}

function matchQuestionByMaterial(text: string): WenshuQuestion | null {
  const t = text.trim()
  if (!t) return null
  return questions.value.find((q) => q.material.trim() === t) ?? null
}

function scopeLabel(matched: WenshuQuestion | null): string {
  return matched ? `${matched.year} ${matched.region}` : '自拟题目'
}

function applyCardQuery(): void {
  const raw = route.query.card
  if (typeof raw !== 'string' || !raw.trim()) return
  const card = (lib.data?.cards ?? []).find((item) => item.id === raw.trim())
  if (!card || me.practice.cardId === card.id) return
  mutate((m) => { m.practice.cardId = card.id })
}

function applyHandoff(handoff: WenshuHandoff): void {
  const matched = matchQuestionByMaterial(handoff.topicText ?? '')
  const key = matched?.id ?? 'custom'
  const built = flowParasFromText(handoff.text)
  if (built.rejected) {
    setHandoff(handoff)
    showToast('送评正文超出单段上限，未带入；内容原样保留，可到写作步手动粘贴或精简后再送')
    return
  }
  const target = me.drafts.flowDocs[key] ?? null
  const replacing = target ? flowDocHasContent(target) : false
  if (replacing && !window.confirm(`带入送评正文会完整替换「${scopeLabel(matched)}」的流程草稿（题面、标题、提纲、正文）。\n\n确定替换？点「取消」保留当前草稿，送评内容原样退回、不会丢。`)) {
    setHandoff(handoff)
    showToast('未带入送评正文：当前草稿保留，送评内容原样退回')
    return
  }
  mutate((m) => {
    m.practice.questionId = matched?.id ?? ''
    m.practice.mother = matched?.mother || m.practice.mother
    m.practice.cardId = ''
  })
  const doc = createFlowDoc(key)
  doc.topicText = (handoff.topicText ?? '').slice(0, FLOW_TOPIC_MAX)
  doc.title = (handoff.title ?? '').slice(0, FLOW_TITLE_MAX)
  doc.paras = built.paras
  mutate((m) => {
    m.drafts.flowDocs[key] = normalizeFlowDoc(doc, key)
  })
  setStep(handoff.target === 'essay' ? 'review' : 'write')
  reviewed.value = false
  archived.value = false
  showToast(`${built.merged ? '送评正文超过 12 段，尾部已并入最后一段；' : ''}已带入${handoff.target === 'essay' ? '待评析' : '练习'}正文，草稿已保留`)
}

async function restorePractice(id: string): Promise<void> {
  const ticket = intakeTicket()
  try {
    const record = await fetchWritingPractice(id)
    if (intakeStale(ticket)) return
    const metadata = (record.metadata ?? {}) as Record<string, unknown>
    const flowMeta = metadata.flow && typeof metadata.flow === 'object' ? metadata.flow as Record<string, unknown> : null
    const flowQuestionId = flowMeta && typeof flowMeta.questionId === 'string' ? flowMeta.questionId : ''
    const sourceId = typeof metadata.sourceId === 'string' ? metadata.sourceId : ''
    const flowTopicText = flowMeta && typeof flowMeta.topicText === 'string' ? flowMeta.topicText : ''
    const topicHint = typeof metadata.topicText === 'string' && metadata.topicText ? metadata.topicText : flowTopicText
    const matched = questions.value.find((q) => q.id === (flowQuestionId || sourceId))
      ?? matchQuestionByMaterial(topicHint)
    const key = matched?.id ?? 'custom'
    const outcome = restoreFlowFromSaved(record, key)
    if (!outcome) {
      showToast('这份历史保存打不开，先新建写着')
      return
    }
    if (outcome.status === 'too_long') {
      restoreBlocked.value = outcome.scope === 'outline'
        ? '这份历史提纲超出流程草稿容量（节点数/单句长度上限），恢复已放弃：绝不截断装入。历史原文完整保留在存档里、没有被改动，要继续编辑请到个人编辑器。'
        : '这份历史正文超出流程草稿容量（段数并段后仍超单段上限），恢复已放弃：绝不截断装入。历史原文完整保留在存档里、没有被改动，要继续编辑请到个人编辑器。'
      showToast('恢复已放弃：历史原文完整保留，可去个人编辑器继续')
      return
    }
    restoreBlocked.value = ''
    const target = me.drafts.flowDocs[key] ?? null
    const replacing = target ? flowDocHasContent(target) : false
    if (replacing
      && !window.confirm(`打开这份历史保存会完整替换「${scopeLabel(matched)}」的流程草稿（题面、立意、提纲、正文）。\n\n这题没归档的草稿会被覆盖。确定替换？点「取消」保留这题草稿、不打开这份历史。`)) {
      showToast('已保留当前草稿')
      return
    }
    mutate((m) => {
      m.practice.questionId = matched?.id ?? ''
      m.practice.mother = matched?.mother || m.practice.mother
      m.practice.cardId = ''
    })
    ensureFlowDoc(key)
    const restoredDoc = normalizeFlowDoc({ ...outcome.doc, questionId: key }, key)
    patchFlow(() => restoredDoc)
    if (outcome.bodySynced) {
      showToast('这份存档的正文后来被改过：已按最新保存的正文重新装入，开头/结尾分段请再看一眼')
    } else {
      showToast('已打开历史保存，继续改就行')
    }
    if (!isFlowStep(route.query.step)) setStep(record.kind === 'outline' ? 'outline' : 'write')
  } catch {
    if (intakeStale(ticket)) return
    showToast('这份历史保存打不开，先新建写着')
  }
}

watch(() => route.query.question, (id) => {
  if (typeof id !== 'string' || !id) return
  const q = questions.value.find((x) => x.id === id)
  if (q && me.practice.questionId !== q.id) selectQuestion(q)
})

async function runIntake(): Promise<void> {
  if (intakeRunning) return
  intakeRunning = true
  try {
    try {
      await auth.loadSession()
    } catch {
      if (!alive) return
      intakeError.value = '登录状态加载失败，历史恢复与题库归属先暂停（草稿区仍可看）。点「重试」再拉一次登录态。'
      return
    }
    if (!alive) return
    intakeError.value = ''
    const ticket = intakeTicket()
    await Promise.all([ensure(), ensureMe()])
    if (intakeStale(ticket)) return
    ensureFlowDoc(flowKey.value)
    const qid = route.query.question
    const fromQuery = typeof qid === 'string' && qid ? questions.value.find((x) => x.id === qid) ?? null : null
    if (fromQuery) {
      if (me.practice.questionId !== fromQuery.id) selectQuestion(fromQuery)
    } else if (!me.practice.questionId && !flowDoc.value.topicText.trim() && qlist.value.length) {
      selectQuestion(qlist.value[0] ?? null)
    }
    const handoff = takeHandoff('essay') ?? takeHandoff('practice')
    if (handoff) applyHandoff(handoff)
    if (intakeStale(ticket)) return
    const practiceId = route.query.practice
    if (typeof practiceId === 'string' && practiceId.trim()) await restorePractice(practiceId.trim())
    if (intakeStale(ticket)) return
    applyCardQuery()
    restored.value = true
  } catch {
    if (alive) intakeError.value = '流程初始化出错，历史恢复先暂停。点「重试」再试一次。'
  } finally {
    intakeRunning = false
  }
}

onMounted(() => {
  void runIntake()
})
</script>

<template>
  <div class="min-w-0" data-testid="composition-flow" aria-label="作文全流程工作台">
    <CompositionExitHeader title="作文修改 · 全流程" :busy="exiting" :exit="exitFlow">
      <span v-if="currentQ" class="chip border border-chinese/25 text-chinese">{{ currentQ.year }} · {{ currentQ.region }}</span>
      <span v-else class="chip border border-line text-ink-soft">自拟题目</span>
      <nav class="flow-step-nav order-3 w-full sm:order-none sm:ml-4 sm:w-auto" aria-label="写作流程步骤">
        <div class="flow-step-track">
          <button
            v-for="key in FLOW_STEPS"
            :key="key"
            type="button"
            class="flow-step-node"
            :class="step === key ? 'flow-step-node--current' : stepDone(key) ? 'flow-step-node--done' : 'flow-step-node--pending'"
            :aria-current="step === key ? 'step' : undefined"
            @click="setStep(key)"
          >
            <span class="flow-step-node-index" aria-hidden="true">{{ STEP_META[key].n }}</span>
            <span class="flow-step-node-label">{{ STEP_META[key].label }}</span>
          </button>
        </div>
      </nav>
      <template #actions>
        <span class="text-xs tabular-nums text-ink-faint">{{ wordCount }} 字</span>
        <span v-if="meStatus.saving" class="chip bg-ink/[0.06] text-ink-soft">草稿存档中</span>
        <span v-else-if="meStatus.error" class="chip bg-danger/10 text-danger">云端保存失败</span>
        <span v-else-if="meStatus.conflict" class="chip bg-warn/10 text-warn">保存冲突</span>
        <span v-else-if="meStatus.dirty" class="chip bg-warn/10 text-warn">草稿待存</span>
        <span v-else-if="meStatus.loaded" class="chip bg-ink/[0.06] text-ink-faint">草稿已同步</span>
      </template>
    </CompositionExitHeader>

    <div class="mx-auto max-w-6xl space-y-4 py-4 sm:py-6">
      <p v-if="meStatus.conflict" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
        本地编辑未丢；先选保留哪边：
        <span class="mt-2 flex flex-wrap gap-2">
          <button type="button" class="btn-ink h-8" @click="overwriteWithLocal">以本地为准覆盖远端</button>
          <button type="button" class="btn-ghost h-8" @click="useRemoteDiscardLocal">放弃本地改用远端</button>
          <button type="button" class="btn-ghost h-8" :disabled="meStatus.saving" @click="flushWenshuMe">重试同步</button>
        </span>
      </p>
      <p v-else-if="meStatus.error && meStatus.loaded" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
        云端保存失败，本地仍在：{{ meStatus.error }}。
        <button type="button" class="ml-1 rounded-sm underline" :disabled="meStatus.saving" @click="flushWenshuMe">重试同步</button>
      </p>

      <p v-if="intakeError" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
        {{ intakeError }}
        <button type="button" class="ml-2 rounded-sm underline" @click="runIntake">重试</button>
      </p>

      <p v-if="restoreBlocked" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
        {{ restoreBlocked }}
        <RouterLink :to="restoreFallbackHref" class="ml-1 underline">去已保存练习</RouterLink>
        <button type="button" class="ml-2 rounded-sm underline" @click="restoreBlocked = ''">知道了</button>
      </p>

      <p v-if="lib.error && !lib.loaded" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
        题库加载失败：{{ lib.error }}
        <button type="button" class="ml-1 rounded-sm underline" @click="ensure">重试</button>
      </p>

      <ChineseOvenLoader v-if="!restored && !intakeError" />

      <section v-show="step === 'topic'" :class="flowStepPanelClass('topic')" aria-label="一、审题">
        <div class="grid items-start gap-4 xl:grid-cols-[15rem_minmax(0,1fr)]">
          <aside class="card min-w-0 p-3 xl:sticky xl:top-20" aria-label="题目列表">
            <div class="flex flex-wrap items-center gap-1.5 px-1 pb-2">
              <span class="text-xs font-medium tracking-[0.12em] text-ink-faint">练习主题</span>
              <button
                type="button"
                class="chip border"
                :class="!motherFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
                @click="mutate((m) => { m.practice.mother = '' })"
              >全部</button>
              <button
                v-for="mo in lib.data?.mothers ?? []"
                :key="mo.id"
                type="button"
                class="chip border"
                :class="motherFilter === mo.id ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
                :title="mo.desc"
                @click="mutate((m) => { m.practice.mother = mo.id })"
              >{{ mo.name }}</button>
            </div>
            <div class="max-h-[24rem] space-y-1 overflow-y-auto">
              <button
                v-for="q in qlist"
                :key="q.id"
                type="button"
                class="flex w-full flex-col rounded-lg px-3 py-2.5 text-left"
                :class="currentQ && currentQ.id === q.id ? 'bg-chinese/[0.06]' : 'hover:bg-ink/[0.04]'"
                @click="selectQuestion(q)"
              >
                <span class="text-xs tabular-nums text-ink-faint">{{ q.year }}</span>
                <b class="break-words text-sm font-medium text-ink">{{ q.region }}</b>
                <span class="mt-0.5 break-words text-xs leading-5 text-ink-faint">{{ (q.keywords || []).slice(0, 3).join(' · ') }}</span>
                <span v-if="questionDone(q)" class="mt-1 self-start rounded-sm bg-success/10 px-1.5 py-0.5 text-xs text-success">已写</span>
              </button>
              <ChineseOvenLoader v-if="!qlist.length && lib.loading" compact />
              <p v-else-if="!qlist.length" class="rounded-xl border border-dashed border-line px-3 py-5 text-center text-xs leading-5 text-ink-faint">
                题库还没有题目，可以自拟题目直接写。
              </p>
            </div>
            <button type="button" class="btn-ghost mt-2 h-9 w-full" @click="useCustomTopic">自拟题目</button>
            <button v-if="!questions.length" type="button" class="btn-ink mt-2 h-9 w-full" @click="goW(router, 'questions')">去真题题库</button>
          </aside>

          <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6" aria-label="审题">
            <div class="flex flex-wrap items-center gap-1.5">
              <h2 class="font-display text-xl font-medium text-ink">一、审题</h2>
              <span v-if="currentQ" class="chip border border-chinese/25 text-chinese">{{ currentQ.mother || '题目' }}</span>
              <span v-if="currentQ" class="chip border border-line text-ink-soft">{{ currentQ.type }}</span>
              <span v-if="linkedCard" class="chip border border-chinese/25 text-chinese">素材卡 · {{ linkedCard.title }}</span>
              <span v-if="currentQ" class="ml-auto text-xs text-ink-faint">{{ (currentQ.keywords || []).join(' / ') }}</span>
            </div>
            <p class="text-xs leading-6 text-ink-faint">题面可改；立意写一句判断</p>

            <div>
              <label for="flow-topic" class="label">题面（可改，AI 会按它出提纲和评析）</label>
              <textarea
                id="flow-topic"
                v-model="topicText"
                rows="6"
                class="input block resize-y !text-base"
                placeholder="粘贴或拍照识别完整题目"
                :disabled="!restored"
              />
            </div>

            <div v-if="currentQ && (currentQ.angles || []).length">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">可写角度</p>
              <ol class="mt-1.5 list-decimal space-y-1 pl-5">
                <li v-for="a in currentQ.angles" :key="a" class="break-words text-sm leading-7 text-ink-soft">{{ a }}</li>
              </ol>
            </div>
            <p v-if="currentQ && currentQ.tips" class="break-words rounded-xl bg-warn/[0.05] px-3.5 py-2.5 text-sm leading-6 text-warn">审题要点：{{ currentQ.tips }}</p>
            <p v-if="currentQ" class="break-words text-xs leading-6 text-ink-faint">{{ brief(currentQ.material, 80) }}…（{{ typeName(currentQ.type) }} · {{ count(currentQ.material) }} 字）</p>

            <div>
              <label for="flow-claim" class="label">立意（一句中心判断，可空）</label>
              <textarea
                id="flow-claim"
                v-model="claim"
                rows="2"
                class="input block resize-y !text-base"
                placeholder="例：科技先兜住生存的底线，才托得起精神的诗意。"
              />
            </div>

            <div class="flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <button type="button" class="btn-ghost h-9 text-danger" @click="resetCurrent">清空本题流程草稿</button>
              <button type="button" class="btn-ink ml-auto h-10" @click="setStep('outline')">下一步：列提纲 <ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
            </div>
          </section>
        </div>
      </section>

      <section v-show="step === 'outline'" :class="[flowStepPanelClass('outline'), 'space-y-4']" aria-label="二、列提纲">
        <FlowTopicBanner
          :key="`${flowKey}-${step}`"
          :topic-text="topicText"
          :claim="claim"
          :meta="currentQ ? `${currentQ.year} · ${currentQ.region}` : '自拟题目'"
          step-label="提纲"
        />
        <FlowOutlinePanel
          :key="flowKey"
          v-model:doc="outlineDoc"
          v-model:draft="outlineDraft"
          v-model:feedback="outlineFeedback"
          :topic-text="topicText"
          :claim="claim"
          :question-id="flowKey"
          :disabled="!restored"
        />
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ghost h-10" @click="setStep('topic')"><ChevronLeft class="h-4 w-4" aria-hidden="true" />上一步：审题</button>
          <button type="button" class="btn-ink ml-auto h-10" @click="setStep('write')">下一步：写作 <ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
        </div>
      </section>

      <section v-show="step === 'write'" :class="[flowStepPanelClass('write'), 'space-y-4']" aria-label="三、写作">
        <h2 class="sr-only">三、写作</h2>
        <FlowTopicBanner
          :key="`${flowKey}-${step}`"
          :topic-text="topicText"
          :claim="claim"
          :meta="currentQ ? `${currentQ.year} · ${currentQ.region}` : '自拟题目'"
          step-label="写作"
        />
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ghost h-10" @click="setStep('outline')"><ChevronLeft class="h-4 w-4" aria-hidden="true" />上一步：提纲</button>
          <button type="button" class="btn-ink ml-auto h-10" @click="setStep('fulltext')">下一步：全文预览 <ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
        </div>
        <FlowWritePanel
          :key="`${auth.user?.id ?? 'anon'}::${flowKey}::${resetEpoch}`"
          v-model:title="flowTitle"
          v-model:intro="flowIntro"
          v-model:paras="flowParas"
          v-model:outro="flowOutro"
          :topic-text="topicText"
          :claim="claim"
          :question-id="flowKey"
        />
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ghost h-10" @click="setStep('outline')"><ChevronLeft class="h-4 w-4" aria-hidden="true" />上一步：提纲</button>
          <button type="button" class="btn-ink ml-auto h-10" @click="setStep('fulltext')">下一步：全文预览 <ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
        </div>
      </section>

      <section v-show="step === 'fulltext'" :class="[flowStepPanelClass('fulltext'), 'space-y-4']" aria-label="四、全文预览">
        <FlowTopicBanner
          :key="`${flowKey}-${step}`"
          :topic-text="topicText"
          :claim="claim"
          :meta="currentQ ? `${currentQ.year} · ${currentQ.region}` : '自拟题目'"
          step-label="全文预览"
        />
        <FlowFullTextPanel :doc="flowDoc" @edit="setStep('write')" />
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ghost h-10" @click="setStep('write')"><ChevronLeft class="h-4 w-4" aria-hidden="true" />上一步：写作</button>
          <button type="button" class="btn-ink ml-auto h-10" @click="setStep('review')">下一步：点评归档 <ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
        </div>
      </section>

      <section v-show="step === 'review'" :class="[flowStepPanelClass('review'), 'space-y-4']" aria-label="五、AI 点评与润色、保存归档">
        <h2 class="sr-only">五、AI 点评与润色、保存归档</h2>
        <FlowTopicBanner
          :key="`${flowKey}-${step}`"
          :topic-text="topicText"
          :claim="claim"
          :meta="currentQ ? `${currentQ.year} · ${currentQ.region}` : '自拟题目'"
          step-label="点评归档"
        />
        <FlowReviewPanel
          :doc="flowDoc"
          :session="sessionFor(flowKey)"
          :essays="relatedEssays"
          @reviewed="(ok) => { if (ok) reviewed = true }"
          @archived="(ok) => { if (ok) archived = true }"
        />
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ghost h-10" @click="setStep('fulltext')"><ChevronLeft class="h-4 w-4" aria-hidden="true" />上一步：全文预览</button>
          <button type="button" class="btn-ghost ml-auto h-10" @click="goW(router, 'essays')"><BookOpenText class="h-4 w-4" aria-hidden="true" />去范文库</button>
        </div>
      </section>
    </div>
  </div>
</template>
