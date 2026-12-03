<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { Brain, Camera, ChevronLeft, ChevronRight, FileText, History, Paperclip, Send, Sparkles, X } from '@lucide/vue'
import { ChatInput, EmptyState, subjectNames, subjectSoft, subjectText } from 'xiaobo-ui'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import { useAuthStore } from '@/stores/auth'
import CoachMessageList from './CoachMessageList.vue'
import CoachImageInput from './CoachImageInput.vue'
import CoachSettingsBar from './CoachSettingsBar.vue'
import CoachSources from './CoachSources.vue'
import CoachThinking from './CoachThinking.vue'
import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'
import { removeRef, selectedRefs } from './coachControls'
import { coachDraft } from './drafts'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import DictateButton from '@/components/audio/DictateButton.vue'
import { appendTranscript, micSupported } from '@/lib/voice'
import { convPreview, convTime, convTitle, demoMode, followUpsFor, startersFor } from './context'
import {
  FORBIDDEN_MESSAGE,
  GATEWAY_MESSAGE,
  INVALID_RESPONSE_MESSAGE,
  NETWORK_MESSAGE,
  UNAUTHORIZED_MESSAGE,
} from '@/api/client'

const props = withDefaults(
  defineProps<{
    variant?: 'page' | 'drawer' | 'embed'
    context?: CoachContext | null
    suggestable?: boolean
    wide?: boolean
    beforeSend?: ((text: string) => string | false | null) | null
    chinese?: boolean
  }>(),
  { variant: 'page', context: null, suggestable: false, wide: false, beforeSend: null, chinese: false },
)

const emit = defineEmits<{
  suggest: [text: string]
  sent: [ok: boolean]
}>()

const store = useCoachStore()
const auth = useAuthStore()
const inputRef = ref<{ focus: () => void } | null>(null)
const currentDraft = computed(() => coachDraft(store, store.activeId))
const draft = computed({
  get: () => currentDraft.value.text,
  set: (text: string) => { currentDraft.value.text = text },
})
const imagePanelId = useId()
const preparing = ref(false)
const sendError = ref('')
const creating = ref(false)
const loadingHistory = ref(
  props.variant === 'embed'
    ? Boolean(props.context)
    : !demoMode && props.variant === 'page' && !store.sessionsLoaded,
)
const sourcesOpen = ref(false)
const imagesOpen = ref(false)
const startersExpanded = ref(false)
const isNarrow = ref(false)
let narrowQuery: MediaQueryList | null = null
let disposed = false
let accountGeneration = 0
const sessionVersion = ref(0)
const importBusy = ref(false)
const importDone = ref<number | null>(null)
const historyCollapsed = ref(true)
const historyOpen = ref(false)
const historyToggleRef = ref<HTMLElement | null>(null)
const historyPanelRef = ref<HTMLElement | null>(null)
const historyCloseRef = ref<HTMLElement | null>(null)
const returningToCurrent = ref(false)
const historyListId = useId()

function isRecapSource(source: string | undefined): boolean {
  return (source ?? '').startsWith('wenshu:recap:')
}

const recapConversations = computed(() => store.conversations.filter((item) => isRecapSource(item.context?.source)))
const isRecapContext = computed(() => props.variant === 'embed' && isRecapSource(props.context?.source))

function syncViewport() {
  isNarrow.value = narrowQuery?.matches ?? false
  if (!isNarrow.value) historyOpen.value = false
}

onMounted(async () => {
  if (typeof window.matchMedia === 'function') {
    narrowQuery = window.matchMedia('(max-width: 767px)')
    narrowQuery.addEventListener('change', syncViewport)
    syncViewport()
  }
  await loadHistory()
})

async function loadHistory() {
  const generation = accountGeneration
  if (props.variant === 'embed') {
    if (!props.context) {
      if (generation === accountGeneration) loadingHistory.value = false
      return
    }
    loadingHistory.value = true
    try {
      await store.prepareConversation(props.context)
      if (!disposed && generation === accountGeneration && store.activeId) {
        await store.hydrateConversation(store.activeId)
      }
    } finally {
      if (!disposed && generation === accountGeneration) loadingHistory.value = false
    }
    return
  }
  if (demoMode || props.variant === 'drawer') return
  try {
    await store.ensureLoaded()
    if (!disposed && generation === accountGeneration && store.activeId) {
      await store.hydrateConversation(store.activeId)
    }
  } finally {
    if (!disposed && generation === accountGeneration) loadingHistory.value = false
  }
}

watch(() => auth.user?.id ?? null, () => {
  if (disposed) return
  accountGeneration += 1
  importConfirming.value = false
  importDone.value = null
  importBusy.value = false
  historyRetrying.value = false
  sendError.value = ''
  if (auth.user === null) return
  void loadHistory()
}, { flush: 'post' })

const active = computed(() => store.activeConversation)
const isOldRecapSession = computed(
  () => isRecapContext.value && active.value !== null && (active.value.context?.source ?? '') !== (props.context?.source ?? ''),
)
const messages = computed(() => active.value?.messages ?? [])
const context = computed(() => props.context ?? active.value?.context ?? null)
const subject = computed(() => context.value?.subject ?? 'brand')
const isEmpty = computed(() => messages.value.length === 0)
const hasSources = computed(() => selectedRefs.value.length > 0)
const colWidth = computed(() => (props.variant === 'page' || props.wide ? 'max-w-5xl' : 'max-w-3xl'))
const starters = computed(() => startersFor(subject.value))
const visibleStarters = computed(() => {
  const all = starters.value
  if (startersExpanded.value || !isNarrow.value) return all
  return all.slice(0, 1)
})
const hiddenStarterCount = computed(() => starters.value.length - visibleStarters.value.length)

const lastMessage = computed(() => messages.value[messages.value.length - 1])
const inputStatus = computed(() => {
  if (store.isActiveBusy) return lastMessage.value?.status === 'pending' ? 'pending' : 'streaming'
  if (isOldRecapSession.value) return 'disabled'
  return loadingHistory.value || store.sessionsLoading || preparing.value || creating.value || historyRetrying.value ? 'disabled' : 'idle'
})
const followUps = computed(() => {
  if (isOldRecapSession.value) return []
  if (!lastMessage.value) return []
  if (lastMessage.value.role !== 'assistant') return []
  if (lastMessage.value.status !== 'done') return []
    if (store.isActiveBusy || currentDraft.value.review) return []
  return followUpsFor(subject.value)
})

const showImportBanner = computed(
  () => !demoMode && importDone.value === null && store.importOffer !== null,
)

const HISTORY_ERROR_TEXT: Record<string, string> = {
  network_error: NETWORK_MESSAGE,
  invalid_response: INVALID_RESPONSE_MESSAGE,
  gateway_unavailable: GATEWAY_MESSAGE,
  unauthorized: UNAUTHORIZED_MESSAGE,
  forbidden: FORBIDDEN_MESSAGE,
  auth_redirect: UNAUTHORIZED_MESSAGE,
}

function historyErrorCopy(code: string): string {
  return HISTORY_ERROR_TEXT[code] ?? code
}

const listError = computed(() => store.sessionsError ?? '')
const detailError = computed(() => (active.value ? store.hydrateErrors[active.value.id] ?? '' : ''))
const historyLoading = computed(() => loadingHistory.value || store.sessionsLoading)
const historyErrorText = computed(() => {
  if (detailError.value) return `会话详情加载失败：${historyErrorCopy(detailError.value)}`
  if (listError.value) return `会话记录加载失败：${historyErrorCopy(listError.value)}`
  return ''
})
const historyNoticeText = computed(() => {
  if (historyErrorText.value) return historyErrorText.value
  return historyRetrying.value ? '正在重新加载会话记录…' : ''
})
const historyRetrying = ref(false)
const showOldNotice = computed(() => isOldRecapSession.value && !historyLoading.value)

async function retryHistory() {
  if (historyRetrying.value || loadingHistory.value || store.sessionsLoading) return
  const generation = accountGeneration
  historyRetrying.value = true
  try {
    const targetId = store.activeId
    if (detailError.value && targetId) {
      await store.retryHydrate(targetId)
    } else {
      await store.retrySessions()
      if (!disposed && generation === accountGeneration && !demoMode && store.activeId) {
        await store.hydrateConversation(store.activeId)
      }
    }
  } finally {
    if (generation === accountGeneration) historyRetrying.value = false
  }
}

const backupOwnership = computed(() => {
  void store.importOffer
  return store.localBackupOwnership()
})
const importOfferText = computed(() => {
  const count = store.importOffer ?? 0
  if (backupOwnership.value === 'current') {
    return `本账号本机备份里有 ${count} 个会话还没导入，导入后可跨设备查看。`
  }
  if (backupOwnership.value === 'other') {
    return `其他账号本机备份里有 ${count} 个会话。需要你确认后，才会导入当前账号。`
  }
  return `归属未知旧备份里有 ${count} 个会话。需要你确认后，才会导入当前账号。`
})
const importNeedsConfirm = computed(() => backupOwnership.value !== 'current')
const importConfirming = ref(false)

function requestImport() {
  if (importBusy.value) return
  if (!importNeedsConfirm.value) {
    void doImport()
    return
  }
  importConfirming.value = true
}

function confirmImport() {
  if (importBusy.value) return
  importConfirming.value = false
  void doImport()
}

function cancelImportConfirm() {
  importConfirming.value = false
}

async function doImport() {
  if (importBusy.value) return
  const generation = accountGeneration
  importBusy.value = true
  try {
    const count = await store.importLocalConversations()
    if (generation !== accountGeneration) return
    importDone.value = count
  } catch {
    if (generation === accountGeneration) importDone.value = 0
  } finally {
    if (generation === accountGeneration) {
      importConfirming.value = false
      importBusy.value = false
    }
  }
}

function dismissImport() {
  importConfirming.value = false
  store.dismissImportOffer()
  importDone.value = null
}

function clearBackup() {
  store.clearLocalBackup()
}

const liveText = ref('')
const statusPill = computed(() => {
  if (loadingHistory.value || store.sessionsLoading) return '正在加载会话…'
  if (creating.value) return '正在准备新会话…'
  if (preparing.value) return '正在发送…'
  const status = lastMessage.value?.status
  if (store.isActiveBusy) return status === 'pending' ? '教练正在思考…' : '教练正在回复…'
  return ''
})
watch(
  () => {
    const m = lastMessage.value
    return m?.role === 'assistant' ? m.status : 'idle'
  },
  (s) => {
    if (s === 'pending') liveText.value = '教练正在思考'
    else if (s === 'streaming') liveText.value = '教练正在回复'
    else if (s === 'done') liveText.value = '回复完成'
    else if (s === 'error') liveText.value = '回复失败'
    else if (s === 'aborted') liveText.value = '回复已中断'
    else liveText.value = ''
  },
)

function blockOldRecap(): boolean {
  if (!isOldRecapSession.value) return false
  sendError.value = '正在查看历史复盘会话（只读）；点「返回当前复盘」后再操作。'
  return true
}

async function doSend() {
  if (blockOldRecap()) return
  const text = draft.value.trim()
  if (!text || text.length > 2000 || store.isActiveBusy || loadingHistory.value || store.sessionsLoading || preparing.value || creating.value || historyRetrying.value) return
  let outgoing = text
  if (props.beforeSend) {
    const result = props.beforeSend(text)
    if (result === false) return
    if (typeof result === 'string') outgoing = result
  }
  const source = currentDraft.value
  const original = source.text
  let targetId = store.activeId
  const version = sessionVersion.value
  let sentOk = false
  preparing.value = true
  sendError.value = ''
  try {
    if (!targetId) {
      targetId = await store.createConversation(context.value ?? undefined)
      const target = coachDraft(store, targetId)
      target.text = [source.text.trimEnd(), target.text].filter(Boolean).join('\n\n')
      target.review = [target.review, source.review].filter(Boolean).join('\n\n')
      source.text = ''
      source.review = ''
      if (disposed || store.activeId !== targetId || sessionVersion.value !== version + 1) return
    }
    const targetVersion = sessionVersion.value
    const target = store.conversations.find((c) => c.id === targetId)
    if (!target) throw new Error('missing_conversation')
    if (!demoMode && !target.loaded) await store.hydrateConversation(targetId)
    if (disposed || store.activeId !== targetId || sessionVersion.value !== targetVersion) return
    const ready = store.conversations.find((c) => c.id === targetId)
    if (!ready || (!demoMode && !ready.loaded)) throw new Error('unloaded_conversation')
    if (store.isConversationBusy(targetId)) return
    const beforeIds = new Set(ready.messages.map((m) => m.id))
    const sending = store.send(outgoing)
    const accepted = ready.messages.some((m) => !beforeIds.has(m.id) && m.role === 'user' && m.content === outgoing)
    sentOk = accepted
    if (accepted) {
      const state = coachDraft(store, targetId)
      if (state.text === original || state.text === original.trimEnd()) state.text = ''
      else if (state.text.startsWith(`${original.trimEnd()}\n\n`)) state.text = state.text.slice(original.trimEnd().length + 2)
    } else {
      sendError.value = '消息尚未发送，草稿已保留，请重试。'
    }
    void sending.catch(() => {
      if (!disposed && sessionVersion.value === targetVersion) sendError.value = '发送出错，请重试。'
    })
  } catch {
    if (!disposed && store.activeId === targetId) sendError.value = '暂时无法发送，草稿已保留，请重试。'
  } finally {
    preparing.value = false
    emit('sent', sentOk)
  }
}

function useStarter(text: string) {
  if (isOldRecapSession.value) return
  draft.value = [draft.value.trimEnd(), text].filter(Boolean).join('\n\n')
  inputRef.value?.focus()
}

const onDictateTranscript = computed(() => {
  const version = sessionVersion.value
  return (text: string) => {
    if (disposed || sessionVersion.value !== version) return
    draft.value = appendTranscript(draft.value, text)
    inputRef.value?.focus()
  }
})

function onOcrText(text: string, conversationId: string | null, version: number) {
  imagesOpen.value = true
  if (disposed || inputStatus.value !== 'idle' || store.activeId !== conversationId || sessionVersion.value !== version) return
  currentDraft.value.review = text
}

function insertOcr(conversationId: string | null, version: number) {
  if (disposed || inputStatus.value !== 'idle' || store.activeId !== conversationId || sessionVersion.value !== version) return
  const combined = [draft.value.trimEnd(), currentDraft.value.review.trim()].filter(Boolean).join('\n\n')
  if (combined.length > 2000) {
    sendError.value = '加入后超 2000 字，先精简'
    return
  }
  draft.value = combined
  currentDraft.value.review = ''
  imagesOpen.value = false
  void nextTick(() => {
    if (!disposed && sessionVersion.value === version) inputRef.value?.focus()
  })
}

function insertSearch(text: string, accept: (ok: boolean) => void) {
  const combined = [draft.value.trimEnd(), text.trim()].filter(Boolean).join('\n\n')
  if (combined.length > 2000) {
    sendError.value = '加入后超 2000 字，先精简'
    accept(false)
    return
  }
  draft.value = combined
  inputRef.value?.focus()
  accept(true)
}

function closeImages() {
  inputRef.value?.focus()
}

function toggleImages() {
  imagesOpen.value = !imagesOpen.value
}

function onStop() {
  store.stop()
}

function selectRecapConversation(id: string) {
  store.selectConversation(id)
  historyOpen.value = false
}

async function backToCurrentRecap() {
  if (!isRecapContext.value || props.context === null || returningToCurrent.value) return
  returningToCurrent.value = true
  try {
    await store.prepareConversation(props.context!)
  } catch {
    if (!disposed) sendError.value = '返回当前复盘失败，请稍后重试。'
  } finally {
    returningToCurrent.value = false
  }
}

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

function onHistoryKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented) return
  if (e.key === 'Escape') {
    e.preventDefault()
    historyOpen.value = false
    return
  }
  if (e.key !== 'Tab') return
  const panel = historyPanelRef.value
  if (!panel) return
  const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (el) => el.getClientRects().length > 0,
  )
  if (!focusables.length) return
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const activeEl = document.activeElement
  if (e.shiftKey) {
    if (activeEl === first || !(activeEl instanceof Node) || !panel.contains(activeEl)) {
      e.preventDefault()
      last.focus()
    }
  } else if (activeEl === last || !(activeEl instanceof Node) || !panel.contains(activeEl)) {
    e.preventDefault()
    first.focus()
  }
}

watch(historyOpen, (open) => {
  if (open) {
    document.addEventListener('keydown', onHistoryKeydown)
    void nextTick(() => historyCloseRef.value?.focus())
  } else {
    document.removeEventListener('keydown', onHistoryKeydown)
    const toggle = historyToggleRef.value
    if (toggle && toggle.getClientRects().length > 0) toggle.focus()
  }
})

async function onRetry(messageId: string) {
  if (preparing.value || creating.value) return
  if (blockOldRecap()) return
  await store.retry(messageId)
}

async function newConversation() {
  if (loadingHistory.value || store.sessionsLoading || creating.value || preparing.value) return
  creating.value = true
  sendError.value = ''
  try {
    const nextContext = props.context ?? (props.variant === 'drawer' ? context.value ?? undefined : undefined)
    await store.createConversation(nextContext ?? undefined)
  } catch {
    if (!disposed) sendError.value = '新建会话失败，请稍后重试。'
  } finally {
    creating.value = false
  }
}

watch(() => store.activeId, () => {
  sessionVersion.value++
  sendError.value = ''
}, { flush: 'sync' })

watch(() => store.activePrefillDraft, (prefill) => {
  if (!prefill || prefill.conversationId !== store.activeId) return
  const text = store.takePrefillDraft(prefill.conversationId)
  if (!text?.trim()) return
  const state = coachDraft(store, prefill.conversationId)
  if (!state.text.includes(text)) state.text = [state.text.trimEnd(), text].filter(Boolean).join('\n\n')
  void nextTick(() => {
    if (!disposed && store.activeId === prefill.conversationId && (props.variant !== 'page' || !store.drawerOpen)) inputRef.value?.focus()
  })
}, { immediate: true })

onBeforeUnmount(() => {
  disposed = true
  sessionVersion.value++
  narrowQuery?.removeEventListener('change', syncViewport)
  document.removeEventListener('keydown', onHistoryKeydown)
})

defineExpose({ newConversation })
</script>

<template>
  <div class="flex h-full min-h-0 flex-col" :class="variant === 'page' ? 'pb-[env(safe-area-inset-bottom)]' : ''">
    <span class="sr-only" aria-live="polite">{{ liveText }}</span>

    <div
      v-if="showImportBanner"
      class="mx-auto mb-3 flex w-full shrink-0 flex-wrap items-center gap-2 rounded-xl border border-brand/25 bg-brand/[0.04] px-3.5 py-2.5 text-xs text-ink-soft"
      :class="colWidth"
    >
      <span>{{ importOfferText }}</span>
      <span class="flex items-center gap-1.5">
        <template v-if="importConfirming">
          <span>确认把这 {{ store.importOffer }} 个会话导入当前账号？导入后会出现在当前账号的会话列表。</span>
          <button class="btn-soft h-8 px-3" :disabled="importBusy" @click="confirmImport">
            {{ importBusy ? '导入中…' : '确认导入' }}
          </button>
          <button class="btn-ghost h-8 px-3" :disabled="importBusy" @click="cancelImportConfirm">返回</button>
        </template>
        <template v-else>
          <button class="btn-soft h-8 px-3" :disabled="importBusy" @click="requestImport">
            {{ importBusy ? '导入中…' : '导入' }}
          </button>
          <button class="btn-ghost h-8 px-3" :disabled="importBusy" @click="dismissImport">暂不</button>
        </template>
      </span>
    </div>
    <div
      v-else-if="!demoMode && importDone !== null"
      class="mx-auto mb-3 flex w-full shrink-0 flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs text-ink-soft"
      :class="colWidth"
    >
      <template v-if="importDone > 0">
        <span>已导入 {{ importDone }} 个本地会话。已导入的不会重复导入；备份有新改动也不会自动同步。</span>
        <button v-if="store.hasLocalBackup()" class="btn-ghost h-8 px-3" @click="clearBackup">
          清除本机备份
        </button>
      </template>
      <span v-else>导入未完成，稍后重试。</span>
    </div>

    <div
      v-if="context"
      class="mx-auto mb-3 flex w-full shrink-0 items-center gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-2.5"
      :class="colWidth"
    >
      <span class="chip shrink-0" :class="subjectSoft[subject]">
        <span :class="subjectText[subject]">{{ subjectNames[subject] }}</span>
      </span>
      <p class="min-w-0 truncate text-sm text-ink-soft">
        当前情境：<span class="font-medium text-ink">{{ context.title }}</span>
      </p>
      <button
        v-if="isRecapContext"
        ref="historyToggleRef"
        type="button"
        class="btn-ghost ml-auto h-9 shrink-0 gap-1.5 px-2.5 md:hidden"
        aria-label="历史复盘"
        :aria-expanded="historyOpen"
        @click="historyOpen = true"
      >
        <History class="h-4 w-4" aria-hidden="true" /><span class="text-2xs">历史</span>
      </button>
    </div>

    <div class="flex min-h-0 flex-1 overflow-hidden">
      <aside
        v-if="isRecapContext"
        class="hidden shrink-0 flex-col border-r border-line bg-paper transition-[width] duration-200 ease-out md:flex"
        :class="historyCollapsed ? 'w-11 items-center pt-2' : 'w-[240px]'"
        aria-label="写作复盘历史会话"
      >
        <button
          v-if="historyCollapsed"
          type="button"
          class="btn-ghost h-9 w-9 p-0"
          aria-label="展开历史复盘侧栏"
          title="展开历史复盘"
          :aria-expanded="false"
          @click="historyCollapsed = false"
        >
          <ChevronRight class="h-4 w-4" aria-hidden="true" />
        </button>
        <template v-else>
          <div class="flex shrink-0 items-center justify-between gap-2 px-3 pb-2 pt-1">
            <p class="flex min-w-0 items-center gap-2 text-sm font-medium text-ink">
              <History class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />历史复盘
            </p>
            <button
              type="button"
              class="btn-ghost h-8 w-8 shrink-0 p-0"
              aria-label="收起历史复盘侧栏"
              title="收起历史复盘"
              :aria-expanded="true"
              :aria-controls="historyListId"
              @click="historyCollapsed = true"
            >
              <ChevronLeft class="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div :id="historyListId" class="min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain px-2 pb-2">
            <p v-if="!recapConversations.length" class="px-2 py-6 text-center text-xs text-ink-faint">暂无历史复盘</p>
            <button
              v-for="c in recapConversations"
              :key="c.id"
              type="button"
              class="w-full min-w-0 rounded-lg px-3 py-2.5 text-left transition-colors"
              :class="active?.id === c.id ? 'bg-ink/[0.05]' : 'hover:bg-ink/[0.03]'"
              @click="selectRecapConversation(c.id)"
            >
              <span class="block truncate text-sm font-medium text-ink">{{ convTitle(c) }}</span>
              <span class="mt-0.5 block truncate text-2xs text-ink-faint">{{ convPreview(c) }}</span>
              <span v-if="convTime(c)" class="mt-0.5 block text-2xs text-ink-faint/80">{{ convTime(c) }}</span>
            </button>
          </div>
        </template>
      </aside>

      <div class="relative min-h-0 flex-1 overflow-hidden" :class="{ 'coach-empty-region': isEmpty }">
        <div
          v-if="historyOpen && isRecapContext"
          class="fixed inset-0 z-40 flex flex-col bg-paper px-3 pb-[calc(env(safe-area-inset-bottom)_+_0.75rem)] pt-[calc(env(safe-area-inset-top)_+_0.75rem)] md:hidden"
        >
          <div
            ref="historyPanelRef"
            role="dialog"
            aria-modal="true"
            aria-label="历史复盘"
            class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-line bg-surface"
          >
            <div class="flex items-center justify-between border-b border-line px-4 py-3">
              <p class="flex items-center gap-2 text-sm font-medium text-ink">
                <History class="h-4 w-4 text-ink-faint" aria-hidden="true" />历史复盘
              </p>
              <button ref="historyCloseRef" type="button" class="btn-ghost h-9 px-2.5" aria-label="关闭历史复盘" @click="historyOpen = false">
                <X class="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <div class="min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain p-2">
              <p v-if="!recapConversations.length" class="px-2 py-4 text-center text-xs text-ink-faint">暂无历史复盘</p>
              <button
                v-for="c in recapConversations"
                :key="c.id"
                type="button"
                class="w-full min-w-0 rounded-lg px-2.5 py-2.5 text-left transition-colors"
                :class="active?.id === c.id ? 'bg-ink/[0.04]' : 'hover:bg-ink/[0.03]'"
                @click="selectRecapConversation(c.id)"
              >
                <span class="block truncate text-sm font-medium text-ink">{{ convTitle(c) }}</span>
                <span class="mt-0.5 block truncate text-2xs text-ink-faint">{{ convPreview(c) }}</span>
                <span v-if="convTime(c)" class="mt-0.5 block text-2xs text-ink-faint/80">{{ convTime(c) }}</span>
              </button>
            </div>
          </div>
        </div>
        <div v-if="isEmpty && historyNoticeText" class="flex h-full overflow-y-auto overscroll-contain">
          <div class="coach-empty-content mx-auto w-full max-w-3xl px-4 py-5 text-center md:m-auto md:py-7">
            <p class="card border-l-2 border-danger p-4 text-sm leading-6 text-danger" role="alert">{{ historyNoticeText }}</p>
            <button class="btn-soft mt-3 min-h-10 px-4" :disabled="historyRetrying || historyLoading" @click="retryHistory">
              {{ historyRetrying ? '重试中…' : '重试' }}
            </button>
          </div>
        </div>

        <div v-else-if="isEmpty" class="flex h-full overflow-y-auto overscroll-contain">
          <div class="coach-empty-content mx-auto w-full max-w-3xl px-4 py-5 md:m-auto md:py-7">
            <div v-if="historyLoading && chinese" class="flex flex-col items-center gap-2 text-center text-sm text-ink-faint">
              <ChineseOvenLoader compact />
              <p>正在加载会话…</p>
            </div>
            <p v-else-if="historyLoading" class="text-center text-sm text-ink-faint" role="status">正在加载会话…</p>
            <template v-else>
            <EmptyState
              class="coach-empty-state"
              :icon="Sparkles"
              title="今天想练什么？"
              desc="贴题目或拍照，教练先问思路，再给提示。"
            />
            <div v-if="!isOldRecapSession" class="coach-starters mx-auto mt-3 flex max-w-md flex-wrap justify-center gap-2 md:mt-4">
              <button
                v-for="s in visibleStarters"
                :key="s"
                class="min-h-10 rounded-full border border-line bg-surface px-4 py-2 text-xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
                @click="useStarter(s)"
              >{{ s }}</button>
              <button
                v-if="hiddenStarterCount > 0"
                class="min-h-9 rounded-full border border-dashed border-line bg-surface px-3.5 py-1.5 text-2xs text-ink-faint transition-colors hover:bg-sand/60 hover:text-ink"
                @click="startersExpanded = true"
              >更多建议（{{ hiddenStarterCount }}）</button>
              <button
                v-else-if="startersExpanded && isNarrow"
                class="min-h-9 rounded-full border border-dashed border-line bg-surface px-3.5 py-1.5 text-2xs text-ink-faint transition-colors hover:bg-sand/60 hover:text-ink"
                @click="startersExpanded = false"
              >收起</button>
            </div>
            </template>
          </div>
        </div>

        <CoachMessageList
          v-else-if="!isEmpty"
          :key="active?.id ?? 'empty'"
          class="mx-auto h-full"
          :class="colWidth"
          :conversation-id="active?.id ?? null"
          :messages="messages"
          :suggestable="suggestable"
          :chinese="chinese"
          :retry-disabled="isOldRecapSession"
          @retry="onRetry"
          @suggest="emit('suggest', $event)"
        />
      </div>
    </div>

    <div
      v-if="statusPill && chinese"
      class="mx-auto flex w-full shrink-0 flex-wrap items-center justify-center gap-2 px-1 py-1.5"
      :class="colWidth"
    >
      <ChineseOvenLoader compact />
      <span class="text-2xs text-ink-soft" role="status">{{ statusPill }}</span>
    </div>
    <CoachThinking v-else-if="statusPill" :label="statusPill" />

    <div
      v-if="followUps.length"
      class="mx-auto mt-3 flex w-full shrink-0 items-center gap-2 overflow-x-auto overscroll-x-contain px-1 [scrollbar-width:none] md:flex-wrap [&::-webkit-scrollbar]:hidden [@media(max-width:767px)_and_(max-height:640px)]:hidden"
      :class="colWidth"
    >
      <span class="shrink-0 text-2xs text-ink-faint">接下来</span>
      <button
        v-for="f in followUps"
        :key="f"
        class="min-h-10 shrink-0 whitespace-nowrap rounded-full border border-line bg-surface px-4 py-2 text-xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
        @click="useStarter(f)"
      >{{ f }}</button>
    </div>

    <div class="relative mx-auto mt-2 w-full shrink-0 space-y-2 px-1" :class="colWidth">
      <div
        v-if="showOldNotice"
        class="flex flex-wrap items-center gap-2 rounded-xl border border-brand/25 bg-brand/[0.04] px-3.5 py-2.5 text-xs leading-5 text-ink-soft"
        role="status"
      >
        <span class="min-w-0 flex-1">正在查看历史复盘会话（只读），不能发送或重试。</span>
        <button
          type="button"
          class="btn-soft h-8 shrink-0 px-3"
          :disabled="returningToCurrent || historyLoading"
          @click="backToCurrentRecap"
        >{{ returningToCurrent ? '返回中…' : '返回当前复盘' }}</button>
      </div>
      <p v-if="historyNoticeText && !isEmpty" role="alert" class="text-xs leading-5 text-danger">
        {{ historyNoticeText }}
        <button class="btn-soft ml-2 h-8 px-3" :disabled="historyRetrying || historyLoading" @click="retryHistory">
          {{ historyRetrying ? '重试中…' : '重试' }}
        </button>
      </p>
      <p v-if="sendError" role="alert" class="text-xs leading-5 text-danger">{{ sendError }}</p>

      <CoachSettingsBar />

      <div v-if="hasSources" class="flex flex-wrap items-center gap-1.5">
        <span
          v-for="ref in selectedRefs"
          :key="ref.id"
          class="chip h-8 max-w-full gap-1.5 pl-3 pr-1.5"
        >
          <Brain v-if="ref.kind === 'memory'" class="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
          <FileText v-else class="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
          <span class="min-w-0 truncate text-2xs">{{ ref.title }}</span>
          <button
            type="button"
            class="grid h-6 w-6 shrink-0 place-items-center rounded-full text-ink-faint transition-colors hover:bg-ink/[0.06] hover:text-ink"
            :aria-label="`移除引用 ${ref.title}`"
            @click="removeRef(ref.id)"
          >
            <X class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </span>
      </div>

      <div class="flex items-center gap-1.5" role="toolbar" aria-label="输入工具">
        <DictateButton :key="sessionVersion" @transcript="onDictateTranscript" />
        <WebSearchButton compact attachable @attach="insertSearch" />
        <button
          type="button"
          class="relative grid h-10 w-10 shrink-0 place-items-center rounded-lg border transition-colors"
          :class="
            imagesOpen
              ? 'border-brand/40 bg-brand/[0.06] text-brand'
              : 'border-line bg-surface text-ink-soft hover:bg-ink/[0.04] hover:text-ink'
          "
          :aria-expanded="imagesOpen"
          :aria-controls="imagePanelId"
          :aria-label="imagesOpen ? '收起拍照识别' : '拍照识别题目或材料'"
          :title="imagesOpen ? '收起拍照识别' : '拍照识别'"
          @click="toggleImages"
        >
          <Camera class="h-5 w-5" aria-hidden="true" />
          <span
            v-if="!imagesOpen && currentDraft.review"
            class="absolute right-1 top-1 h-2 w-2 rounded-full bg-brand"
            aria-hidden="true"
          />
        </button>
      </div>

      <ChatInput
        ref="inputRef"
        class="coach-input"
        :class="chinese ? 'coach-input--chinese' : ''"
        v-model="draft"
        :status="inputStatus"
        :max-length="2000"
        :max-height="120"
        :attachable="true"
        attach-label="引用资料库文件或记忆"
        :placeholder="historyLoading ? '正在加载会话…' : isOldRecapSession ? '历史复盘会话只读，点「返回当前复盘」继续' : '说说你卡在哪一步…'"
        @send="doSend"
        @stop="onStop"
        @attach="sourcesOpen = !sourcesOpen"
      >
        <template #attach-icon>
          <Paperclip class="h-4 w-4" aria-hidden="true" />
        </template>
        <template #send-icon>
          <span class="flex items-center gap-1.5">
            <Send class="h-3.5 w-3.5 min-[361px]:hidden" aria-hidden="true" />
            <Sparkles class="hidden h-3.5 w-3.5 min-[361px]:inline" aria-hidden="true" />
            <span class="hidden min-[361px]:inline">发送</span>
          </span>
        </template>
        <template #stop-icon>
          <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-[3px] bg-ink/70" /><span class="hidden min-[361px]:inline">停止</span></span>
        </template>
        <template #footer="{ length, max, over }">
          <div class="flex items-center justify-between gap-3">
            <span class="text-2xs leading-5 text-ink-soft">{{ over ? '草稿超出上限，请缩短后发送' : demoMode ? '演示模式，不消耗 AF' : '发送可能消耗 AF' }}</span>
            <span
              class="shrink-0 tabular-nums text-2xs"
              :class="over ? 'font-medium text-danger' : 'text-ink-faint'"
            >{{ length }} / {{ max }}</span>
          </div>
        </template>
      </ChatInput>

      <CoachSources v-model:open="sourcesOpen" />

      <div
        v-if="imagesOpen"
        class="absolute inset-x-0 bottom-full z-20 mb-2 max-h-[calc(var(--coach-vh,100dvh)_*_0.5)] overflow-y-auto overscroll-contain rounded-2xl border border-line bg-surface p-3 shadow-pop"
      >
        <CoachImageInput
          :id="imagePanelId"
          :key="sessionVersion"
          :conversation-id="store.activeId"
          :session-version="sessionVersion"
          :model-value="currentDraft.review"
          :disabled="inputStatus !== 'idle'"
          @update:model-value="onOcrText"
          @insert="insertOcr"
          @close="closeImages"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.coach-empty-region {
  container: coach-empty / size;
}

.coach-input :deep(button[type='submit']:not(:disabled)) {
  @apply bg-brand text-on-accent hover:bg-brand/90;
}

.coach-input--chinese :deep(button[type='submit']:not(:disabled)) {
  @apply bg-ink text-surface hover:bg-ink/90;
}

.coach-input :deep(button[type='submit']:disabled) {
  @apply bg-ink/[0.10] text-ink;
}

.coach-empty-state :deep(p:first-of-type) {
  @apply font-display font-medium;
}

@container coach-empty (max-height: 420px) {
  .coach-empty-content {
    @apply px-3 py-2;
  }
  .coach-starters {
    @apply mt-1.5 gap-1.5;
  }
}

@container coach-empty (max-height: 280px) {
  .coach-empty-content {
    @apply px-3 py-1.5;
  }
  .coach-empty-state {
    @apply px-0 py-1;
  }
  .coach-empty-state > :deep(span) {
    display: none;
  }
  .coach-empty-state > :deep(p:nth-of-type(2)) {
    display: none;
  }
  .coach-empty-state > :deep(p:first-of-type) {
    margin-top: 0;
  }
  .coach-starters {
    @apply mt-2 gap-1.5;
  }
}
</style>
