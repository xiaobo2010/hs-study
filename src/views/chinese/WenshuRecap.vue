<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  BookMarked,
  Bot,
  Copy,
  Layers,
  Network,
  PenLine,
  Quote as QuoteIcon,
  ScanLine,
  Sparkles,
  Undo2,
} from '@lucide/vue'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { coachDraft } from '@/components/coach/drafts'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import OcrInput from './ChineseOcrInput.vue'
import { createWritingMaterial, fetchFrameworkFeedback } from '@/api/chinese'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import { classifyTheme, count, extractQuotes, findMaterials, parseEssay, typeName } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import {
  buildRecapReference,
  composeRecapPrompt,
  parseRecapReply,
  shouldPrefillReviewDraft,
  stableReviewKey,
} from './wenshuAi'
import { goW } from './wenshuNav'
import { copyText, setHandoff, showToast, takeHandoff, useWenshuMe } from './wenshuStore'
import { appendRecognizedText, writingErrorText } from './writingDraft'
import { adoptRecapText, mergeRecapText, RECAP_TEXT_MAX, setRecapText } from './recapDraft'
import {
  findRecapTask,
  recapEntryHref,
  recapTaskFromQuery,
  recapTaskHref,
  RECAP_TASKS,
  type RecapTaskIcon,
  type RecapTaskKey,
} from './recapTasks'
import {
  countNodes,
  createDoc,
  docToFrameworkInput,
  feedbackFromApi,
  makeBindings,
  matchFeedback,
  outlineToDoc,
  snapshotOf,
  TONE_CHIP_CLASS,
  tonesOf,
  verdictTone,
  type FeedbackState,
  type MindmapDoc,
} from './outlineMindmap'
import type { WenshuMyPassage } from './wenshuTypes'
import MaterialMatches from './MaterialMatches.vue'
import OutlineMindmap from './OutlineMindmap.vue'
import OutlineTreeEditor from './OutlineTreeEditor.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const coach = useCoachStore()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

const SAMPLE_TEXT = '随着社会的发展，人们越来越重视传统文化。我觉得传统文化非常的重要，它是我们民族的根。然后我们可以看到，现在很多年轻人开始穿汉服，这说明传统文化正在复兴。就拿故宫来说，它有很多文物，这些文物很多都很有价值，特别值得我们去了解和学习。我认为，我们应该多去博物馆，这样才能更好地传承文化。综上所述，传统文化的传承需要我们每个人的努力。'
const RECAP_REQUEST = '请按格式做一次写作复盘：先拆结构导图，再给语言诊断，最后给修改稿。'

const from = ref('')
const topicText = ref('')
const adoptedPrev = ref('')
const sessionKey = ref('')
const prefillKey = ref('')
const aiHint = ref('')

const activeTaskKey = computed<RecapTaskKey | null>(() => recapTaskFromQuery(route.query))
const activeTask = computed(() => (activeTaskKey.value ? findRecapTask(activeTaskKey.value) : null))
const isRecapHome = computed(() => activeTaskKey.value === null)

const TASK_ICONS: Record<RecapTaskIcon, typeof Sparkles> = {
  sparkles: Sparkles,
  scan: ScanLine,
  blocks: Network,
  library: Layers,
  bookmark: BookMarked,
}

const text = computed({
  get: () => me.drafts.rewrite,
  set: (v: string) => {
    const next = setRecapText(v)
    if (next.truncated) showToast(`超过单份草稿 ${RECAP_TEXT_MAX} 字上限，超出的部分没有保存；请先精简再继续`)
    mutate((m) => {
      m.drafts.rewrite = next.text
    })
  },
})

const legacyParseDraft = computed(() => {
  const legacy = (me.drafts.parse || '').trim()
  return legacy && legacy !== text.value.trim() ? legacy : ''
})

function mergeLegacyParse(): void {
  const legacy = legacyParseDraft.value
  if (!legacy) return
  const merged = mergeRecapText(text.value, legacy)
  if (!merged.ok) {
    showToast(merged.reason)
    return
  }
  text.value = merged.text
  showToast('已并入旧「结构分析」草稿')
}

const cards = computed(() => [...(lib.data?.cards ?? []), ...(me.myCards ?? [])])

const parsed = computed(() => parseEssay(text.value, cards.value))
const themes = computed(() => classifyTheme(text.value))
const quotes = computed(() => extractQuotes(text.value))
const materialHits = computed(() => findMaterials(text.value, cards.value))
const matchSegments = computed(() => (parsed.value?.paras ?? []).map((p, i) => ({ label: `第 ${i + 1} 段`, text: p })))

const recapReference = computed(() =>
  buildRecapReference({
    quotes: quotes.value,
    materials: materialHits.value.map(({ name, word, type }) => ({ name, word, type })),
  }))

const owner = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
const panelKey = computed(() => `${owner.value}|${sessionKey.value || 'recap'}`)
const context = computed<CoachContext>(() => ({
  subject: 'chinese',
  title: '写作复盘',
  source: `wenshu:recap:${sessionKey.value || 'pending'}`,
}))

const sentBody = ref('')
const fullReply = ref('')
const language = ref<string[]>([])
const draftText = ref('')
const revisionConfidence = ref<'marker' | 'fence' | 'none'>('none')
const structureDoc = ref<MindmapDoc>(createDoc())
const structureFeedback = ref<FeedbackState | null>(null)
const structureError = ref('')
const selectedId = ref<string | null>(null)
const feedbackPending = ref(false)
const feedbackError = ref('')
const feedbackDrifted = ref(false)
const resultStale = computed(() => Boolean(sentBody.value) && sentBody.value !== text.value.trim())
const canReplace = computed(() => revisionConfidence.value !== 'none' && draftText.value.trim())

const confidenceLabel = computed(() => {
  if (revisionConfidence.value === 'marker') return '已识别独立修改稿'
  if (revisionConfidence.value === 'fence') return '已识别代码块修改稿'
  return '未识别修改稿'
})

const frameworkInput = computed(() => docToFrameworkInput(structureDoc.value))
const feedbackMatch = computed(() =>
  structureFeedback.value ? matchFeedback(structureDoc.value, structureFeedback.value) : { matched: {}, unmatched: [] })
const tones = computed(() => tonesOf(feedbackMatch.value.matched))
const matchedCount = computed(() => Object.keys(feedbackMatch.value.matched).length)

const draftWords = computed(() => count(text.value))
const hasReviewResult = computed(() => Boolean(fullReply.value || sentBody.value))
const structureNodeCount = computed(() => countNodes(structureDoc.value))

function taskStatus(key: RecapTaskKey): string {
  if (key === 'review') return draftWords.value ? `${draftWords.value} 字` : '未开始'
  if (key === 'language') return language.value.length ? `${language.value.length} 条诊断` : hasReviewResult.value ? '待识别修改稿' : '待生成'
  if (key === 'structure') return structureFeedback.value ? '已点评' : frameworkInput.value.points.length ? `${structureNodeCount.value} 个节点` : '待生成'
  if (key === 'materials') return materialHits.value.length ? `${materialHits.value.length} 个匹配` : '待核对'
  if (quotes.value.length) return `${quotes.value.length} 句可摘`
  return parsed.value ? `${parsed.value.words} 字可入库` : '待整理'
}

function openRecapTask(key: RecapTaskKey): void {
  void router.push(recapTaskHref(key, route.query))
}

function openReviewForSource(hasHandoff: boolean): void {
  if (activeTaskKey.value) return
  if (!hasHandoff && !from.value) return
  void router.replace(recapTaskHref('review', route.query))
}

function cancelSource(): void {
  from.value = ''
  topicText.value = ''
  if (route.query.from === undefined) return
  const { from: _drop, ...rest } = route.query
  void router.replace({ path: route.path, query: rest })
}

const titleEdit = ref('')
const examEdit = ref('我的练习')
const themesEdit = ref('')

interface PendingSend {
  key: string
  user: string
  body: string
  conversationId: string | null
  beforeIds: Set<string>
}
const pending = ref<PendingSend | null>(null)
let disposed = false
let alive = true
let epoch = 0

function invalidateAsync(): void {
  epoch += 1
  feedbackPending.value = false
  pending.value = null
}

function structureSignature(): string {
  return snapshotOf({ doc: structureDoc.value, draft: '', materialIds: [], topicText: topicText.value })
}

function clearResults(): void {
  invalidateAsync()
  sentBody.value = ''
  fullReply.value = ''
  language.value = []
  draftText.value = ''
  revisionConfidence.value = 'none'
  structureDoc.value = createDoc()
  structureFeedback.value = null
  structureError.value = ''
  selectedId.value = null
  feedbackError.value = ''
  feedbackDrifted.value = false
  adoptedPrev.value = ''
}

function resetSession(): void {
  sessionKey.value = stableReviewKey(`recap:${from.value}`, text.value)
  clearResults()
  prefillKey.value = ''
}

const activeContextReady = computed(() => {
  const conv = coach.activeConversation
  if (!conv || !conv.context) return false
  return (conv.context.source ?? '') === (context.value.source ?? '') && conv.context.title === context.value.title
})

function prepareRecap(): void {
  if (count(text.value) < 4) {
    showToast('先写几句再复盘')
    return
  }
  const conv = coach.activeConversation
  const draft = coach.activeId ? coachDraft(coach, coach.activeId) : null
  if (!conv || !draft) {
    aiHint.value = '会话还没就绪，稍等一下再试，没有发出任何请求'
    return
  }
  if (!draft.text.trim() || !draft.text.includes('写作复盘')) draft.text = RECAP_REQUEST
  aiHint.value = '复盘请求已填好，点发送才会请求 AI，不点不消耗。'
}

function beforeSend(hint: string): string | false {
  if (disposed) return false
  if (!activeContextReady.value) {
    aiHint.value = '会话还没就绪，未发出，草稿已保留'
    return false
  }
  const body = text.value.trim()
  if (!body) {
    aiHint.value = '原文为空，先写一点'
    return false
  }
  if (count(body) < 4) {
    aiHint.value = '先写几句再复盘'
    return false
  }
  const supplement = [topicText.value.trim() ? `题目：${topicText.value.trim()}` : '', hint].filter(Boolean).join('\n')
  const plan = composeRecapPrompt(supplement, body, recapReference.value)
  if (plan.needsConfirm) {
    aiHint.value = `原文超出复盘发送预算（预算含结构格式指令与原文，共 ${plan.limit} 字），这条没发出；原文和草稿完整保留，请精简后再发。`
    return false
  }
  if (plan.prompt.length > plan.limit) {
    aiHint.value = '超预算未发出；原文和草稿完整保留，请精简后再发。'
    return false
  }
  aiHint.value = plan.referenceTruncated ? '机器参考已截短，原文完整；预算含原文与结构格式指令。' : ''
  const conv = coach.activeConversation
  const conversationId = conv?.id ?? null
  if (!conversationId) {
    aiHint.value = '会话还没就绪，未发出，草稿已保留'
    return false
  }
  pending.value = {
    key: panelKey.value,
    user: owner.value,
    body,
    conversationId,
    beforeIds: new Set((conv?.messages ?? []).filter((m) => m.role === 'assistant').map((m) => m.id)),
  }
  return plan.prompt
}

function stage(full: string, body: string): void {
  invalidateAsync()
  const result = parseRecapReply(full)
  fullReply.value = result.revision.full
  language.value = result.language
  draftText.value = result.revision.draft
  revisionConfidence.value = result.revision.confidence
  sentBody.value = body
  structureError.value = ''
  structureFeedback.value = null
  feedbackError.value = ''
  feedbackDrifted.value = false
  if (result.outline) {
    structureDoc.value = outlineToDoc(result.outline)
    selectedId.value = structureDoc.value.root.id
  } else {
    structureDoc.value = createDoc()
    structureError.value = '这条回复里没解析出结构导图：可看「AI 完整回复」核对，或重新复盘一次。'
  }
  if (result.language.length) aiHint.value = ''
  else aiHint.value = '这条回复里没解析出语言诊断：可看「AI 完整回复」核对，或重新复盘一次。'
}

function tryStage(full: string): void {
  if (disposed || !full.trim()) return
  const activePending = pending.value
  if (activePending && (activePending.key !== panelKey.value || activePending.user !== owner.value)) return
  stage(full, activePending?.body ?? text.value.trim())
  pending.value = null
}

function onSuggest(full: string): void {
  if (disposed || !full.trim()) return
  const conv = coach.activeConversation
  if (!conv || !conv.context || (conv.context.source ?? '') !== (context.value.source ?? '')) {
    aiHint.value = '这条回复不属于当前复盘目标，没有暂存'
    return
  }
  tryStage(full)
}

function onSent(ok: boolean): void {
  if (!ok) {
    aiHint.value = '发送失败，草稿已保留'
    pending.value = null
    return
  }
  if (pending.value && !pending.value.conversationId) {
    pending.value.conversationId = coach.activeConversation?.id ?? null
  }
}

const latestAssistant = computed(() => {
  const conv = coach.activeConversation
  if (!conv) return null
  const list = conv.messages.filter((m) => m.role === 'assistant')
  const message = list[list.length - 1]
  if (!message) return null
  return { conversationId: conv.id, id: message.id, status: message.status, content: message.content }
})

watch(latestAssistant, (message) => {
  if (disposed || !message) return
  const activePending = pending.value
  if (!activePending) return
  if (activePending.key !== panelKey.value || activePending.user !== owner.value) return
  if (activePending.conversationId !== null && message.conversationId !== activePending.conversationId) return
  if (activePending.beforeIds.has(message.id)) return
  if (message.status === 'done' && message.content.trim()) {
    stage(message.content, activePending.body)
    pending.value = null
  } else if (message.status === 'error' || message.status === 'aborted') {
    aiHint.value = message.status === 'error' ? 'AI 回复失败，可重试' : 'AI 回复已中断'
    pending.value = null
  }
})

function maybePrefill(): void {
  const conv = coach.activeConversation
  if (!conv || coach.activeId === null) return
  const draft = coachDraft(coach, coach.activeId)
  if (!shouldPrefillReviewDraft({
    loaded: conv.loaded,
    title: conv.context?.title ?? '',
    source: conv.context?.source,
    expectedTitle: context.value.title,
    expectedSource: context.value.source,
    contextKey: panelKey.value,
    prefilledKey: prefillKey.value,
    draft: draft.text,
  })) return
  draft.text = RECAP_REQUEST
  prefillKey.value = panelKey.value
}

watch(
  [
    () => coach.activeId,
    () => coach.activeConversation?.id,
    () => coach.activeConversation?.loaded,
    () => coach.activeConversation?.context?.title,
    () => coach.activeConversation?.context?.source,
    panelKey,
  ],
  maybePrefill,
  { immediate: true },
)

async function askFramework(): Promise<void> {
  const source = structureDoc.value
  const input = docToFrameworkInput(source)
  if (feedbackPending.value || !input.thesis.trim() || !input.points.length) return
  feedbackPending.value = true
  feedbackError.value = ''
  const current = epoch
  const requestSignature = structureSignature()
  const bindings = makeBindings(source)
  try {
    const result = await fetchFrameworkFeedback({
      topicText: topicText.value.trim() || undefined,
      thesis: input.thesis,
      points: input.points,
      evidences: [],
      materialIds: [],
    })
    if (!alive || current !== epoch) return
    structureFeedback.value = feedbackFromApi(result, bindings)
    feedbackDrifted.value = structureSignature() !== requestSignature
  } catch (err) {
    if (!alive || current !== epoch) return
    feedbackError.value = `AI 点评失败：${writingErrorText(err)}`
  } finally {
    if (alive && current === epoch) feedbackPending.value = false
  }
}

function adopt(): void {
  if (!canReplace.value) return
  const next = draftText.value.trim()
  if (!next) return
  adoptedPrev.value = text.value
  text.value = next
  showToast('已采纳，可「恢复采纳前」')
}

function undoAdopt(): void {
  if (!adoptedPrev.value) return
  text.value = adoptedPrev.value
  adoptedPrev.value = ''
  showToast('已恢复采纳前内容')
}

function savePassageRevision(content: string, kind: string, notes: string[]): void {
  if (!from.value.startsWith('pass:')) return
  const txt = content.trim()
  if (!txt) {
    showToast('这一稿是空的')
    return
  }
  const id = from.value.slice(5)
  let missing = false
  mutate((m) => {
    const p = m.myPassages.find((x) => x.id === id)
    if (!p) {
      missing = true
      return
    }
    p.rev = { t: txt, at: Date.now(), kind, notes: notes.slice(0, 6) }
  })
  showToast(missing ? '这段已经不在了' : '改后稿已存回我的语段')
}

function saveAiBack(draft: string): void {
  savePassageRevision(draft, 'ai', ['AI 复盘稿；人工确认后保存'])
}

function saveQuoteAsPassage(q: string): void {
  mutate((m) => {
    const obj: WenshuMyPassage = {
      id: 'mp' + Date.now(),
      text: q,
      themes: ['我的摘录'],
      skill: ['摘录'],
      frame: '（待整理）',
      hint: '写作复盘摘出来的金句，可补上骨架。',
      source: '我摘录的',
      at: Date.now(),
      rev: null,
    }
    m.myPassages.unshift(obj)
  })
  showToast('已存入我的语段')
}

async function saveQuoteAsMaterial(q: string): Promise<void> {
  const quote = q.trim()
  if (!quote) return
  try {
    await createWritingMaterial({
      kind: 'expression',
      title: Array.from(quote).slice(0, 14).join(''),
      content: quote,
      themes: [],
      angles: [],
      source: null,
      note: '写作复盘摘录；引用前请自查。',
    })
    showToast('已存入素材库')
  } catch (err) {
    showToast(`保存失败，没有存入素材库${err instanceof Error && err.message ? '：' + err.message : ''}`)
  }
}

function saveToLibrary(): void {
  const p = parsed.value
  if (!p) return
  const picked = themesEdit.value.split(/[，,、\s]+/).filter(Boolean)
  const id = 'my' + Date.now()
  mutate((m) => {
    m.myEssays.unshift({
      id,
      title: titleEdit.value || p.title,
      theme: picked[0] || '我的练习',
      themes: picked.length ? picked : ['我的练习'],
      exam: examEdit.value || '我的练习',
      questionId: '',
      words: p.words,
      paras: p.paras,
      intro: quotes.value[0] || (p.paras[0] || '').slice(0, 60),
      src: '我复盘入库',
      score: '',
      blocks: [],
      comment: '',
      mine: true,
    })
  })
  showToast('已存入我的范文库（' + p.words + ' 字）')
  goW(router, 'essays', { essay: id })
}

function fillSample(): void {
  text.value = SAMPLE_TEXT
  showToast('已填入示例片段')
}

function clearAll(): void {
  text.value = ''
  resetSession()
  aiHint.value = ''
  showToast('已清空')
}

function appendOcr(recognized: string): void {
  text.value = appendRecognizedText(text.value, recognized)
  showToast('识别文字已追加到文末，发送前可改')
}

// 带入新的复盘来源时保留正在写的草稿：先校验（合并/采纳 ok 才继续），
// 再按 正文 → 来源 from → 题面 topicText → 会话标识 的顺序原子提交；
// 校验失败时原样退回 handoff（setHandoff），不切 from/topic/会话并提示。
function applyHandoff(handoff: NonNullable<ReturnType<typeof takeHandoff>>, sourceFrom: string): boolean {
  const incoming = handoff.text ?? ''
  const existing = text.value.trim()
  let nextText: string
  if (existing && existing !== incoming.trim()) {
    const merged = mergeRecapText(text.value, incoming)
    if (!merged.ok) {
      setHandoff(handoff)
      showToast(merged.reason)
      return false
    }
    nextText = merged.text
  } else {
    const adopted = adoptRecapText(incoming)
    if (!adopted.ok) {
      setHandoff(handoff)
      showToast(adopted.reason)
      return false
    }
    nextText = adopted.text
  }
  const mergedToast = existing && existing !== incoming.trim()
  // 原子提交：正文 → 来源 from → 题面 topicText → 会话标识
  if (text.value !== nextText) text.value = nextText
  from.value = sourceFrom
  topicText.value = handoff.topicText ?? ''
  resetSession()
  showToast(mergedToast ? '新的待复盘内容已接在草稿后面，原草稿保留' : '已带入待复盘内容，草稿保留')
  return true
}

onMounted(() => {
  alive = true
  void boot()
})

async function boot(): Promise<void> {
  const handoff = takeHandoff('recap') ?? takeHandoff('rewrite') ?? takeHandoff('parse')
  const rawFrom = route.query.from
  const sourceFrom = typeof rawFrom === 'string' ? rawFrom : ''
  let handoffOk = false
  if (handoff) {
    handoffOk = applyHandoff(handoff, sourceFrom)
    if (!handoffOk) {
      // 超限等拒绝时不切 from/topic/会话：把 URL 的 from 恢复成实际的 from，保持一致
      if (!from.value) {
        const { from: _dropFail, ...restFail } = route.query
        if ((route.query.from ?? '') !== '') void router.replace({ path: route.path, query: restFail })
      } else if (route.query.from !== from.value) {
        void router.replace({ path: route.path, query: { ...route.query, from: from.value } })
      }
    }
  } else if (typeof rawFrom === 'string') {
    from.value = rawFrom
  }
  // 从语段、真题、语言升格等按钮带入内容时，直接落到整篇复盘任务；
  // 平铺进入 ?w=recap 时仍先看到任务首页。
  openReviewForSource(handoffOk)
  let loaded = false
  try {
    await Promise.all([ensure(), ensureMe()])
    loaded = true
  } catch {
    loaded = false
  }
  if (disposed || !alive) return
  if (!handoff && !loaded) {
    showToast('我的练习数据还没加载成功，旧草稿迁移先搁置；加载好后重进本页即可')
  } else if (!handoff && !me.drafts.rewrite.trim() && (me.drafts.parse || '').trim()) {
    const seed = adoptRecapText(me.drafts.parse)
    if (seed.ok) {
      mutate((m) => {
        m.drafts.rewrite = seed.text
      })
      showToast('已带入旧「结构分析」的草稿')
    } else {
      showToast(seed.reason)
    }
  }
  if (!handoffOk) resetSession()
  void nextTick(() => {
    document.querySelector<HTMLElement>('[data-testid="wenshu-recap"] textarea')?.focus?.()
  })
}

onBeforeUnmount(() => {
  disposed = true
  alive = false
  epoch += 1
})

watch(() => route.query.from, (raw) => {
  const next = typeof raw === 'string' ? raw : ''
  if (next === from.value) return
  // 同一页面切换来源时，如果外面又放了新的 handoff，也接住它；先校验再原子提交，失败不切 from/topic/会话。
  const handoff = takeHandoff('recap') ?? takeHandoff('rewrite') ?? takeHandoff('parse')
  if (handoff) {
    const ok = applyHandoff(handoff, next)
    if (!ok) {
      if (!from.value) {
        const { from: _dropFail, ...restFail } = route.query
        if ((route.query.from ?? '') !== '') void router.replace({ path: route.path, query: restFail })
      } else if (route.query.from !== from.value) {
        void router.replace({ path: route.path, query: { ...route.query, from: from.value } })
      }
      return
    }
  } else {
    from.value = next
    if (!next) topicText.value = ''
  }
  if (next) openReviewForSource(Boolean(handoff))
})
watch(from, () => {
  // 只重置复盘结果会重置会话 key；正文草稿是用户的输入，始终原样保留。
  resetSession()
})
watch(() => auth.user?.id, resetSession)
</script>

<template>
  <div class="min-w-0" data-testid="wenshu-recap" :data-recap-task="activeTaskKey ?? 'home'">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      @retry="reload"
    />

    <p v-if="from" class="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-chinese/[0.04] px-3.5 py-2.5 text-sm text-ink-soft">
      <span class="chip border border-danger/25 bg-danger/[0.05] text-danger">正在改</span>
      <span class="break-words">来源：{{ from.startsWith('pass:') ? '我的语段' : from.startsWith('question:') ? '真题作答' : from.startsWith('practice:') ? '主题练习' : from.startsWith('langup:') ? '语言升格稿' : '语段仿写' }}</span>
      <button type="button" class="btn-ghost ml-auto h-8" @click="cancelSource">取消关联</button>
    </p>

    <p v-if="legacyParseDraft" class="mb-4 flex flex-wrap items-center gap-2 rounded-xl border-l-2 border-warn bg-warn/[0.04] px-3.5 py-2.5 text-sm text-ink-soft">
      <span class="min-w-0 flex-1">还有一份旧「结构分析」草稿没并进来，内容一直保留着。</span>
      <button type="button" class="btn-ghost h-8" @click="mergeLegacyParse">并入这份草稿</button>
    </p>

    <section v-if="isRecapHome" class="min-w-0" data-testid="recap-task-home" aria-label="写作复盘任务">
      <div class="card paper-workspace p-5 sm:p-6">
        <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">任 务 入 口</p>
        <h2 class="mt-2 font-display text-2xl font-medium leading-snug text-ink">挑一项，只做这一件事</h2>
        <p class="mt-1.5 max-w-2xl break-words text-sm leading-6 text-ink-soft">草稿、AI 请求、会话历史和已有结果都留在同一个视图里；切换任务不会清空。</p>

        <div class="mt-5 grid gap-3 sm:grid-cols-2">
          <button
            v-for="item in RECAP_TASKS"
            :key="item.key"
            type="button"
            class="group flex min-w-0 items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3.5 text-left transition-colors hover:border-chinese/30 hover:bg-chinese/[0.04]"
            :class="item.key === 'review' ? 'border-chinese/30 bg-chinese/[0.03] sm:col-span-2' : ''"
            :data-testid="`recap-task-${item.key}`"
            @click="openRecapTask(item.key)"
          >
            <span class="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-chinese/[0.08] text-chinese">
              <component :is="TASK_ICONS[item.icon]" class="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="flex flex-wrap items-baseline gap-2">
                <b class="text-sm font-medium text-ink">{{ item.title }}</b>
                <span class="chip h-6 border border-line px-2 text-2xs text-ink-soft">{{ taskStatus(item.key) }}</span>
              </span>
              <span class="mt-1 block break-words text-xs leading-5 text-ink-faint">{{ item.desc }}</span>
            </span>
            <ArrowRight class="mt-1 h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
          </button>
        </div>

        <p class="mt-4 text-xs leading-6 text-ink-faint">从「我的语段」「真题作答」「语言升格」带入内容时，会直接打开「AI 复盘」。</p>
      </div>

      <div class="mt-4 grid items-start gap-4 sm:grid-cols-2">
        <section class="card min-w-0 p-4 sm:p-5" aria-label="当前草稿">
          <div class="flex items-baseline justify-between gap-2">
            <b class="text-sm font-medium text-ink">当前草稿</b>
            <span class="text-xs tabular-nums text-ink-faint">{{ draftWords }} 字</span>
          </div>
          <p class="mt-2 line-clamp-4 break-words text-sm leading-7 text-ink-soft">{{ text.trim() ? text : '还没有原文。先进入「AI 复盘」贴一段。' }}</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ink h-9" @click="openRecapTask('review')">{{ text.trim() ? '继续 AI 复盘' : '开始 AI 复盘' }}</button>
            <button type="button" class="btn-ghost h-9" :disabled="!text.trim()" @click="openRecapTask('save')">整理摘句</button>
          </div>
        </section>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="已有结果">
          <div class="flex items-baseline justify-between gap-2">
            <b class="text-sm font-medium text-ink">已有结果</b>
            <span class="text-xs text-ink-faint">{{ hasReviewResult ? '本页保留' : '待生成' }}</span>
          </div>
          <div class="mt-2 flex flex-wrap gap-1.5">
            <span class="chip border border-line text-ink-soft">诊断 {{ language.length }}</span>
            <span class="chip border border-line text-ink-soft">结构 {{ frameworkInput.points.length }} 点</span>
            <span class="chip border border-line text-ink-soft">素材 {{ materialHits.length }}</span>
            <span class="chip border border-line text-ink-soft">金句 {{ quotes.length }}</span>
          </div>
          <p class="mt-2 text-xs leading-6 text-ink-faint">历史复盘在「AI 复盘」页的会话历史里；切换任务不会丢结果。</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-9" :disabled="!hasReviewResult" @click="openRecapTask('language')">语言诊断</button>
            <button type="button" class="btn-ghost h-9" :disabled="!hasReviewResult" @click="openRecapTask('structure')">结构导图</button>
            <button type="button" class="btn-ghost h-9" :disabled="!text.trim()" @click="openRecapTask('materials')">素材核对</button>
          </div>
        </section>
      </div>
    </section>

    <template v-else>
      <div class="mb-4 flex flex-wrap items-center gap-2" data-testid="recap-task-bar">
        <RouterLink :to="recapEntryHref(route.query)" class="btn-ghost h-8 px-2.5 text-xs" data-testid="recap-task-back">全部任务</RouterLink>
        <span class="text-xs text-ink-faint">{{ activeTask?.title }}</span>
        <span class="chip border border-line text-ink-soft">{{ draftWords }} 字</span>
        <span v-if="resultStale" class="chip border border-warn/30 bg-warn/[0.06] text-warn">基于发送时的旧稿</span>
        <span v-if="adoptedPrev" class="chip border border-chinese/30 bg-chinese/[0.06] text-chinese">已采纳修改稿</span>
      </div>

      <div v-if="activeTaskKey === 'review'" class="min-w-0" data-testid="recap-task-review">
        <div class="grid min-w-0 gap-4 lg:h-[calc(100dvh-12rem)] lg:min-h-[32rem] lg:grid-cols-2">
          <section class="card paper-workspace flex min-h-0 min-w-0 flex-col p-4 sm:p-5" aria-label="我的片段">
            <div class="flex shrink-0 items-baseline justify-between">
              <b class="font-display text-lg font-medium text-ink">我的片段</b>
              <span class="text-xs tabular-nums text-ink-faint">{{ count(text) }} 字</span>
            </div>
            <label for="recap-input" class="sr-only">我的片段</label>
            <textarea
              id="recap-input"
              v-model="text"
              rows="9"
              class="input mt-2 block resize-y !text-base sm:min-h-[16rem] lg:min-h-0 lg:flex-1 lg:resize-none"
              placeholder="贴一篇或一段你写的文字（200—800 字最好用），也可以拍照识别。"
              @keydown.ctrl.enter.prevent="prepareRecap"
              @keydown.meta.enter.prevent="prepareRecap"
            />
            <div class="mt-2 shrink-0 space-y-2">
              <OcrInput
                :target-key="panelKey"
                :current-text="text"
                :max-length="RECAP_TEXT_MAX"
                @recognized="appendOcr"
              />
            </div>
            <div class="mt-2.5 flex shrink-0 flex-wrap gap-2">
              <button type="button" class="btn-ink h-10" @click="prepareRecap">
                <Sparkles class="h-4 w-4" aria-hidden="true" />AI 复盘（结构＋语言）
              </button>
              <button type="button" class="btn-ghost h-10" @click="fillSample">填一段示例（示例内容）</button>
              <button type="button" class="btn-ghost h-10" @click="clearAll">清空</button>
              <button type="button" class="btn-ghost h-10" :disabled="!text.trim()" @click="copyText(text, '已复制')">复制</button>
              <span class="self-center text-xs text-ink-faint">Ctrl / ⌘ + Enter 也可填入复盘请求；点发送才会请求 AI</span>
            </div>
          </section>

          <section class="card flex min-h-0 min-w-0 flex-col p-3.5 sm:p-4" aria-label="AI 复盘">
            <div class="flex shrink-0 flex-wrap items-center gap-2">
              <b class="text-sm font-medium text-ink"><Bot class="mr-1 inline h-4 w-4 text-chinese" aria-hidden="true" />AI 复盘 · 结构与语言</b>
              <span class="chip border border-chinese/25 text-chinese">结果就显示在本页</span>
              <span class="chip border border-line text-ink-soft">不会自动发送</span>
              <button type="button" class="btn-ghost ml-auto h-8 px-2.5 text-xs" @click="prepareRecap">填入复盘请求</button>
            </div>
            <div class="mt-3 h-[24rem] min-h-0 overflow-hidden rounded-2xl border border-line sm:h-[26rem] lg:h-auto lg:flex-1">
              <CoachPanel
                v-if="sessionKey"
                :key="panelKey"
                variant="embed"
                :context="context"
                suggestable
                wide
                chinese
                :before-send="beforeSend"
                @suggest="onSuggest"
                @sent="onSent"
              />
            </div>
            <p v-if="aiHint" class="mt-2 shrink-0 text-xs leading-6 text-warn" role="status">{{ aiHint }}</p>
          </section>
        </div>

        <section v-if="hasReviewResult" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="复盘结果入口">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">复盘结果已就绪</b>
            <span class="chip border border-chinese/25 text-chinese">结果保留在本视图</span>
          </div>
          <p class="mt-1 text-xs leading-6 text-ink-faint">{{ language.length }} 条语言诊断 · {{ frameworkInput.points.length }} 个结构要点 · {{ materialHits.length }} 个素材匹配 · {{ quotes.length }} 句可摘。</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-9" @click="openRecapTask('language')">查看语言诊断与修改稿</button>
            <button type="button" class="btn-ghost h-9" @click="openRecapTask('structure')">查看结构导图</button>
            <button type="button" class="btn-ghost h-9" @click="openRecapTask('materials')">核对素材</button>
            <button type="button" class="btn-ghost h-9" @click="openRecapTask('save')">摘句与入库</button>
          </div>
        </section>
      </div>

      <div v-else-if="activeTaskKey === 'language'" class="min-w-0" data-testid="recap-task-language">
        <p v-if="!hasReviewResult" class="card mb-4 flex flex-wrap items-center gap-2 p-4 text-sm text-ink-soft">
          <span class="min-w-0 flex-1">还没有 AI 复盘结果。先去整篇复盘生成结构、语言诊断和修改稿。</span>
          <button type="button" class="btn-ink h-9" @click="openRecapTask('review')">去 AI 复盘</button>
        </p>

        <div class="grid items-start gap-4 lg:grid-cols-2">
          <section class="card min-w-0 p-4 sm:p-5" aria-label="AI 语言诊断">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">AI 语言诊断</b>
              <span class="chip border border-chinese/25 text-chinese">句式 · 用词 · 衔接 · 语病</span>
              <span v-if="resultStale" class="chip border border-warn/30 bg-warn/[0.06] text-warn">基于发送时的旧稿</span>
            </div>
            <ol v-if="language.length" class="mt-3 space-y-2.5">
              <li v-for="(row, i) in language" :key="i" class="rounded-xl bg-ink/[0.03] px-3.5 py-2.5">
                <span class="text-xs font-medium tabular-nums text-ink-faint">诊断 {{ i + 1 }}</span>
                <p class="mt-1 break-words text-sm leading-7 text-ink-soft">{{ row }}</p>
              </li>
            </ol>
            <p v-else class="mt-3 rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
              点「AI 复盘（结构＋语言）」填好请求并发送后，语言诊断会显示在这里。
            </p>
            <details v-if="fullReply" class="mt-3">
              <summary class="cursor-pointer text-xs text-ink-soft">查看 AI 完整回复</summary>
              <p class="mt-2 max-h-64 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ fullReply }}</p>
            </details>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="AI 修改稿">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">AI 修改稿</b>
              <span class="chip border border-chinese/25 text-chinese">{{ confidenceLabel }}</span>
            </div>
            <template v-if="canReplace">
              <label for="recap-draft" class="mt-3 block text-xs font-medium text-ink-soft">待采纳修改稿（可编辑）</label>
              <textarea id="recap-draft" v-model="draftText" rows="6" class="input mt-2 block resize-y !text-base" placeholder="AI 修改稿，可编辑" />
              <div class="mt-2.5 flex flex-wrap gap-2">
                <button type="button" class="btn-ink h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="adopt">
                  <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />采纳到编辑框
                </button>
                <button type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!adoptedPrev" @click="undoAdopt">
                  <Undo2 class="h-3.5 w-3.5" aria-hidden="true" />恢复采纳前
                </button>
                <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="saveAiBack(draftText)">保存回语段</button>
                <button type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="copyText(draftText, '已复制')">复制</button>
              </div>
              <p class="mt-2 text-xs leading-6 text-ink-faint">点「采纳到编辑框」才改原文；原稿保留，可「恢复采纳前」。</p>
            </template>
            <template v-else-if="fullReply">
              <p class="mt-3 max-h-64 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-sm leading-7 text-ink-soft">{{ fullReply }}</p>
              <p class="mt-2 text-xs leading-6 text-ink-faint">未识别出独立修改稿，仅可阅读；可在输入框改完再复盘一次。</p>
            </template>
            <p v-else class="mt-3 rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
              AI 复盘后，修改稿会先暂存在这里，确认后才替换原文。
            </p>
          </section>
        </div>

        <section v-if="adoptedPrev" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="已采纳 AI 修改稿">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">已采纳 AI 修改稿</b>
            <span class="chip border border-chinese/30 bg-chinese/[0.06] text-chinese">人工确认</span>
            <span class="ml-auto text-xs text-ink-faint">原稿保留可撤销</span>
          </div>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-9" @click="undoAdopt">恢复采纳前</button>
            <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-9" @click="saveAiBack(text)">保存回语段</button>
          </div>
        </section>
      </div>

      <div v-else-if="activeTaskKey === 'structure'" class="min-w-0" data-testid="recap-task-structure">
        <p v-if="!frameworkInput.points.length" class="card mb-4 flex flex-wrap items-center gap-2 p-4 text-sm text-ink-soft">
          <span class="min-w-0 flex-1">还没有结构导图。先去整篇复盘，AI 回复里的结构会拆成导图。</span>
          <button type="button" class="btn-ink h-9" @click="openRecapTask('review')">去 AI 复盘</button>
        </p>

        <section class="card min-w-0 p-4 sm:p-6" aria-label="AI 结构导图">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">AI 结构导图</b>
            <span class="chip border border-chinese/25 text-chinese">按文章实际结构拆解</span>
            <span v-if="structureFeedback" class="chip bg-success/10 text-success">已点评</span>
            <span v-else-if="frameworkInput.points.length" class="chip bg-warn/10 text-warn">待点评</span>
            <div class="ml-auto flex flex-wrap items-center gap-1.5" aria-label="点评图例">
              <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.good">亮点</span>
              <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.ok">合格</span>
              <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.warn">待调整</span>
              <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.bad">需重写</span>
            </div>
          </div>
          <p class="mt-1 text-xs leading-6 text-ink-faint">和「作文写作 · 提纲」同一种 AI 思维导图：点节点跳到对应行，句子可改，改完可请 AI 点评。</p>

          <div class="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="btn-ghost h-9"
              :disabled="feedbackPending || !frameworkInput.thesis.trim() || !frameworkInput.points.length"
              @click="askFramework"
            >
              <PenLine class="h-3.5 w-3.5" aria-hidden="true" />{{ feedbackPending ? '点评中…' : structureFeedback ? '重新请 AI 点评结构' : '请 AI 点评结构' }}
            </button>
            <span v-if="!frameworkInput.points.length" class="text-xs text-ink-faint">AI 复盘后这里会画出结构导图</span>
          </div>
          <ChineseOvenLoader v-if="feedbackPending" compact class="mt-2" />

          <p v-if="structureError" class="mt-3 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="status">{{ structureError }}</p>
          <p v-if="feedbackError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">{{ feedbackError }}</p>

          <OutlineMindmap class="mt-3" :doc="structureDoc" :tones="tones" :selected-id="selectedId" label="复盘结构思维导图" @select="selectedId = $event" />
          <OutlineTreeEditor
            :doc="structureDoc"
            :matched="feedbackMatch.matched"
            :selected-id="selectedId"
            :disabled="false"
            @change="structureDoc = $event"
            @select="selectedId = $event"
          />

          <div v-if="structureFeedback" class="mt-4 space-y-3">
            <div class="rounded-xl bg-ink/[0.03] p-4">
              <p class="text-xs font-medium text-ink-soft">整体建议</p>
              <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ structureFeedback.overall }}</p>
            </div>
            <p v-if="matchedCount" class="text-xs leading-5 text-ink-faint">{{ matchedCount }} 个节点的点评已标在节点行和导图上。</p>
            <p v-if="feedbackDrifted && feedbackMatch.unmatched.length" class="text-xs leading-5 text-ink-faint" role="status">点评提交后导图或题目有过改动，改过的节点归在下面。</p>
            <div v-if="feedbackMatch.unmatched.length" class="rounded-xl border border-line p-4">
              <p class="text-xs font-medium text-ink-soft">对应修改前的版本</p>
              <div v-for="(entry, index) in feedbackMatch.unmatched" :key="index" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS[verdictTone(entry.verdict)]">{{ entry.verdict }}</span>
                  <p class="min-w-0 break-words text-xs leading-5 text-ink-faint">当时这段：{{ entry.anchor.slice(0, 40) || '（空）' }}</p>
                </div>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ entry.comment }}</p>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div v-else-if="activeTaskKey === 'materials'" class="min-w-0" data-testid="recap-task-materials">
        <p v-if="!text.trim()" class="card mb-4 flex flex-wrap items-center gap-2 p-4 text-sm text-ink-soft">
          <span class="min-w-0 flex-1">还没有原文，素材核对暂无对象。先去整篇复盘贴一段。</span>
          <button type="button" class="btn-ink h-9" @click="openRecapTask('review')">去 AI 复盘</button>
        </p>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="素材核对">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">素材核对</b>
            <span class="chip border border-chinese/25 text-chinese">已作为 AI 上下文参考</span>
          </div>
          <p class="mt-1 text-xs leading-6 text-ink-faint">字面匹配与语义相关分开展示，已作为 AI 上下文参考；原卡去素材库看，不会自动入库。</p>
          <div v-if="materialHits.length" class="mt-3 space-y-1.5">
            <div v-for="h in materialHits" :key="h.id + h.word" class="flex items-baseline gap-2">
              <b class="min-w-0 break-words text-sm font-medium text-ink">{{ h.name }}</b>
              <span class="text-xs text-ink-faint">{{ typeName(h.type) }}</span>
              <button type="button" class="btn-ghost ml-auto h-8 shrink-0" @click="goW(router, 'cards', { card: h.id })">看卡</button>
            </div>
          </div>
          <p v-else class="mt-2 text-sm text-ink-faint">未匹配素材，请核对选材。</p>
          <MaterialMatches class="mt-4" :text="text" :segments="matchSegments" />
        </section>
      </div>

      <div v-else-if="activeTaskKey === 'save'" class="min-w-0" data-testid="recap-task-save">
        <p v-if="!text.trim()" class="card mb-4 flex flex-wrap items-center gap-2 p-4 text-sm text-ink-soft">
          <span class="min-w-0 flex-1">还没有原文，暂时没有可摘的句子。先去整篇复盘贴一段。</span>
          <button type="button" class="btn-ink h-9" @click="openRecapTask('review')">去 AI 复盘</button>
        </p>

        <div class="grid items-start gap-4 lg:grid-cols-2">
          <section class="card min-w-0 p-4 sm:p-5" aria-label="可摘金句与保存">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">可摘金句</b>
              <span class="chip border border-chinese/25 text-chinese">已作为 AI 上下文参考</span>
              <span class="text-xs text-ink-faint">点按钮才保存，不自动入库</span>
            </div>
            <div v-if="quotes.length" class="mt-2">
              <div v-for="(q, i) in quotes" :key="i" class="border-b border-dashed border-line py-2">
                <p class="break-words text-sm leading-7 text-ink">{{ q }}</p>
                <span class="mt-1 flex flex-wrap gap-1.5">
                  <button type="button" class="btn-ghost h-7" @click="copyText(q)"><Copy class="h-3.5 w-3.5" aria-hidden="true" />复制</button>
                  <button type="button" class="btn-ghost h-7" @click="saveQuoteAsPassage(q)"><QuoteIcon class="h-3.5 w-3.5" aria-hidden="true" />存为语段</button>
                  <button type="button" class="btn-ghost h-7" @click="saveQuoteAsMaterial(q)"><Layers class="h-3.5 w-3.5" aria-hidden="true" />存入素材库</button>
                </span>
              </div>
            </div>
            <p v-else class="mt-2 rounded-xl border border-dashed border-line px-3 py-5 text-center text-xs leading-5 text-ink-faint">还没摘到金句，写一段再看。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="存入我的范文库">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">存入我的范文库</b>
              <span class="chip border border-chinese/25 text-chinese">人工确认</span>
            </div>
            <div class="mt-3 space-y-3">
              <div>
                <label for="recap-title" class="label">标题（可改）</label>
                <input id="recap-title" v-model="titleEdit" class="input" :placeholder="parsed?.title || '给这篇起个名字'" />
              </div>
              <div class="grid gap-3 sm:grid-cols-2">
                <div>
                  <label for="recap-exam" class="label">题源</label>
                  <input id="recap-exam" v-model="examEdit" class="input" placeholder="如：2026 全国I卷" />
                </div>
                <div>
                  <label for="recap-themes" class="label">主题（逗号分隔）</label>
                  <input id="recap-themes" v-model="themesEdit" class="input" :placeholder="themes.map((t) => t.key).join('，') || '我的练习'" />
                </div>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <button type="button" class="btn-ink h-10" :disabled="!parsed" @click="saveToLibrary">存入我的范文库</button>
                <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-10" :disabled="!text.trim()" @click="saveAiBack(text)">保存回语段</button>
              </div>
            </div>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>
