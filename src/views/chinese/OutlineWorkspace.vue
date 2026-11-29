<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ListTree, MessageCircle, PenLine, Save, Sparkles } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { fetchFrameworkFeedback, fetchOutline } from '@/api/chinese'
import { fetchWritingPractice, saveWritingPractice, type WritingPractice } from '@/api/writingPractice'
import OcrInput from './ChineseOcrInput.vue'
import { useAuthStore } from '@/stores/auth'
import type { CompositionOutline, CompositionTopic } from '@/mock/types'
import CompositionTopicCard from './CompositionTopicCard.vue'
import CompositionExitHeader from './CompositionExitHeader.vue'
import OutlineMindmap from './OutlineMindmap.vue'
import OutlineTreeEditor from './OutlineTreeEditor.vue'
import WritingMasthead from './WritingMasthead.vue'
import WritingMaterialPicker from './WritingMaterialPicker.vue'
import { askCoachStructure } from './wenshuCoach'
import { appendRecognizedText, useWritingLeaveGuard, writingErrorText } from './writingDraft'
import {
  createDoc,
  docFromLines,
  docFromPlainText,
  docToFrameworkInput,
  docToPlainText,
  feedbackFromApi,
  isFeedbackState,
  isMindmapDoc,
  makeBindings,
  matchFeedback,
  NODE_TEXT_MAX,
  outlineToDoc,
  snapshotOf,
  TONE_CHIP_CLASS,
  verdictTone,
  type FeedbackState,
  type MindmapDoc,
  type OutlineSnapshotState,
} from './outlineMindmap'

const props = withDefaults(
  defineProps<{ embedded?: boolean; presetTopic?: string; contextKey?: string }>(),
  { embedded: false, presetTopic: '', contextKey: '' },
)
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const topicText = defineModel<string>('topicText', { default: '' })
const doc = defineModel<MindmapDoc>('doc', { default: () => createDoc() })
const draft = defineModel<string>('draft', { default: '' })
const feedback = defineModel<FeedbackState | null>('feedback', { default: null })

const topic = ref<CompositionTopic | null>(null)
const materialIds = ref<number[]>([])
const outlineMode = ref<'guided' | 'reference'>('guided')
const feedbackDrifted = ref(false)
const selectedId = ref<string | null>(null)
const pending = ref<'outline' | 'feedback' | 'save' | 'open' | null>(null)
const error = ref('')
const notice = ref('')
const conflict = ref(false)
const pendingOutline = ref<{ outline: CompositionOutline } | null>(null)
const practice = ref<{ id: string; updatedAt: string } | null>(null)
const idempotency = ref<{ key: string; snapshot: string }>({ key: makeIdempotencyKey(), snapshot: '' })
const presetTopicText = ref('')
const booted = ref(false)
let alive = true
let epoch = 0

function invalidateAsync() {
  epoch += 1
  pending.value = null
}

onBeforeUnmount(() => {
  alive = false
  invalidateAsync()
})
watch(() => auth.user?.id ?? '', (id, previous) => {
  if (previous && id !== previous) invalidateAsync()
})

watch(() => props.contextKey, (key, previous) => {
  if (!props.embedded || !previous || key === previous) return
  invalidateAsync()
  pendingOutline.value = null
  feedbackDrifted.value = false
  selectedId.value = null
  error.value = ''
  notice.value = ''
})

function makeIdempotencyKey(): string {
  return `outline-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
}

const title = computed({
  get: () => doc.value.title,
  set: (value: string) => {
    doc.value = { ...doc.value, title: value.slice(0, NODE_TEXT_MAX) }
  },
})

const state = (): OutlineSnapshotState => ({
  doc: doc.value,
  draft: draft.value,
  materialIds: materialIds.value,
  topicText: topic.value ? '' : topicText.value,
})
const savedSnapshot = ref(snapshotOf(state()))
const dirty = computed(() => snapshotOf(state()) !== savedSnapshot.value)
useWritingLeaveGuard(() => !props.embedded && dirty.value, '导图有未保存的修改，确定离开吗？', () => pending.value !== null)

const feedbackMatch = computed(() => (feedback.value ? matchFeedback(doc.value, feedback.value) : { matched: {}, unmatched: [] }))
const matched = computed(() => feedbackMatch.value.matched)
const unmatched = computed(() => feedbackMatch.value.unmatched)
const matchedCount = computed(() => Object.keys(matched.value).length)
const frameworkInput = computed(() => docToFrameworkInput(doc.value))

watch(selectedId, async (id) => {
  if (!id) return
  await nextTick()
  const element = document.getElementById(`outline-node-${id}`)
  element?.scrollIntoView({ block: 'nearest' })
  element?.focus({ preventScroll: true })
})

const tones = computed<Record<string, 'good' | 'ok' | 'warn' | 'bad'>>(() => {
  const out: Record<string, 'good' | 'ok' | 'warn' | 'bad'> = {}
  for (const [id, annotation] of Object.entries(matched.value)) out[id] = annotation.tone
  return out
})

function appendOcr(recognized: string) {
  if (!pending.value) draft.value = appendRecognizedText(draft.value, recognized)
}

function askCoach() {
  askCoachStructure(
    `作文题目与要求：${topicText.value.trim() || '未填写'}\n大纲导图（中心 + 各分支）：\n${docToPlainText(doc.value)}`,
    route.fullPath,
  )
}

function replaceDoc(next: MindmapDoc, message: string) {
  doc.value = next
  feedback.value = null
  feedbackDrifted.value = false
  pendingOutline.value = null
  selectedId.value = next.root.id
  notice.value = message
}

function confirmReplace(): boolean {
  const hasContent = Boolean(doc.value.root.text.trim() || doc.value.root.children.length)
  return !hasContent || window.confirm('替换导图？当前节点将换，草稿不动')
}

function buildFromDraft() {
  if (pending.value || !draft.value.trim()) return
  if (!confirmReplace()) return
  replaceDoc(docFromLines(draft.value, doc.value.title), '已按草稿成图，句子可改')
}

function applyOutline(outline: CompositionOutline): MindmapDoc | null {
  if (!confirmReplace()) return null
  const next = outlineToDoc(outline)
  if (!next.title) next.title = doc.value.title
  replaceDoc(next, 'AI 初稿已成导图，句子可改')
  return next
}

async function generateOutline() {
  if (pending.value) return
  pending.value = 'outline'
  error.value = ''
  notice.value = ''
  const current = epoch
  const requestSnapshot = snapshotOf(state())
  try {
    const outline = await fetchOutline({
      topicId: props.embedded ? undefined : topic.value?.id,
      topicText: topicText.value.trim() || undefined,
      mode: outlineMode.value,
      thesis: draft.value.trim() || undefined,
      materialIds: materialIds.value,
    })
    if (!alive || current !== epoch) return
    if (snapshotOf(state()) === requestSnapshot) {
      const next = applyOutline(outline)
      pending.value = null
      if (next) await askFramework(next)
    } else {
      pendingOutline.value = { outline }
      notice.value = '导图已改，仍用 AI 初稿替换？'
    }
  } catch (err) {
    if (!alive || current !== epoch) return
    error.value = `AI 生成失败：${writingErrorText(err)}`
  } finally {
    if (alive && current === epoch) pending.value = null
  }
}

async function askFramework(source: MindmapDoc = doc.value) {
  const input = docToFrameworkInput(source)
  if (pending.value || !input.thesis.trim() || !input.points.length) return
  pending.value = 'feedback'
  error.value = ''
  notice.value = ''
  const current = epoch
  const requestSnapshot = snapshotOf(state())
  const bindings = makeBindings(source)
  try {
    const result = await fetchFrameworkFeedback({
      topicId: props.embedded ? undefined : topic.value?.id,
      topicText: topicText.value.trim() || undefined,
      thesis: input.thesis,
      points: input.points,
      evidences: [],
      materialIds: materialIds.value,
    })
    if (!alive || current !== epoch) return
    feedback.value = feedbackFromApi(result, bindings)
    feedbackDrifted.value = snapshotOf(state()) !== requestSnapshot
  } catch (err) {
    if (!alive || current !== epoch) return
    error.value = `AI 点评失败：${writingErrorText(err)}`
  } finally {
    if (alive && current === epoch) pending.value = null
  }
}

function buildPayload() {
  return {
    title: title.value.trim() || doc.value.root.text.trim().slice(0, 30) || '未命名大纲',
    kind: 'outline' as const,
    content: docToPlainText(doc.value),
    source: route.path,
    metadata: {
      tree: doc.value,
      draft: draft.value,
      feedback: feedback.value,
      materialIds: materialIds.value,
      topicText: topicText.value,
    },
  }
}

async function savePractice(force = false) {
  if (pending.value) return
  pending.value = 'save'
  error.value = ''
  notice.value = ''
  const current = epoch
  const requestSnapshot = snapshotOf(state())
  const payload = buildPayload()
  const key = idempotency.value.snapshot === requestSnapshot ? idempotency.value.key : makeIdempotencyKey()
  idempotency.value = { key, snapshot: requestSnapshot }
  try {
    let saved: WritingPractice
    if (practice.value?.id) {
      const id = practice.value.id
      const updatedAt = force ? (await fetchWritingPractice(id)).updatedAt : practice.value.updatedAt
      if (!alive || current !== epoch) return
      saved = await saveWritingPractice({ ...payload, id, updatedAt })
    } else {
      saved = await saveWritingPractice(payload, { idempotencyKey: key })
    }
    if (!alive || current !== epoch) return
    practice.value = { id: saved.id, updatedAt: saved.updatedAt }
    idempotency.value = { key: makeIdempotencyKey(), snapshot: '' }
    conflict.value = false
    savedSnapshot.value = requestSnapshot
    notice.value = '已存进我的空间。'
    if (String(route.query.practice ?? '') !== saved.id) {
      await router.replace({ query: { ...route.query, practice: saved.id } })
    }
  } catch (err) {
    if (!alive || current !== epoch) return
    if (err instanceof ApiError && (err.status === 409 || err.code === 'conflict')) {
      conflict.value = true
    } else {
      error.value = `保存失败：${writingErrorText(err)}`
    }
  } finally {
    if (alive && current === epoch) pending.value = null
  }
}

function restore(record: WritingPractice) {
  const metadata = (record.metadata ?? {}) as Record<string, unknown>
  doc.value = isMindmapDoc(metadata.tree) ? metadata.tree : docFromPlainText(record.content, record.title)
  draft.value = typeof metadata.draft === 'string' ? metadata.draft : ''
  materialIds.value = Array.isArray(metadata.materialIds) ? metadata.materialIds.filter((id): id is number => typeof id === 'number') : []
  presetTopicText.value = typeof metadata.topicText === 'string' ? metadata.topicText : ''
  topicText.value = presetTopicText.value
  feedback.value = isFeedbackState(metadata.feedback) ? metadata.feedback : null
  title.value = record.title
  practice.value = { id: record.id, updatedAt: record.updatedAt }
  idempotency.value = { key: makeIdempotencyKey(), snapshot: '' }
  pendingOutline.value = null
  conflict.value = false
  savedSnapshot.value = snapshotOf(state())
  notice.value = '已打开这份大纲，改完可保存。'
}

async function openPractice(id: string) {
  invalidateAsync()
  const current = epoch
  pending.value = 'open'
  error.value = ''
  notice.value = ''
  try {
    const record = await fetchWritingPractice(id)
    if (!alive || current !== epoch) return
    if (record.kind !== 'outline') {
      error.value = '这份练习不是大纲导图，这里只能打开大纲。'
      return
    }
    restore(record)
  } catch (err) {
    if (!alive || current !== epoch) return
    error.value = `打开已存的大纲失败：${writingErrorText(err)}`
  } finally {
    if (alive && current === epoch) pending.value = null
  }
}

function queryPracticeId(): string {
  const value = route.query.practice
  return typeof value === 'string' ? value.trim() : ''
}

watch(() => queryPracticeId(), (id) => {
  if (props.embedded) return
  if (!id || id === practice.value?.id) return
  if (dirty.value && !window.confirm('导图有未保存的修改，切换后会丢失。确定切换吗？')) {
    const query = { ...route.query }
    if (practice.value?.id) query.practice = practice.value.id
    else delete query.practice
    void router.replace({ query })
    return
  }
  void openPractice(id)
})

onMounted(() => {
  if (props.embedded) {
    booted.value = true
    return
  }
  const id = queryPracticeId()
  if (id) void openPractice(id).finally(() => { if (alive) booted.value = true })
  else booted.value = true
})
</script>

<template>
  <div class="min-w-0" data-testid="outline-workspace">
    <CompositionExitHeader v-if="!embedded" title="写作大纲" to="/chinese/composition" />
    <WritingMasthead
      v-if="!embedded"
      class="mt-4"
      title="写作大纲"
      description="从中心论点出发，安排分论点、论据与分析；生成导图后可继续修改。"
      artwork="outline"
    />

    <div class="grid items-start gap-4" :class="embedded ? '' : 'xl:grid-cols-[minmax(0,1fr)_minmax(15rem,0.46fr)]'">
      <CompositionTopicCard
        v-if="!embedded && booted"
        v-model="topic"
        v-model:topic-text="topicText"
        class="order-1 xl:col-start-2 xl:row-start-1"
        :preset-topic="presetTopic || presetTopicText || undefined"
        :disabled="pending !== null"
      />
      <section v-if="!embedded" class="card order-3 min-w-0 space-y-3 p-4 sm:p-5 xl:col-start-2 xl:row-start-2" aria-label="存进我的空间">
        <h2 class="font-display text-lg font-medium text-ink">存进我的空间</h2>
        <div>
          <label class="label" for="outline-title">作品标题</label>
          <input
            id="outline-title"
            v-model="title"
            class="input"
            maxlength="60"
            placeholder="给这份大纲起个名字"
            :disabled="pending !== null"
          />
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ink" :disabled="pending !== null" @click="savePractice()">
            <Save class="h-4 w-4" aria-hidden="true" />{{ practice ? '保存修改' : '存进我的空间' }}
          </button>
          <span v-if="dirty" class="chip bg-warn/10 text-warn">待保存</span>
          <span v-else-if="practice" class="chip bg-success/10 text-success">已保存</span>
        </div>
        <p v-if="conflict" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3 text-xs leading-5 text-ink-soft" role="alert">
          这份大纲在别处更新过，这次没存上；本地修改都还在。
          <button type="button" class="ml-1 rounded-sm underline" :disabled="pending !== null" @click="savePractice(true)">以本地为准覆盖</button>
        </p>
        <p class="text-xs leading-5 text-ink-faint">
          下次从
          <RouterLink to="/chinese/practices" class="underline">我的练习</RouterLink>
          打开继续改。
        </p>
      </section>

      <div class="order-2 min-w-0 space-y-4 xl:col-start-1 xl:row-start-1 xl:row-span-2">
        <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6" aria-label="提纲">
          <div class="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
            <div class="flex flex-wrap items-end gap-2">
              <div>
                <label for="outline-format-choice" class="label">AI 大纲风格</label>
                <select id="outline-format-choice" v-model="outlineMode" class="input h-10 min-w-28" :disabled="pending !== null">
                  <option value="guided">引导式</option>
                  <option value="reference">参考式</option>
                </select>
                <p class="mt-1.5 max-w-64 text-xs leading-5" :class="outlineMode === 'guided' ? 'text-ink-soft' : 'text-ink-faint'">
                  引导式：给引导性提示与追问，不直接给成段文字。
                </p>
                <p class="max-w-64 text-xs leading-5" :class="outlineMode === 'reference' ? 'text-ink-soft' : 'text-ink-faint'">
                  参考式：给可直接参考的要点句，落笔更快。
                </p>
              </div>
              <button type="button" class="btn-ghost h-10" :disabled="pending !== null || !draft.trim()" title="本地整理，不调用 AI" @click="buildFromDraft">
                <ListTree class="h-4 w-4" aria-hidden="true" />按草稿整理
              </button>
              <button type="button" class="btn-ink h-10" :disabled="pending !== null || (!topicText.trim() && !draft.trim())" @click="generateOutline">
                <Sparkles class="h-4 w-4" aria-hidden="true" />{{ pending === 'outline' ? 'AI 生成中…' : 'AI 生成大纲' }}
              </button>
              <button
                type="button"
                class="btn-ghost h-10"
                :disabled="pending !== null || !frameworkInput.thesis.trim() || !frameworkInput.points.length"
                @click="askFramework()"
              >
                <PenLine class="h-4 w-4" aria-hidden="true" />{{ pending === 'feedback' ? '点评中…' : '请 AI 评审' }}
              </button>
              <button type="button" class="btn-ghost min-h-10" :disabled="pending !== null || (!topicText.trim() && !doc.root.text.trim() && !draft.trim())" @click="askCoach">
                <MessageCircle class="h-4 w-4" aria-hidden="true" />问写作教练
              </button>
            </div>
            <span v-if="feedback" class="chip bg-success/10 text-success">已评审</span>
            <span v-else-if="doc.root.children.length" class="chip bg-warn/10 text-warn">待评审</span>
          </div>

          <div>
            <h2 class="font-display text-xl font-medium text-ink">思路草稿</h2>
            <p id="outline-format" class="mt-1 text-xs leading-6 text-ink-faint">首行论点，每行一个分论点</p>
          </div>
          <div>
            <label class="sr-only" for="outline-draft">草稿正文</label>
            <textarea
              id="outline-draft"
              v-model="draft"
              rows="5"
              class="input block resize-y !text-base sm:min-h-[11rem]"
              placeholder="中心论点&#10;分论点一&#10;分论点二"
              aria-describedby="outline-format outline-ocr-hint"
              :disabled="pending !== null"
            />
          </div>
          <div class="space-y-2">
            <OcrInput :target-key="topic?.id ?? 'flow-outline'" :disabled="pending !== null" @recognized="appendOcr" />
            <p id="outline-ocr-hint" class="text-xs leading-5 text-ink-faint">识别文字追加到草稿末尾。</p>
          </div>
          <WritingMaterialPicker v-if="!embedded" v-model="materialIds" :disabled="pending !== null" />

          <div class="flex flex-wrap items-center gap-1.5 border-t border-line pt-3" aria-label="点评图例">
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.good">亮点</span>
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.ok">合格</span>
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.warn">待调整</span>
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS.bad">需重写</span>
          </div>

          <div v-if="pendingOutline" class="flex flex-wrap items-center gap-2 rounded-xl border-l-2 border-chinese bg-chinese/[0.03] p-3.5" role="status">
            <p class="min-w-0 flex-1 text-sm leading-6 text-ink-soft">导图已改，仍用 AI 初稿替换？</p>
            <button type="button" class="btn-ghost h-8 px-2.5 text-xs" :disabled="pending !== null" @click="applyOutline(pendingOutline.outline)">用 AI 初稿</button>
            <button type="button" class="btn-ghost h-8 px-2.5 text-xs" :disabled="pending !== null" @click="pendingOutline = null">放弃</button>
          </div>

          <OutlineMindmap :doc="doc" :tones="tones" :selected-id="selectedId" @select="selectedId = $event" />
          <OutlineTreeEditor
            :doc="doc"
            :matched="matched"
            :selected-id="selectedId"
            :disabled="pending !== null"
            @change="doc = $event"
            @select="selectedId = $event"
          />
        </section>

        <section class="card min-w-0 p-4 sm:p-6" aria-label="AI 框架点评">
          <h2 class="font-display text-xl font-medium text-ink">AI 框架点评</h2>
          <p class="mt-1 text-xs leading-6 text-ink-faint">生成后自动评审一次</p>

          <div v-if="feedback" class="mt-4 space-y-3.5">
            <div class="rounded-xl bg-ink/[0.03] p-4">
              <p class="text-xs font-medium text-ink-soft">整体建议</p>
              <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ feedback.overall }}</p>
            </div>
            <p v-if="matchedCount" class="text-xs leading-5 text-ink-faint">{{ matchedCount }} 个节点的点评已标在节点行和导图上。</p>
            <p v-if="feedbackDrifted && unmatched.length" class="text-xs leading-5 text-ink-faint" role="status">点评提交后导图有过改动，改过的节点归在下面。</p>
            <div v-if="unmatched.length" class="rounded-xl border border-line p-4">
              <p class="text-xs font-medium text-ink-soft">对应修改前的版本</p>
              <div v-for="(entry, index) in unmatched" :key="index" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS[verdictTone(entry.verdict)]">{{ entry.verdict }}</span>
                  <p class="min-w-0 break-words text-xs leading-5 text-ink-faint">当时这段：{{ entry.anchor.slice(0, 40) || '（空）' }}</p>
                </div>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ entry.comment }}</p>
              </div>
            </div>
          </div>
          <p v-else class="mt-4 rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
            写好导图后点「请 AI 评审」
          </p>
        </section>

        <p v-if="pending" class="text-sm text-ink-faint" role="status">
          {{ pending === 'outline' ? 'AI 正在生成导图' : pending === 'feedback' ? 'AI 正在点评框架' : pending === 'save' ? '正在保存' : '正在打开' }}。草稿和导图都会保留。
        </p>
        <p v-if="notice" class="rounded-xl border-l-2 border-success bg-success/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="status">{{ notice }}</p>
        <p v-if="error" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">{{ error }}</p>
      </div>
    </div>
  </div>
</template>
