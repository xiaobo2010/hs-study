<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowUp, ListTree, MessageCircle, PenLine, Plus, Sparkles, Trash2 } from '@lucide/vue'
import { fetchFrameworkFeedback, fetchOutline } from '@/api/chinese'
import type { CompositionOutline } from '@/mock/types'
import OcrInput from './ChineseOcrInput.vue'
import {
  feedbackFromApi,
  makeBindings,
  TONE_CHIP_CLASS,
  verdictTone,
  type FeedbackState,
  type MindmapDoc,
} from './outlineMindmap'
import { appendRecognizedText, writingErrorText } from './writingDraft'
import { askCoachStructure } from './wenshuCoach'
import { showToast } from './wenshuStore'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import {
  addOutlineItem,
  docFromOutlineDraft,
  docFromOutlineSections,
  feedbackForOutline,
  hasOutlineContent,
  moveOutlineItem,
  outlineFrameworkInput,
  outlineItems,
  OUTLINE_ITEM_TYPES,
  removeOutlineItem,
  updateOutlineItemText,
  updateOutlineItemType,
  type FlowOutlineItem,
  type OutlineItemType,
} from './flowOutline'

const props = withDefaults(
  defineProps<{ topicText?: string; claim?: string; questionId?: string; disabled?: boolean }>(),
  { topicText: '', claim: '', questionId: '', disabled: false },
)
const doc = defineModel<MindmapDoc>('doc', { required: true })
const draft = defineModel<string>('draft', { default: '' })
const feedback = defineModel<FeedbackState | null>('feedback', { default: null })

const route = useRoute()
const outlineMode = ref<'guided' | 'reference'>('guided')
const pending = ref<'outline' | 'feedback' | null>(null)
const pendingOutline = ref<MindmapDoc | null>(null)
const error = ref('')
const notice = ref('')
const itemErrors = ref<Record<string, string>>({})
let alive = true
let generation = 0

const items = computed(() => outlineItems(doc.value))
const feedbackMatch = computed(() => feedbackForOutline(doc.value, feedback.value))
const input = computed(() => outlineFrameworkInput(doc.value))
const hasContent = computed(() => hasOutlineContent(doc.value))

onBeforeUnmount(() => {
  alive = false
  generation += 1
})

watch(() => props.questionId, () => {
  generation += 1
  pending.value = null
  pendingOutline.value = null
  error.value = ''
  notice.value = ''
  itemErrors.value = {}
})

function snapshot(): string {
  return JSON.stringify([doc.value, draft.value, props.topicText])
}

function textError(item: FlowOutlineItem): string {
  return itemErrors.value[item.id] ?? ''
}

function confirmReplace(message: string): boolean {
  if (!hasContent.value) return true
  return window.confirm(message)
}

function replaceDoc(next: MindmapDoc, message: string): boolean {
  if (!confirmReplace('替换当前提纲条目？现有条目会被 AI 结果换掉；写作正文不会动。点「取消」保留当前提纲。')) return false
  doc.value = next
  feedback.value = null
  pendingOutline.value = null
  notice.value = message
  error.value = ''
  return true
}

function appendOcr(text: string): void {
  if (pending.value || props.disabled) return
  draft.value = appendRecognizedText(draft.value, text)
}

function buildFromDraft(): void {
  if (pending.value || !draft.value.trim()) return
  if (!confirmReplace('按草稿重排提纲会替换当前条目（写作正文不动），确定吗？')) return
  const built = docFromOutlineDraft(draft.value, doc.value.title)
  if (built.error || !built.changed) {
    error.value = built.error || '草稿没有可整理的条目'
    return
  }
  doc.value = built.doc
  feedback.value = null
  pendingOutline.value = null
  notice.value = '已按草稿排成条目，可继续改'
  showToast('已按草稿整理提纲')
}

function applyGenerated(next: MindmapDoc | null): void {
  if (!next) return
  replaceDoc(next, 'AI 提纲已带入，可逐条修改')
}

async function generateOutline(): Promise<void> {
  if (pending.value || props.disabled) return
  if (!props.topicText.trim() && !draft.value.trim()) {
    showToast('先填题面或写两句提纲草稿')
    return
  }
  pending.value = 'outline'
  error.value = ''
  notice.value = ''
  pendingOutline.value = null
  const ticket = generation
  const before = snapshot()
  try {
    const result: CompositionOutline = await fetchOutline({
      topicText: props.topicText.trim() || undefined,
      mode: outlineMode.value,
      thesis: draft.value.trim() || undefined,
    })
    if (!alive || ticket !== generation) return
    const next = docFromOutlineSections(result.title, result.sections)
    if (snapshot() !== before) {
      pendingOutline.value = next
      notice.value = 'AI 生成期间提纲有改动，仍要用 AI 初稿替换吗？'
      return
    }
    applyGenerated(next)
  } catch (err) {
    if (!alive || ticket !== generation) return
    error.value = `AI 生成失败：${writingErrorText(err)}`
  } finally {
    if (alive && ticket === generation) pending.value = null
  }
}

async function askFramework(): Promise<void> {
  if (pending.value || props.disabled) return
  if (!input.value.thesis.trim() || !input.value.points.length) {
    showToast('先写中心论点和至少一条正文提纲')
    return
  }
  pending.value = 'feedback'
  error.value = ''
  notice.value = ''
  const ticket = generation
  const bindings = makeBindings(doc.value)
  try {
    const result = await fetchFrameworkFeedback({
      topicText: props.topicText.trim() || undefined,
      thesis: input.value.thesis,
      points: input.value.points,
      evidences: [],
    })
    if (!alive || ticket !== generation) return
    feedback.value = feedbackFromApi(result, bindings)
    notice.value = 'AI 框架点评已更新，改过的条目会单独列出'
  } catch (err) {
    if (!alive || ticket !== generation) return
    error.value = `AI 点评失败：${writingErrorText(err)}`
  } finally {
    if (alive && ticket === generation) pending.value = null
  }
}

function askCoach(): void {
  const lines = items.value.map((item) => `${item.type}：${item.text.trim() || '（空）'}`)
  askCoachStructure(`作文题目与要求：${props.topicText.trim() || '未填写'}\n提纲条目：\n${lines.join('\n')}`, route.fullPath)
}

async function addItem(type: OutlineItemType): Promise<void> {
  if (pending.value || props.disabled) return
  const result = addOutlineItem(doc.value, type)
  if (result.error) {
    showToast(result.error)
    return
  }
  if (result.changed) doc.value = result.doc
  const id = result.id
  if (id) {
    notice.value = type === '中心论点' ? '中心论点在第一条，直接写判断。' : `已新增${type}，写清这一条要论什么。`
    await nextTick()
    const el = document.getElementById(`flow-outline-item-${id}`)
    el?.scrollIntoView({ block: 'nearest' })
    el?.focus({ preventScroll: true })
  }
}

function onTextInput(item: FlowOutlineItem, value: string): void {
  if (props.disabled) return
  const result = updateOutlineItemText(doc.value, item.id, value)
  if (result.error) {
    itemErrors.value = { ...itemErrors.value, [item.id]: result.error }
    return
  }
  const nextErrors = { ...itemErrors.value }
  delete nextErrors[item.id]
  itemErrors.value = nextErrors
  if (result.changed) doc.value = result.doc
}

function onTypeChange(item: FlowOutlineItem, value: string): void {
  if (props.disabled || item.root) return
  const type = OUTLINE_ITEM_TYPES.find((option) => option === value)
  if (!type) return
  const result = updateOutlineItemType(doc.value, item.id, type)
  if (result.error) {
    showToast(result.error)
    return
  }
  if (result.changed) {
    doc.value = result.doc
    showToast(`已改为${type}`)
  }
}

function moveItem(item: FlowOutlineItem, delta: number): void {
  if (pending.value || props.disabled || item.root) return
  const result = moveOutlineItem(doc.value, item.id, delta)
  if (result.changed) doc.value = result.doc
}

function dropItem(item: FlowOutlineItem): void {
  if (pending.value || props.disabled) return
  const warning = item.root
    ? '清空中心论点？其余条目和写作正文会保留。'
    : item.childCount
      ? '这条还带着旧版子节点，删除会一起删掉。确定删除？'
      : item.text.trim()
        ? '这条提纲有内容，删除后不保留。确定删除？'
        : ''
  if (warning && !window.confirm(warning)) return
  const result = removeOutlineItem(doc.value, item.id)
  if (result.error) {
    showToast(result.error)
    return
  }
  if (result.changed) {
    doc.value = result.doc
    feedback.value = null
  }
}

function feedbackOf(item: FlowOutlineItem): { verdict: string; comment: string; tone: 'good' | 'ok' | 'warn' | 'bad' } | null {
  return feedbackMatch.value.matched[item.id] ?? null
}

const centerFilled = computed(() => Boolean(items.value.find((item) => item.root)?.text.trim()))
</script>

<template>
  <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6" aria-label="二、列提纲">
    <div class="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
      <div>
        <h2 class="font-display text-xl font-medium text-ink">二、列提纲</h2>
        <p class="mt-1 text-xs leading-6 text-ink-faint">一条一个论点，按顺序写；中心论点固定第一条，其余可上下调序。</p>
      </div>
      <div class="flex flex-wrap items-end gap-2">
        <div>
          <label for="flow-outline-mode" class="label">AI 大纲风格</label>
          <select id="flow-outline-mode" v-model="outlineMode" class="input h-10 min-w-24" :disabled="pending !== null || disabled">
            <option value="guided">引导式</option>
            <option value="reference">参考式</option>
          </select>
          <p class="mt-1 max-w-64 text-xs leading-5" :class="outlineMode === 'guided' ? 'text-ink-soft' : 'text-ink-faint'">
            引导式：给引导性提示与追问，不直接给成段文字。
          </p>
          <p class="max-w-64 text-xs leading-5" :class="outlineMode === 'reference' ? 'text-ink-soft' : 'text-ink-faint'">
            参考式：给可直接参考的要点句，落笔更快。
          </p>
        </div>
        <button type="button" class="btn-ghost h-10" :disabled="pending !== null || disabled" @click="askCoach">
          <MessageCircle class="h-4 w-4" aria-hidden="true" />问写作教练
        </button>
        <button
          type="button"
          class="btn-ghost h-10"
          :disabled="pending !== null || disabled || !input.thesis.trim() || !input.points.length"
          @click="askFramework"
        >
          <PenLine class="h-4 w-4" aria-hidden="true" />{{ pending === 'feedback' ? '点评中…' : '请 AI 评审' }}
        </button>
        <button
          type="button"
          class="btn-ink h-10"
          :disabled="pending !== null || disabled || (!topicText.trim() && !draft.trim())"
          @click="generateOutline"
        >
          <Sparkles class="h-4 w-4" aria-hidden="true" />{{ pending === 'outline' ? 'AI 生成中…' : 'AI 生成提纲' }}
        </button>
      </div>
    </div>

    <div>
      <label for="flow-outline-draft" class="label">思路草稿（首行中心论点，每行一条）</label>
      <textarea
        id="flow-outline-draft"
        v-model="draft"
        rows="4"
        class="input block resize-y !text-base"
        placeholder="中心论点&#10;分论点一&#10;分论点二"
        :disabled="pending !== null || disabled"
      />
      <div class="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" class="btn-ghost h-9" :disabled="pending !== null || disabled || !draft.trim()" @click="buildFromDraft">
          <ListTree class="h-4 w-4" aria-hidden="true" />按草稿排成条目
        </button>
        <span class="text-xs leading-5 text-ink-faint">本地整理，不调用 AI。</span>
      </div>
      <div class="mt-2 space-y-2">
        <OcrInput :target-key="questionId || 'flow-outline'" :disabled="pending !== null || disabled" @recognized="appendOcr" />
        <p class="text-xs leading-5 text-ink-faint">拍照识别会追加到草稿末尾。</p>
      </div>
    </div>

    <div v-if="pendingOutline" class="flex flex-wrap items-center gap-2 rounded-xl border-l-2 border-chinese bg-chinese/[0.03] p-3.5" role="status">
      <p class="min-w-0 flex-1 text-sm leading-6 text-ink-soft">提纲在 AI 生成期间又改过，仍用 AI 初稿替换？</p>
      <button type="button" class="btn-ghost h-8 px-2.5 text-xs" :disabled="pending !== null || disabled" @click="applyGenerated(pendingOutline)">用 AI 初稿</button>
      <button type="button" class="btn-ghost h-8 px-2.5 text-xs" :disabled="pending !== null" @click="pendingOutline = null">放弃</button>
    </div>

    <div class="space-y-3">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <b class="font-display text-lg font-medium text-ink">提纲条目</b>
        <span class="text-xs tabular-nums text-ink-faint">{{ items.length }} 条</span>
      </div>

      <article
        v-for="(item, index) in items"
        :id="`flow-outline-item-${item.id}`"
        :key="item.id"
        tabindex="-1"
        class="rounded-2xl border border-line bg-surface p-3.5 outline-none transition-colors focus-visible:border-chinese/50 sm:p-4"
        :data-testid="`flow-outline-item-${index + 1}`"
      >
        <div class="flex flex-wrap items-center gap-1.5">
          <b class="text-sm font-medium text-ink">{{ item.root ? '中心论点' : `第 ${index} 条` }}</b>
          <span class="chip h-6 px-2 text-2xs text-ink-faint">{{ item.text.length }} 字</span>
          <div class="ml-auto flex flex-wrap items-center gap-1">
            <label :for="`flow-outline-type-${item.id}`" class="sr-only">{{ item.root ? '中心论点' : '条目类型' }}</label>
            <select
              :id="`flow-outline-type-${item.id}`"
              class="input h-8 min-w-20 px-2 text-xs"
              :value="item.type"
              :disabled="disabled || pending !== null || item.root"
              @change="onTypeChange(item, ($event.target as HTMLSelectElement).value)"
            >
              <option v-for="type in OUTLINE_ITEM_TYPES" :key="type" :value="type" :disabled="!item.root && type === '中心论点'">{{ type }}</option>
            </select>
            <button
              type="button"
              class="tree-tool"
              :disabled="disabled || pending !== null || item.root || index === 0"
              :aria-label="`上移${item.root ? '中心论点' : `第 ${index} 条`}`"
              @click="moveItem(item, -1)"
            ><ArrowUp class="h-3.5 w-3.5" /></button>
            <button
              type="button"
              class="tree-tool"
              :disabled="disabled || pending !== null || item.root || index === items.length - 1"
              :aria-label="`下移${item.root ? '中心论点' : `第 ${index} 条`}`"
              @click="moveItem(item, 1)"
            ><ArrowDown class="h-3.5 w-3.5" /></button>
            <button
              type="button"
              class="tree-tool text-danger/80"
              :disabled="disabled || pending !== null"
              :aria-label="`删除${item.root ? '中心论点' : `第 ${index} 条`}`"
              @click="dropItem(item)"
            ><Trash2 class="h-3.5 w-3.5" /></button>
          </div>
        </div>

        <label :for="`flow-outline-text-${item.id}`" class="sr-only">{{ item.root ? '中心论点' : `第 ${index} 条提纲` }}</label>
        <textarea
          :id="`flow-outline-text-${item.id}`"
          :value="item.text"
          :rows="item.root ? 2 : 3"
          class="input mt-2 block resize-y !text-base"
          :class="textError(item) ? '!border-danger/50' : ''"
          :placeholder="item.root ? '一句话说清中心判断' : item.type === '方法论' ? '这一层用什么方法推进论证' : item.type === '总结' ? '收束到哪句判断' : '这一条要论什么，和上一条怎么接'"
          :disabled="disabled || pending !== null"
          @input="onTextInput(item, ($event.target as HTMLTextAreaElement).value)"
        />
        <p v-if="textError(item)" class="mt-1 text-2xs leading-5 text-danger" role="alert">{{ textError(item) }}</p>
        <p v-if="item.childCount" class="mt-1 text-2xs leading-5 text-warn">
          这条还带着旧版 {{ item.childCount }} 个子节点，会原样保留；需要逐条改可先按草稿重新排。
        </p>
        <div v-if="feedbackOf(item)" class="mt-2 rounded-xl bg-ink/[0.03] p-3">
          <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS[feedbackOf(item)!.tone]">{{ feedbackOf(item)!.verdict }}</span>
          <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ feedbackOf(item)!.comment }}</p>
        </div>
      </article>

      <p v-if="!items.length" class="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
        还没有提纲条目，从下面「新增」开始。
      </p>
    </div>

    <div class="flex flex-wrap items-center gap-2 border-t border-line pt-4" aria-label="新增提纲条目">
      <span class="text-xs font-medium tracking-[0.12em] text-ink-faint">新增</span>
      <button type="button" class="btn-ghost h-9" :disabled="disabled || pending !== null" @click="addItem('分论点')">
        <Plus class="h-3.5 w-3.5" aria-hidden="true" />分论点
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="disabled || pending !== null" @click="addItem('方法论')">
        <Plus class="h-3.5 w-3.5" aria-hidden="true" />方法论
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="disabled || pending !== null" @click="addItem('总结')">
        <Plus class="h-3.5 w-3.5" aria-hidden="true" />总结
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="disabled || pending !== null || centerFilled" @click="addItem('中心论点')">
        <Plus class="h-3.5 w-3.5" aria-hidden="true" />中心论点
      </button>
      <span class="text-2xs leading-5 text-ink-faint">中心论点固定第一条；已有内容时直接改，不再新增。</span>
    </div>

    <ChineseOvenLoader v-if="pending" />
    <p v-if="pending" class="text-sm text-ink-faint" role="status">
      {{ pending === 'outline' ? 'AI 正在生成提纲' : 'AI 正在点评框架' }}。草稿和条目都会保留。
    </p>
    <p v-if="notice" class="rounded-xl border-l-2 border-success bg-success/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="status">{{ notice }}</p>
    <p v-if="error" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
      {{ error }}
      <button type="button" class="ml-1 rounded-sm underline" :disabled="pending !== null" @click="error = ''">知道了</button>
    </p>

    <section v-if="feedback" class="border-t border-line pt-4" aria-label="AI 框架点评">
      <div class="rounded-xl bg-ink/[0.03] p-4">
        <p class="text-xs font-medium text-ink-soft">整体建议</p>
        <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ feedback.overall }}</p>
      </div>
      <div v-if="feedbackMatch.unmatched.length" class="mt-3 rounded-xl border border-line p-4">
        <p class="text-xs font-medium text-ink-soft">对应修改前的版本</p>
        <div v-for="(entry, index) in feedbackMatch.unmatched" :key="index" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
          <div class="flex flex-wrap items-center gap-2">
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS[verdictTone(entry.verdict)]">{{ entry.verdict }}</span>
            <p class="min-w-0 break-words text-xs leading-5 text-ink-faint">当时这条：{{ entry.anchor.slice(0, 40) || '（空）' }}</p>
          </div>
          <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ entry.comment }}</p>
        </div>
      </div>
    </section>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
