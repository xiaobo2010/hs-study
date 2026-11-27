<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Sparkles, Undo2, X } from 'lucide-vue-next'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { coachDraft } from '@/components/coach/drafts'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import { copyText } from './wenshuStore'
import {
  composeReviewPrompt,
  extractRevision,
  shouldPrefillReviewDraft,
  type ReviewMode,
} from './wenshuAi'

const props = withDefaults(defineProps<{
  open: boolean
  context: CoachContext
  body: string
  reference: string
  mode: ReviewMode
  contextKey: string
  initialPrompt?: string
  adoptLabel?: string
  canSave?: boolean
  canUndo?: boolean
}>(), {
  initialPrompt: '请先评价，再给一版修改稿。',
  adoptLabel: '采纳到编辑框',
  canSave: false,
  canUndo: false,
})

const emit = defineEmits<{
  adopt: [text: string]
  undo: []
  save: [text: string]
  reset: []
  close: []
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
const prefillKey = ref('')
const panelRef = ref<HTMLElement | null>(null)
const closeBtnRef = ref<HTMLButtonElement | null>(null)
let disposed = false

let restoreEl: HTMLElement | null = null
let viewportHandler: (() => void) | null = null
let docKeydownBound = false
let bodyLocked = false
let prevBodyOverflow = ''

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

const owner = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
const canReplace = computed(() => Boolean(staged.value && staged.value.confidence !== 'none' && staged.value.draft.trim()))
const confidenceLabel = computed(() => {
  if (staged.value?.confidence === 'marker') return '已识别独立修改稿'
  if (staged.value?.confidence === 'fence') return '已识别代码块修改稿'
  return '未识别修改稿'
})

function close(): void {
  emit('close')
}

function lockBody(): void {
  if (bodyLocked) return
  bodyLocked = true
  prevBodyOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
}

function unlockBody(): void {
  if (!bodyLocked) return
  document.body.style.overflow = prevBodyOverflow
  prevBodyOverflow = ''
  bodyLocked = false
}

function bindDocKeydown(): void {
  if (docKeydownBound) return
  docKeydownBound = true
  document.addEventListener('keydown', onDocKeydown)
}

function unbindDocKeydown(): void {
  if (!docKeydownBound) return
  docKeydownBound = false
  document.removeEventListener('keydown', onDocKeydown)
}

function applyViewport(): void {
  const el = panelRef.value
  if (!el) return
  const vp = window.visualViewport
  if (!vp || window.innerWidth >= 768) {
    el.style.top = ''
    el.style.height = ''
    return
  }
  el.style.top = `${vp.offsetTop}px`
  el.style.height = `${vp.height}px`
}

function bindViewport(): void {
  const vp = window.visualViewport
  if (!vp) return
  viewportHandler = applyViewport
  vp.addEventListener('resize', viewportHandler)
  vp.addEventListener('scroll', viewportHandler)
  applyViewport()
}

function unbindViewport(): void {
  const vp = window.visualViewport
  if (vp && viewportHandler) {
    vp.removeEventListener('resize', viewportHandler)
    vp.removeEventListener('scroll', viewportHandler)
  }
  viewportHandler = null
  if (panelRef.value) {
    panelRef.value.style.top = ''
    panelRef.value.style.height = ''
  }
}

function onDocKeydown(e: KeyboardEvent): void {
  if (e.defaultPrevented) return
  if (e.key === 'Escape') {
    e.preventDefault()
    close()
    return
  }
  if (e.key !== 'Tab') return
  const panel = panelRef.value
  if (!panel) return
  const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0)
  if (!focusables.length) return
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const current = document.activeElement
  if (!panel.contains(current)) {
    e.preventDefault()
    first.focus()
  } else if (e.shiftKey && current === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && current === last) {
    e.preventDefault()
    first.focus()
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      restoreEl = (document.activeElement as HTMLElement | null) ?? null
      if (store.drawerOpen) {
        store.closeDrawer()
        await nextTick()
      }
      if (!props.open || disposed) return
      bindDocKeydown()
      lockBody()
      await nextTick()
      if (!props.open || disposed) return
      bindViewport()
      if (!panelRef.value?.contains(document.activeElement)) closeBtnRef.value?.focus()
    } else {
      unbindDocKeydown()
      unbindViewport()
      unlockBody()
      restoreEl?.focus?.()
      restoreEl = null
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  disposed = true
  unbindDocKeydown()
  unbindViewport()
  unlockBody()
  restoreEl?.focus?.()
  restoreEl = null
})

function clearStaged(): void {
  staged.value = null
  draftText.value = ''
  hint.value = ''
  pending.value = null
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

function maybePrefill(): void {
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
    hint.value = '原文为空，先写一点'
    return false
  }
  const plan = composeReviewPrompt(props.mode, text, body, props.reference)
  if (plan.needsConfirm) {
    hint.value = '原文超长未发出，请精简'
    return false
  }
  if (plan.prompt.length > plan.limit) {
    hint.value = '超字数未发出，请精简'
    return false
  }
  hint.value = plan.referenceTruncated ? '机器参考已截短，原文完整' : ''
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
    hint.value = ''
  } else if (stale) {
    hint.value = '原文已改动，采纳前请核对'
  } else {
    hint.value = ''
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
    hint.value = '发送失败，草稿已保留'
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
  const activePending = pending.value
  if (!activePending) return
  if (activePending.key !== props.contextKey || activePending.user !== owner.value) return
  if (activePending.conversationId !== null && message.conversationId !== activePending.conversationId) return
  if (activePending.beforeIds.has(message.id)) return
  if (message.status === 'done' && message.content.trim()) {
    stage(message.content, activePending.body)
    pending.value = null
  } else if (message.status === 'error' || message.status === 'aborted') {
    hint.value = message.status === 'error' ? 'AI 回复失败，可重试' : 'AI 回复已中断'
    pending.value = null
  }
})

function adopt(): void {
  if (!canReplace.value) return
  const text = draftText.value.trim()
  if (!text) return
  emit('adopt', text)
  hint.value = '已采纳，可「恢复采纳前」'
}

function undo(): void {
  emit('undo')
  hint.value = '已恢复采纳前内容'
}

function save(): void {
  if (!canReplace.value) return
  const text = draftText.value.trim()
  if (!text) return
  emit('save', text)
}
</script>

<template>
  <Teleport to="body">
    <Transition name="coach-review">
      <div v-if="open" class="fixed inset-0 z-50">
        <section
          id="wenshu-review-dialog"
          ref="panelRef"
          role="dialog"
          aria-modal="true"
          aria-label="AI 评审"
          class="absolute inset-0 flex flex-col overflow-hidden bg-paper"
        >
          <header class="flex items-center gap-2.5 border-b border-line px-4 py-2 md:px-8">
            <h2 class="min-w-0 flex-1 font-display text-lg font-medium leading-[1.4] text-ink">AI 评审</h2>
            <span class="chip shrink-0 border border-chinese/30 bg-chinese/[0.06] text-chinese">不会自动发送</span>
            <button
              ref="closeBtnRef"
              type="button"
              class="grid h-11 w-11 place-items-center rounded-lg text-ink-soft transition-colors hover:bg-ink/[0.04] hover:text-ink"
              aria-label="关闭 AI 评审"
              @click="close"
            >
              <X class="h-5 w-5" />
            </button>
          </header>

          <div class="min-h-0 flex-1 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 md:px-8">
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

          <p v-if="hint" class="shrink-0 px-4 pb-1 text-xs leading-6 text-warn md:px-8" role="status">{{ hint }}</p>

          <section
            v-if="staged"
            class="shrink-0 max-h-[45%] overflow-y-auto overscroll-contain border-t border-chinese/25 bg-chinese/[0.03] px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:px-8"
            aria-label="AI 修改稿暂存"
          >
            <div class="mx-auto w-full max-w-5xl">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="text-sm font-medium text-ink">AI 修改稿已暂存</b>
              <span class="chip border border-chinese/25 text-chinese">{{ confidenceLabel }}</span>
              <span v-if="staged.stale" class="chip border border-warn/30 bg-warn/[0.06] text-warn">基于发送时的旧稿</span>
              <button type="button" class="btn-ghost ml-auto h-8" @click="clearStaged">丢弃建议</button>
            </div>

            <template v-if="canReplace">
              <details class="mt-2">
                <summary class="cursor-pointer text-xs text-ink-soft">查看 AI 完整回复</summary>
                <p class="mt-2 max-h-56 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
              </details>

              <label for="ai-review-draft" class="mt-2 block text-xs font-medium text-ink-soft">待采纳修改稿（可编辑）</label>
              <textarea
                id="ai-review-draft"
                v-model="draftText"
                rows="4"
                class="input mt-2 block resize-y !text-base"
                placeholder="AI 修改稿，可编辑"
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
              <p class="mt-2 text-xs leading-6 text-ink-faint">点「{{ adoptLabel }}」才改原文</p>
            </template>

            <template v-else>
              <p class="mt-2 text-xs leading-6 text-ink-faint">未识别修改稿，仅可阅读</p>
              <p class="mt-2 max-h-64 overflow-y-auto break-words whitespace-pre-wrap rounded-lg bg-surface/70 p-2.5 text-xs leading-6 text-ink-soft">{{ staged.full }}</p>
            </template>
            </div>
          </section>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.coach-review-enter-active,
.coach-review-leave-active {
  transition: opacity var(--dur-base) var(--ease-out);
}
.coach-review-enter-active section,
.coach-review-leave-active section {
  transition: transform var(--dur-base) var(--ease-out), opacity var(--dur-base) var(--ease-out);
}
.coach-review-enter-from,
.coach-review-leave-to {
  opacity: 0;
}
.coach-review-enter-from section,
.coach-review-leave-to section {
  opacity: 0;
  transform: scale(0.99);
}
</style>
