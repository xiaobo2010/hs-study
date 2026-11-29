<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Bot, Sparkles, Undo2 } from '@lucide/vue'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { coachDraft } from '@/components/coach/drafts'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import {
  composeWriteAssistPrompt,
  extractRevision,
  type WriteAssistMode,
  type WriteAssistScope,
} from './wenshuAi'
import { flowParaBody, type FlowAdoptRequest } from './compositionFlow'
import type { WenshuFlowPara } from './wenshuTypes'

const props = withDefaults(
  defineProps<{
    questionId: string
    topicText: string
    claim?: string
    intro: string
    paras: WenshuFlowPara[]
    outro: string
    disabled?: boolean
  }>(),
  { claim: '', disabled: false },
)

const emit = defineEmits<{
  adopt: [req: FlowAdoptRequest, done: (result: { ok: boolean; reason?: string }) => void]
  undo: []
}>()

const open = defineModel<boolean>('open', { default: false })
const store = useCoachStore()
const auth = useAuthStore()

interface ReplyOrigin {
  key: string
  user: string
  questionId: string
  mode: WriteAssistMode
  scope: WriteAssistScope
  paraIds: string[]
  body: string
  source: string
  conversationId: string | null
}

interface PendingSend extends ReplyOrigin {
  beforeIds: Set<string>
}

interface StagedReply {
  full: string
  draft: string
  confidence: 'marker' | 'fence' | 'none'
  stale: boolean
  origin: ReplyOrigin
}

const scope = ref<WriteAssistScope>('single')
const mode = ref<WriteAssistMode>('exemplar')
const singleId = ref('')
const multiIds = ref<string[]>([])
const hint = ref('')
const staged = ref<StagedReply | null>(null)
const draftText = ref('')
const pending = ref<PendingSend | null>(null)
const origins = new Map<string, ReplyOrigin>()
let disposed = false

const owner = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
const questionNow = computed(() => props.questionId || 'custom')
const singleLabel = computed(() => {
  const index = props.paras.findIndex((p) => p.id === singleId.value)
  return index >= 0 ? `主体段 ${index + 1}` : '本段'
})
const multiNums = computed(() =>
  props.paras.map((p, i) => (multiIds.value.includes(p.id) ? i + 1 : 0)).filter(Boolean).join('、'))
const scopeTitle = computed(() => {
  if (scope.value === 'full') return '全文'
  if (scope.value === 'multi') return `所选段落（${multiNums.value || '未选'}）`
  return singleLabel.value
})

const orderedMulti = computed(() => props.paras.filter((p) => multiIds.value.includes(p.id)).map((p) => p.id))
const canPrepare = computed(() => {
  if (props.disabled) return false
  if (scope.value === 'single') return Boolean(singleId.value)
  if (scope.value === 'multi') return orderedMulti.value.length > 0
  return true
})

const scopeKey = computed(() => {
  if (scope.value === 'single') return `para:${singleId.value || 'none'}`
  if (scope.value === 'multi') return `multi:${orderedMulti.value.join(',') || 'none'}`
  return 'full'
})

const contextKey = computed(() => `${owner.value}|${questionNow.value}|${scopeKey.value}`)

const context = computed<CoachContext>(() => ({
  subject: 'chinese',
  title: `作文写作助手 · ${questionNow.value} · ${scopeTitle.value}`,
  source: `wenshu:flow:${questionNow.value}:${scopeKey.value}`,
  content: props.topicText.slice(0, 500),
}))

const activeContextReady = computed(() => {
  const conv = store.activeConversation
  if (!conv || !conv.context) return false
  return (conv.context.source ?? '') === (context.value.source ?? '') && conv.context.title === context.value.title
})

const stagedTargetLabel = computed(() => {
  const origin = staged.value?.origin
  if (!origin) return ''
  if (origin.scope === 'full') return '全文'
  const nums = props.paras.map((p, i) => (origin.paraIds.includes(p.id) ? i + 1 : 0)).filter(Boolean).join('、')
  return origin.scope === 'single' ? `主体段 ${nums || '?'}` : `所选段落（${nums || '？'}）`
})

function resetTransient(): void {
  staged.value = null
  draftText.value = ''
  pending.value = null
}

watch(
  () => props.paras,
  () => {
    if (!props.paras.some((p) => p.id === singleId.value)) singleId.value = props.paras[0]?.id ?? ''
    multiIds.value = multiIds.value.filter((id) => props.paras.some((p) => p.id === id))
  },
  { immediate: true },
)

watch(contextKey, () => {
  resetTransient()
  hint.value = ''
})
watch(mode, () => {
  resetTransient()
  hint.value = ''
})
watch([() => props.topicText, () => props.claim], () => {
  resetTransient()
  origins.clear()
})
watch(owner, () => {
  resetTransient()
  hint.value = ''
})

onBeforeUnmount(() => {
  disposed = true
})

function toggleMulti(id: string): void {
  multiIds.value = multiIds.value.includes(id) ? multiIds.value.filter((x) => x !== id) : [...multiIds.value, id]
}

function paraSnippet(para: WenshuFlowPara, index: number): string {
  const head = `第${index + 1}段${para.mode === 'transition' ? '（过渡段）' : para.mode === 'slots' ? '（六格模板）' : ''}`
  if (para.mode === 'transition') {
    return `${head}：\n上文论点：${(para.slots['上文论点'] || '').trim() || '（未填）'}\n下文论点：${(para.slots['下文论点'] || '').trim() || '（未填）'}\n过渡句：${flowParaBody(para).trim() || '（未填）'}`
  }
  return `${head}：\n${flowParaBody(para).trim() || '（未写）'}`
}

function targetText(atScope: WriteAssistScope, ids: readonly string[]): string {
  const rows: string[] = []
  if (atScope === 'full') {
    rows.push(`开头：${props.intro.trim() || '（未写）'}`)
    props.paras.forEach((para, index) => rows.push(paraSnippet(para, index)))
    rows.push(`结尾：${props.outro.trim() || '（未写）'}`)
    return rows.join('\n')
  }
  props.paras.forEach((para, index) => {
    if (ids.includes(para.id)) rows.push(paraSnippet(para, index))
  })
  return rows.join('\n')
}

function targetLabel(atScope: WriteAssistScope, ids: readonly string[]): string {
  if (atScope === 'full') return '全文（开头＋主体＋结尾）'
  const nums = props.paras.map((p, i) => (ids.includes(p.id) ? i + 1 : 0)).filter(Boolean).join('、')
  return atScope === 'single' ? `要写的这一段（主体段 ${nums}）与上下文逻辑` : `要写的这几段（主体段 ${nums}）与上下文逻辑`
}

function snapshotTargets(): { scope: WriteAssistScope; ids: string[] } {
  if (scope.value === 'single') return { scope: 'single', ids: singleId.value ? [singleId.value] : [] }
  if (scope.value === 'multi') return { scope: 'multi', ids: orderedMulti.value }
  return { scope: 'full', ids: [] }
}

function prepare(): void {
  if (!canPrepare.value || store.isActiveBusy || disposed) return
  if (!activeContextReady.value) {
    hint.value = '会话还没就绪，稍等一下再填，没有发出任何请求'
    return
  }
  const target = snapshotTargets()
  const draft = store.activeId ? coachDraft(store, store.activeId) : null
  if (!draft) {
    hint.value = '会话还没就绪，稍等一下再试'
    return
  }
  const request = mode.value === 'exemplar'
    ? `请给「${targetLabel(target.scope, target.ids)}」写${target.scope === 'single' ? '一段' : target.scope === 'multi' ? '几段' : '一篇'}范文。`
    : `请给「${targetLabel(target.scope, target.ids)}」写作帮助。`
  draft.text = [draft.text.trimEnd(), request].filter(Boolean).join('\n\n')
  hint.value = '写作请求已填好，点发送才会请求 AI，不点不消耗。'
}

function beforeSend(text: string): string | false {
  if (props.disabled || disposed) return false
  if (!activeContextReady.value) {
    hint.value = '会话还没就绪，未发出，草稿已保留'
    return false
  }
  const target = snapshotTargets()
  if ((target.scope === 'single' || target.scope === 'multi') && !target.ids.length) {
    hint.value = '先选要写的段落'
    return false
  }
  const body = targetText(target.scope, target.ids)
  if (!body.trim()) {
    hint.value = '原文为空，先写一点'
    return false
  }
  const plan = composeWriteAssistPrompt({
    mode: mode.value,
    scope: target.scope,
    topicText: props.topicText,
    claim: props.claim,
    targetLabel: targetLabel(target.scope, target.ids),
    target: body,
    question: text,
  })
  if (plan.needsConfirm) {
    hint.value = '原文超长未发出，请精简'
    return false
  }
  if (plan.prompt.length > plan.limit) {
    hint.value = '超字数未发出，请精简'
    return false
  }
  hint.value = plan.referenceTruncated ? '上下文已截短，原稿完整' : ''
  const conv = store.activeConversation
  const convId = conv?.id ?? null
  if (!convId) {
    hint.value = '会话还没就绪，未发出，草稿已保留'
    return false
  }
  const beforeIds = new Set((conv?.messages ?? []).filter((m) => m.role === 'assistant').map((m) => m.id))
  pending.value = {
    key: contextKey.value,
    user: owner.value,
    questionId: questionNow.value,
    mode: mode.value,
    scope: target.scope,
    paraIds: target.ids,
    body,
    source: context.value.source ?? '',
    conversationId: convId,
    beforeIds,
  }
  return plan.prompt
}

function originMatchesNow(origin: ReplyOrigin): boolean {
  return origin.key === contextKey.value
    && origin.user === owner.value
    && origin.questionId === questionNow.value
    && origin.source === (context.value.source ?? '')
}

function stage(full: string, origin: ReplyOrigin): void {
  const extracted = extractRevision(full, origin.mode === 'exemplar' ? 'exemplar' : 'rewrite')
  const stale = origin.body !== targetText(origin.scope, origin.paraIds)
  staged.value = {
    full: extracted.full,
    draft: extracted.draft,
    confidence: extracted.confidence,
    stale,
    origin,
  }
  draftText.value = extracted.draft
  if (extracted.confidence === 'none') hint.value = ''
  else if (stale) hint.value = '原文已改动，采纳前请核对'
  else hint.value = ''
}

function rememberOrigin(messageId: string, convId: string | null, origin: ReplyOrigin): void {
  if (!convId || !messageId) return
  origins.set(`${convId}:${messageId}`, origin)
}

function findAssistantMessage(full: string): { id: string; conversationId: string } | null {
  const conv = store.activeConversation
  if (!conv) return null
  const list = [...(conv.messages ?? [])].reverse()
  const hit = list.find((m) => m.role === 'assistant' && m.status === 'done' && m.content === full)
  return hit ? { id: hit.id, conversationId: conv.id } : null
}

function onSuggest(full: string): void {
  if (disposed || !full.trim()) return
  const required = context.value
  const conv = store.activeConversation
  if (!conv || !conv.context || (conv.context.source ?? '') !== (required.source ?? '') || conv.context.title !== required.title) {
    hint.value = '这条回复不属于当前目标，没有暂存'
    return
  }
  const message = findAssistantMessage(full)
  if (!message || message.conversationId !== conv.id) {
    hint.value = '找不到这条回复的来源会话，未暂存；请对当前目标重新生成'
    return
  }
  const activePending = pending.value
  const pendingUsable = activePending
    && activePending.key === contextKey.value
    && activePending.user === owner.value
    && activePending.questionId === questionNow.value
    && activePending.conversationId === message.conversationId
    && message.conversationId === conv.id
    && !activePending.beforeIds.has(message.id)
    && originMatchesNow(activePending)
  if (activePending && pendingUsable) {
    rememberOrigin(message.id, message.conversationId, activePending)
    stage(full, activePending)
    pending.value = null
    return
  }
  const known = origins.get(`${message.conversationId}:${message.id}`)
  if (known && originMatchesNow(known)) {
    stage(full, known)
    return
  }
  hint.value = '这条回复的写法与目标段落无法确认，未暂存；请对当前目标重新生成'
}

function onSent(ok: boolean): void {
  if (disposed) return
  const activePending = pending.value
  if (!activePending || activePending.user !== owner.value) return
  if (!ok) {
    hint.value = '发送失败，草稿已保留'
    return
  }
  if (!activePending.conversationId) activePending.conversationId = store.activeConversation?.id ?? null
}

const latestAssistant = computed(() => {
  const conv = store.activeConversation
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
  if (activePending.key !== contextKey.value || activePending.user !== owner.value) return
  if (activePending.questionId !== questionNow.value) return
  if (activePending.conversationId !== message.conversationId) return
  if (activePending.beforeIds.has(message.id)) return
  if (message.status === 'done' && message.content.trim()) {
    rememberOrigin(message.id, message.conversationId, activePending)
    stage(message.content, activePending)
    pending.value = null
  } else if (message.status === 'error' || message.status === 'aborted') {
    hint.value = message.status === 'error' ? 'AI 回复失败，可重试' : 'AI 回复已中断'
    pending.value = null
  }
})

function adopt(): void {
  const s = staged.value
  if (!s || s.origin.mode !== 'exemplar' || !draftText.value.trim()) return
  if (!originMatchesNow(s.origin)) {
    hint.value = '这条暂存的回复不属于当前目标，未采纳；请对当前目标重新生成'
    return
  }
  const req: FlowAdoptRequest = { scope: s.origin.scope, paraIds: s.origin.paraIds, text: draftText.value.trim() }
  emit('adopt', req, (result) => {
    hint.value = result.ok ? '已采纳到对应段落，可「恢复采纳前」' : result.reason || '没有采纳，原文未动'
  })
}

function undo(): void {
  emit('undo')
  hint.value = '已恢复采纳前内容'
}

function clearStaged(): void {
  staged.value = null
  draftText.value = ''
  hint.value = ''
  pending.value = null
}
</script>

<template>
  <section class="card min-w-0 p-3.5 sm:p-4" aria-label="AI 写作助手" data-testid="flow-ai-assist">
    <div class="flex flex-wrap items-center gap-2">
      <b class="text-sm font-medium text-ink"><Bot class="mr-1 inline h-4 w-4 text-chinese" aria-hidden="true" />AI 写作助手</b>
      <span class="chip border border-chinese/25 text-chinese">内嵌在写作页</span>
      <span class="chip border border-line text-ink-soft">不会自动发送</span>
      <button type="button" class="btn-ghost ml-auto h-8 px-2.5 text-xs" :aria-expanded="open" @click="open = !open">
        {{ open ? '收起助手' : '打开助手' }}
      </button>
    </div>

    <template v-if="open">
      <details class="mt-3 rounded-xl border border-line/70 px-3 py-2">
        <summary class="cursor-pointer text-xs leading-6 text-ink-faint">
          写作设置 · {{ scopeTitle }} · {{ mode === 'exemplar' ? '范文' : '写作帮助' }}
        </summary>
        <div class="mt-3 flex flex-wrap items-start gap-x-5 gap-y-2 border-t border-line pt-3">
          <div>
            <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">写哪部分</p>
            <div class="mt-1.5 flex flex-wrap items-center gap-1.5">
              <button
                v-for="x in ([['single', '单段落'], ['multi', '多段落'], ['full', '全文']] as const)"
                :key="x[0]"
                type="button"
                class="chip border"
                :class="scope === x[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
                :aria-pressed="scope === x[0]"
                @click="scope = x[0]"
              >{{ x[1] }}</button>
            </div>
          </div>
          <div>
            <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">写成什么</p>
            <div class="mt-1.5 flex flex-wrap items-center gap-1.5">
              <button
                v-for="x in ([['exemplar', '范文'], ['help', '写作帮助']] as const)"
                :key="x[0]"
                type="button"
                class="chip border"
                :class="mode === x[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
                :aria-pressed="mode === x[0]"
                @click="mode = x[0]"
              >{{ x[1] }}</button>
            </div>
          </div>
          <div v-if="scope === 'single'" class="min-w-40">
            <label for="flow-ai-single" class="text-xs font-medium tracking-[0.12em] text-ink-faint">目标段落</label>
            <select id="flow-ai-single" v-model="singleId" class="input mt-1.5 h-9 min-w-40 !text-xs">
              <option value="" disabled>选一段</option>
              <option v-for="(para, index) in paras" :key="para.id" :value="para.id">
                主体段 {{ index + 1 }}{{ para.mode === 'transition' ? '（过渡）' : para.mode === 'slots' ? '（六格）' : '' }}
              </option>
            </select>
          </div>
        </div>

        <div v-if="scope === 'multi'" class="mt-3">
          <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">勾选要写的段落（可多选）</p>
          <div class="mt-1.5 flex flex-wrap gap-1.5">
            <label
              v-for="(para, index) in paras"
              :key="para.id"
              class="chip cursor-pointer border"
              :class="multiIds.includes(para.id) ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            >
              <input
                type="checkbox"
                class="sr-only"
                :checked="multiIds.includes(para.id)"
                @change="toggleMulti(para.id)"
              />
              主体段 {{ index + 1 }}
            </label>
          </div>
          <p v-if="!paras.length" class="mt-1.5 text-xs leading-5 text-ink-faint">还没有主体段，先在下面加一段。</p>
        </div>

        <div class="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" class="btn-ink h-9" :disabled="!canPrepare || store.isActiveBusy" @click="prepare">
            <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />填入写作请求（不自动发送）
          </button>
          <span class="text-xs leading-5 text-ink-faint">请求会带上题目、目标段落与过渡的上下文逻辑，点发送才请求 AI。</span>
        </div>
      </details>

      <div class="mt-3 h-[24rem] min-h-0 overflow-hidden rounded-2xl border border-line sm:h-[26rem]">
        <CoachPanel
          :key="contextKey"
          variant="embed"
          :context="context"
          suggestable
          wide
          :before-send="beforeSend"
          @suggest="onSuggest"
          @sent="onSent"
        />
      </div>

      <p v-if="hint" class="mt-2 text-xs leading-6 text-warn" role="status">{{ hint }}</p>

      <section v-if="staged" class="mt-3 rounded-2xl border border-chinese/25 bg-chinese/[0.03] p-3.5" aria-label="AI 回复暂存">
        <div class="flex flex-wrap items-baseline gap-2">
          <b class="text-sm font-medium text-ink">AI 回复已暂存</b>
          <span class="chip border border-chinese/25 text-chinese">{{ staged.origin.mode === 'exemplar' ? (staged.confidence === 'none' ? '未识别范文正文' : '已识别范文正文') : '写作帮助 · 只读' }}</span>
          <span v-if="staged.stale" class="chip border border-warn/30 bg-warn/[0.06] text-warn">基于发送时的旧稿</span>
          <button type="button" class="btn-ghost ml-auto h-8" @click="clearStaged">丢弃</button>
        </div>

        <template v-if="staged.origin.mode === 'exemplar' && staged.confidence !== 'none' && staged.draft.trim()">
          <details class="mt-2">
            <summary class="cursor-pointer text-xs text-ink-soft">查看 AI 完整回复</summary>
            <p class="mt-2 max-h-56 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
          </details>
          <label for="flow-ai-draft" class="mt-2 block text-xs font-medium text-ink-soft">待采纳范文（可编辑）</label>
          <textarea id="flow-ai-draft" v-model="draftText" rows="5" class="input mt-2 block resize-y !text-base" placeholder="AI 范文，可编辑" />
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink h-9 disabled:opacity-40" :disabled="!draftText.trim() || disabled" @click="adopt">
              <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />采纳到{{ stagedTargetLabel }}
            </button>
            <button type="button" class="btn-ghost h-9" :disabled="disabled" @click="undo">
              <Undo2 class="h-3.5 w-3.5" aria-hidden="true" />恢复采纳前
            </button>
          </div>
          <p class="mt-2 text-xs leading-6 text-ink-faint">点「采纳」才改正文；目标是发送时选的段落，改过选择或换了题目就不会误贴。</p>
        </template>
        <template v-else>
          <p class="mt-2 max-h-64 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
          <p class="mt-2 text-xs leading-6 text-ink-faint">{{ staged.origin.mode === 'exemplar' ? '未识别出独立范文，仅可阅读或复制。' : '写作帮助只作参考，不直接改正文。' }}</p>
        </template>
      </section>
    </template>
  </section>
</template>
