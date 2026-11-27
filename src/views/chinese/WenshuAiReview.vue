<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Sparkles, Undo2 } from 'lucide-vue-next'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { coachDraft } from '@/components/coach/drafts'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import { copyText } from './wenshuStore'
import {
  AI_PROMPT_LIMIT,
  composeReviewPrompt,
  extractRevision,
  shouldPrefillReviewDraft,
  type ReviewMode,
} from './wenshuAi'

const props = withDefaults(defineProps<{
  context: CoachContext
  body: string
  reference: string
  mode: ReviewMode
  contextKey: string
  initialPrompt?: string
  adoptLabel?: string
  canSave?: boolean
  canUndo?: boolean
  drawer?: boolean
}>(), {
  initialPrompt: '请先评价，再给一版修改稿。',
  adoptLabel: '采纳到编辑框',
  canSave: false,
  canUndo: false,
  drawer: false,
})

const emit = defineEmits<{
  adopt: [text: string]
  undo: []
  save: [text: string]
  reset: []
}>()

const store = useCoachStore()
const auth = useAuthStore()

interface PendingSend {
  key: string
  user: string
  body: string
  conversationId: string | null
  beforeIds: Set<string>
}

interface DrawerArm {
  key: string
  body: string
  conversationId: string
  beforeIds: Set<string>
}

interface StagedRevision {
  full: string
  draft: string
  confidence: 'marker' | 'fence' | 'none'
  stale: boolean
  at: number
}

const hint = ref('')
const staged = ref<StagedRevision | null>(null)
const draftText = ref('')
const pending = ref<PendingSend | null>(null)
const drawerArm = ref<DrawerArm | null>(null)
const prefillKey = ref('')
let disposed = false

const owner = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
const drawerOpen = computed(() => store.drawerOpen)
const canReplace = computed(() => Boolean(staged.value && staged.value.confidence !== 'none' && staged.value.draft.trim()))
const confidenceLabel = computed(() => {
  if (staged.value?.confidence === 'marker') return '已识别独立修改稿'
  if (staged.value?.confidence === 'fence') return '已识别代码块修改稿'
  return '未识别独立修改稿'
})

function clearStaged(): void {
  staged.value = null
  draftText.value = ''
  hint.value = ''
  pending.value = null
  drawerArm.value = null
  if (props.drawer) armDrawer(true)
}

function resetForContext(): void {
  clearStaged()
  prefillKey.value = ''
  emit('reset')
}

watch(() => props.contextKey, resetForContext)
watch(owner, () => {
  clearStaged()
  prefillKey.value = ''
  emit('reset')
})
watch(() => props.body, () => {
  if (!staged.value) hint.value = ''
})

function armDrawer(force = false): void {
  if (!props.drawer) return
  const conv = store.activeConversation
  if (!conv || conv.loaded === false) return
  if (conv.context?.source !== props.context.source) return
  if (!force && drawerArm.value?.key === props.contextKey && drawerArm.value.conversationId === conv.id) return
  drawerArm.value = {
    key: props.contextKey,
    body: props.body.trim(),
    conversationId: conv.id,
    beforeIds: new Set(
      conv.messages
        .filter((m) => m.role === 'assistant')
        .map((m) => m.id),
    ),
  }
}

watch(
  [() => store.activeId, () => store.activeConversation?.id, () => store.activeConversation?.loaded, () => props.contextKey],
  () => armDrawer(),
  { immediate: true },
)

function maybePrefill(): void {
  if (props.drawer) return
  const conv = store.activeConversation
  if (!conv || store.activeId === null) return
  const draft = coachDraft(store, store.activeId)
  if (!shouldPrefillReviewDraft({
    loaded: conv.loaded,
    title: conv.context?.title ?? '',
    source: conv.context?.source,
    expectedTitle: props.context.title,
    expectedSource: props.context.source,
    contextKey: props.contextKey,
    prefilledKey: prefillKey.value,
    draft: draft.text,
  })) return
  draft.text = props.initialPrompt
  prefillKey.value = props.contextKey
}

watch(
  [
    () => store.activeId,
    () => store.activeConversation?.id,
    () => store.activeConversation?.loaded,
    () => store.activeConversation?.context?.title,
    () => store.activeConversation?.context?.source,
    () => props.contextKey,
    () => props.context.source,
  ],
  maybePrefill,
  { immediate: true },
)

function beforeSend(text: string): string | false {
  const body = props.body.trim()
  if (!body) {
    hint.value = '原文还是空的，先写一点再请 AI 评审。'
    return false
  }
  const plan = composeReviewPrompt(props.mode, text, body, props.reference)
  if (plan.needsConfirm) {
    hint.value = `原文共 ${plan.bodyTotal} 字，加上问题和机器参考超过单条 ${AI_PROMPT_LIMIT} 字上限。这条没有发出去：请先精简原文，或只保留要评审的局部。`
    return false
  }
  if (plan.prompt.length > AI_PROMPT_LIMIT) {
    hint.value = `这条消息超过 ${AI_PROMPT_LIMIT} 字上限，没有发出去；请精简问题或原文。`
    return false
  }
  hint.value = plan.referenceTruncated
    ? `机器参考超出 ${AI_PROMPT_LIMIT} 字预算，已按上限截短，并在消息里注明省略部分；原文完整。`
    : ''
  const conv = store.activeConversation
  const beforeIds = new Set(
    (conv?.messages ?? [])
      .filter((m) => m.role === 'assistant')
      .map((m) => m.id),
  )
  pending.value = {
    key: props.contextKey,
    user: owner.value,
    body,
    conversationId: conv?.id ?? null,
    beforeIds,
  }
  return plan.prompt
}

function stage(full: string, sentBody: string): void {
  const extracted = extractRevision(full, props.mode)
  const stale = sentBody !== props.body.trim()
  staged.value = {
    full: extracted.full,
    draft: extracted.draft,
    confidence: extracted.confidence,
    stale,
    at: Date.now(),
  }
  draftText.value = extracted.draft
  if (extracted.confidence === 'none') {
    hint.value = 'AI 回复里没有识别出独立修改稿；下面只展示完整回复，不提供替换。'
  } else if (stale) {
    hint.value = '这段原文在等待 AI 时改过，建议基于发送时的旧稿。采纳前请对照当前原文，必要时重新发送。'
  } else {
    hint.value = 'AI 修改稿已暂存；先预览、修改，再决定是否采纳。'
  }
}

function onSuggest(full: string): void {
  if (disposed) return
  const activePending = pending.value
  if (activePending && (activePending.key !== props.contextKey || activePending.user !== owner.value)) return
  if (!full.trim()) return
  stage(full, activePending?.body ?? props.body.trim())
  pending.value = null
}

function onSent(ok: boolean): void {
  if (!ok) {
    hint.value = '消息没有发出，草稿还在；请检查网络后重试。'
    pending.value = null
    return
  }
  if (pending.value && !pending.value.conversationId) {
    pending.value.conversationId = store.activeConversation?.id ?? null
  }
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
  if (props.drawer) {
    const arm = drawerArm.value
    if (!arm || arm.key !== props.contextKey || arm.conversationId !== message.conversationId) return
    if (arm.beforeIds.has(message.id)) return
    if (message.status === 'done' && message.content.trim()) {
      stage(message.content, arm.body)
      armDrawer(true)
    } else if (message.status === 'error' || message.status === 'aborted') {
      hint.value = message.status === 'error' ? 'AI 回复失败，建议没有生成；可以在右下角重试。' : 'AI 回复已中断，可以在右下角重新发送。'
      armDrawer(true)
    }
    return
  }
  const activePending = pending.value
  if (!activePending) return
  if (activePending.key !== props.contextKey || activePending.user !== owner.value) return
  if (activePending.conversationId !== null && message.conversationId !== activePending.conversationId) return
  if (activePending.beforeIds.has(message.id)) return
  if (message.status === 'done' && message.content.trim()) {
    stage(message.content, activePending.body)
    pending.value = null
  } else if (message.status === 'error' || message.status === 'aborted') {
    hint.value = message.status === 'error' ? 'AI 回复失败，草稿和建议都没有丢，可以重试。' : 'AI 回复已中断，可以重新发送。'
    pending.value = null
  }
})

function stageLatest(): void {
  const conv = store.activeConversation
  if (!conv || conv.context?.source !== props.context.source) {
    hint.value = '右下角当前不是这次评审的会话；先点「打开右下角助手」，在同一个会话里发送。'
    return
  }
  const message = [...conv.messages]
    .reverse()
    .find((m) => m.role === 'assistant' && m.status === 'done' && m.content.trim())
  if (!message) {
    hint.value = '右下角助手还没有完成的 AI 回复；发送后如果没自动暂存，可以点这个按钮再读一次。'
    return
  }
  stage(message.content, drawerArm.value?.body ?? props.body.trim())
}

function openDrawerAgain(): void {
  const body = props.body.trim()
  if (!body) {
    hint.value = '原文还是空的，先写一点再请 AI 评审。'
    return
  }
  const plan = composeReviewPrompt(props.mode, props.initialPrompt, body, props.reference)
  if (plan.needsConfirm) {
    hint.value = `原文共 ${plan.bodyTotal} 字，无法完整放进单条 ${AI_PROMPT_LIMIT} 字消息；请先在页面里精简，再打开助手。`
    return
  }
  void store.openDrawerConversation(props.context, plan.prompt)
}

function adopt(): void {
  if (!canReplace.value) return
  const text = draftText.value.trim()
  if (!text) return
  emit('adopt', text)
  hint.value = '已采纳到编辑框；如果不满意，可以点「恢复采纳前」。'
}

function undo(): void {
  emit('undo')
  hint.value = '已恢复到采纳前的编辑框内容。'
}

function save(): void {
  if (!canReplace.value) return
  const text = draftText.value.trim()
  if (!text) return
  emit('save', text)
}

onBeforeUnmount(() => { disposed = true })
</script>

<template>
  <section class="card min-w-0 p-4 sm:p-5" aria-label="AI 评审">
    <div class="flex flex-wrap items-baseline gap-2">
      <b class="font-display text-lg font-medium text-ink">{{ drawer ? 'AI 评审 · 右下角助手' : 'AI 评审 · 同一教练会话' }}</b>
      <span class="chip border border-chinese/30 bg-chinese/[0.06] text-chinese">{{ drawer ? '仅接收暂存' : '不会自动发送' }}</span>
    </div>
    <p v-if="drawer" class="mt-1.5 break-words text-xs leading-6 text-ink-faint">
      消息在右下角助手发送；这里只接收它识别出的修改稿，不会自动发送，也不会自动改原文。
      发送后原文、机器参考和你的要求会进入会话历史；模型与思考强度用助手里的现有设置，记忆检索沿用「资料与记忆」开关。
    </p>
    <p v-else class="mt-1.5 break-words text-xs leading-6 text-ink-faint">
      发送时会自动附上当前原文和机器参考；模型与思考强度用下方设置栏，和右下角助手是同一套设置。
      你不按发送，就不会产生 AI 请求。原文、机器参考和你的要求会发送到服务端并进入会话历史；
      记忆检索沿用右下角现有「资料与记忆」开关，本页不修改该偏好。
    </p>

    <p v-if="drawerOpen && !drawer" class="mt-2 rounded-lg border border-line bg-ink/[0.03] px-3 py-2 text-xs leading-6 text-ink-soft" role="status">
      右下角助手已打开同一会话；为避免两套输入，页内评审暂时收起。关闭助手后回到这里。
    </p>

    <div v-if="drawer" class="mt-2 flex flex-wrap gap-2">
      <button v-if="!drawerOpen" type="button" class="btn-ghost h-8" @click="openDrawerAgain">打开右下角助手</button>
      <button type="button" class="btn-ghost h-8" @click="stageLatest">读取最近一条 AI 回复</button>
    </div>

    <div v-if="!drawer" v-show="!drawerOpen" class="mt-3 h-[32rem] min-h-0">
      <CoachPanel
        :key="contextKey"
        variant="embed"
        :context="context"
        suggestable
        :before-send="beforeSend"
        @suggest="onSuggest"
        @sent="onSent"
      />
    </div>

    <p v-if="hint" class="mt-2 break-words text-xs leading-6 text-warn" role="status">{{ hint }}</p>

    <section v-if="staged" class="mt-3 rounded-xl border border-chinese/25 bg-chinese/[0.03] p-3.5" aria-label="AI 修改稿暂存">
      <div class="flex flex-wrap items-baseline gap-2">
        <b class="text-sm font-medium text-ink">AI 修改稿已暂存</b>
        <span class="chip border border-chinese/25 text-chinese">{{ confidenceLabel }}</span>
        <span v-if="staged.stale" class="chip border border-warn/30 bg-warn/[0.06] text-warn">基于发送时的旧稿</span>
        <button type="button" class="btn-ghost ml-auto h-8" @click="clearStaged">丢弃建议</button>
      </div>

      <template v-if="canReplace">
        <details class="mt-2">
          <summary class="cursor-pointer text-xs text-ink-soft">查看 AI 完整回复（评价与理由在这里）</summary>
          <p class="mt-2 max-h-56 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
        </details>

        <label for="ai-review-draft" class="mt-2 block text-xs font-medium text-ink-soft">待采纳修改稿（可编辑）</label>
        <textarea
          id="ai-review-draft"
          v-model="draftText"
          rows="6"
          class="input mt-2 block resize-y !text-base"
          placeholder="只包含 AI 明确分隔出的修改稿；可以继续编辑。"
        />

        <div class="mt-2.5 flex flex-wrap gap-2">
          <button type="button" class="btn-ink h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="adopt">
            <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />{{ adoptLabel }}
          </button>
          <button v-if="canUndo" type="button" class="btn-ghost h-9" @click="undo">
            <Undo2 class="h-3.5 w-3.5" aria-hidden="true" />恢复采纳前
          </button>
          <button v-if="canSave" type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="save">保存回语段</button>
          <button type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!draftText.trim()" @click="copyText(draftText, '已复制')">复制</button>
        </div>
        <p class="mt-2 text-xs leading-6 text-ink-faint">
          只有点「{{ adoptLabel }}」才会改动左侧内容；评价与理由不会被当成修改稿写入。
        </p>
      </template>

      <template v-else>
        <p class="mt-2 break-words text-xs leading-6 text-ink-faint">
          AI 回复没有明确分隔出修改稿，因此不提供替换。下面是完整回复，只用于阅读；如果确实需要改稿，请重新发送并要求按「【修改稿】…【改动理由】」格式输出。
        </p>
        <p class="mt-2 max-h-64 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
      </template>
    </section>
  </section>
</template>
