<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { ChevronDown, ImagePlus, Sparkles } from 'lucide-vue-next'
import { ChatInput, EmptyState, subjectNames, subjectSoft, subjectText } from 'xiaobo-ui'
import { useCoachStore } from '@/stores/coach'
import CoachMessageList from './CoachMessageList.vue'
import CoachImageInput from './CoachImageInput.vue'
import { coachDraft } from './drafts'
import DictateButton from '@/components/audio/DictateButton.vue'
import { appendTranscript, micSupported } from '@/lib/voice'
import { demoMode, followUpsFor, startersFor } from './context'

const props = withDefaults(
  defineProps<{
    variant?: 'page' | 'drawer'
  }>(),
  { variant: 'page' },
)

const store = useCoachStore()
const inputRef = ref<{ focus: () => void } | null>(null)
const imageToggleRef = ref<HTMLButtonElement | null>(null)
const currentDraft = computed(() => coachDraft(store, store.activeId))
const draft = computed({
  get: () => currentDraft.value.text,
  set: (text: string) => { currentDraft.value.text = text },
})
const imagesOpen = ref(false)
const imagePanelId = useId()
const preparing = ref(false)
const sendError = ref('')
const creating = ref(false)
const loadingHistory = ref(!demoMode && props.variant === 'page' && !store.sessionsLoaded)
let disposed = false
const sessionVersion = ref(0)
const importBusy = ref(false)
const importDone = ref<number | null>(null)

onMounted(async () => {
  if (demoMode || props.variant === 'drawer') return
  try {
    await store.ensureLoaded()
    if (!disposed && store.activeId) await store.hydrateConversation(store.activeId)
  } finally {
    loadingHistory.value = false
  }
})

const active = computed(() => store.activeConversation)
const messages = computed(() => active.value?.messages ?? [])
const context = computed(() => active.value?.context ?? null)
const subject = computed(() => context.value?.subject ?? 'brand')
const isEmpty = computed(() => messages.value.length === 0)

const lastMessage = computed(() => messages.value[messages.value.length - 1])
const inputStatus = computed(() => {
  if (store.isActiveBusy) return lastMessage.value?.status === 'pending' ? 'pending' : 'streaming'
  return loadingHistory.value || preparing.value || creating.value ? 'disabled' : 'idle'
})
const followUps = computed(() => {
  if (!lastMessage.value) return []
  if (lastMessage.value.role !== 'assistant') return []
  if (lastMessage.value.status !== 'done') return []
  if (store.isActiveBusy || imagesOpen.value) return []
  return followUpsFor(subject.value)
})

const showImportBanner = computed(
  () => !demoMode && importDone.value === null && store.importOffer !== null,
)

async function doImport() {
  if (importBusy.value) return
  importBusy.value = true
  try {
    const count = await store.importLocalConversations()
    importDone.value = count
  } catch {
    importDone.value = 0
  } finally {
    importBusy.value = false
  }
}

function dismissImport() {
  store.dismissImportOffer()
  importDone.value = null
}

function clearBackup() {
  store.clearLocalBackup()
}

const liveText = ref('')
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

async function doSend() {
  const text = draft.value.trim()
  if (!text || text.length > 2000 || store.isActiveBusy || loadingHistory.value || preparing.value || creating.value) return
  const source = currentDraft.value
  const original = source.text
  let targetId = store.activeId
  const version = sessionVersion.value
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
    const sending = store.send(text)
    const accepted = ready.messages.some((m) => !beforeIds.has(m.id) && m.role === 'user' && m.content === text)
    if (accepted) {
      const state = coachDraft(store, targetId)
      if (state.text === original || state.text === original.trimEnd()) state.text = ''
      else if (state.text.startsWith(`${original.trimEnd()}\n\n`)) state.text = state.text.slice(original.trimEnd().length + 2)
    } else {
      sendError.value = '消息尚未发送，草稿已保留，请重试。'
    }
    void sending.catch(() => {
      if (!disposed && sessionVersion.value === targetVersion) sendError.value = '发送出错。请查看对话中的记录并重试。'
    })
  } catch {
    if (!disposed && store.activeId === targetId) sendError.value = '暂时无法发送，草稿已保留，请重试。'
  } finally {
    preparing.value = false
  }
}

function useStarter(text: string) {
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
  if (disposed || store.activeId !== conversationId || sessionVersion.value !== version) return
  currentDraft.value.review = text
}

function insertOcr(conversationId: string | null, version: number) {
  if (disposed || store.activeId !== conversationId || sessionVersion.value !== version) return
  draft.value = [draft.value.trimEnd(), currentDraft.value.review.trim()].filter(Boolean).join('\n\n')
  currentDraft.value.review = ''
  void nextTick(() => {
    if (!disposed && sessionVersion.value === version) inputRef.value?.focus()
  })
}

function closeImages() {
  imagesOpen.value = false
  imageToggleRef.value?.focus()
}

function onStop() {
  store.stop()
}

async function onRetry(messageId: string) {
  if (preparing.value || creating.value) return
  await store.retry(messageId)
}

async function newConversation() {
  if (loadingHistory.value || creating.value || preparing.value) return
  creating.value = true
  sendError.value = ''
  try {
    await store.createConversation(props.variant === 'drawer' ? context.value ?? undefined : undefined)
  } catch {
    if (!disposed) sendError.value = '新建会话失败，请稍后重试。'
  } finally {
    creating.value = false
  }
}

watch(() => store.activeId, () => {
  sessionVersion.value++
  imagesOpen.value = false
  sendError.value = ''
}, { flush: 'sync' })

watch(() => store.activePrefillDraft, (prefill) => {
  if (!prefill || prefill.conversationId !== store.activeId) return
  const text = store.takePrefillDraft(prefill.conversationId)
  if (!text?.trim()) return
  const state = coachDraft(store, prefill.conversationId)
  if (!state.text.includes(text)) state.text = [state.text.trimEnd(), text].filter(Boolean).join('\n\n')
  void nextTick(() => {
    if (!disposed && store.activeId === prefill.conversationId && (props.variant === 'drawer' || !store.drawerOpen)) inputRef.value?.focus()
  })
}, { immediate: true })

onBeforeUnmount(() => {
  disposed = true
  sessionVersion.value++
})

defineExpose({ newConversation })
</script>

<template>
  <div
    class="flex min-h-0 flex-col"
    :class="
      variant === 'drawer'
        ? 'h-full'
        : 'card h-full p-2.5 md:h-[calc(100dvh-9rem)] md:min-h-[26rem] md:p-4'
    "
  >
    <span class="sr-only" aria-live="polite">{{ liveText }}</span>

    <div
      v-if="showImportBanner"
      class="mb-3 flex shrink-0 flex-wrap items-center gap-2 rounded-xl border border-brand/25 bg-brand/[0.04] px-3.5 py-2.5 text-xs text-ink-soft"
    >
      <span>检测到本机有 {{ store.importOffer }} 个本地教练会话，是否导入到当前账号（跨设备可见）？</span>
      <span class="flex items-center gap-1.5">
        <button class="btn-soft h-8 px-3" :disabled="importBusy" @click="doImport">
          {{ importBusy ? '导入中…' : '导入本地会话' }}
        </button>
        <button class="btn-ghost h-8 px-3" @click="dismissImport">暂不</button>
      </span>
    </div>
    <div
      v-else-if="!demoMode && importDone !== null"
      class="mb-3 flex shrink-0 flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs text-ink-soft"
    >
      <template v-if="importDone > 0">
        <span>已导入 {{ importDone }} 个本地会话。</span>
        <button v-if="store.hasLocalBackup()" class="btn-ghost h-8 px-3" @click="clearBackup">
          清除本机备份
        </button>
      </template>
      <span v-else>本地会话导入未完成，可稍后刷新重试。</span>
    </div>

    <div
      v-if="context"
      class="mb-3 flex shrink-0 items-center gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-2.5"
    >
      <span class="chip shrink-0" :class="subjectSoft[subject]">
        <span :class="subjectText[subject]">{{ subjectNames[subject] }}</span>
      </span>
      <p class="truncate text-sm text-ink-soft">
        当前情境：<span class="font-medium text-ink">{{ context.title }}</span>
      </p>
    </div>

    <div class="relative min-h-0 flex-1 overflow-hidden" :class="{ 'coach-empty-region': isEmpty }">
      <div v-if="isEmpty && !imagesOpen" class="flex h-full overflow-y-auto">
        <div class="coach-empty-content w-full px-4 py-5 md:m-auto md:px-0 md:py-7">
          <EmptyState
            class="coach-empty-state"
            :icon="Sparkles"
            title="今天想练什么？"
            desc="打字、贴题目，或拍照识别后校对。教练先问思路，再给提示。"
          />
          <div class="mx-auto mt-3 flex max-w-md flex-wrap justify-center gap-2 md:mt-4">
            <button
              v-for="s in startersFor(subject)"
              :key="s"
              class="min-h-10 rounded-full border border-line bg-surface px-4 py-2 text-xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
              @click="useStarter(s)"
            >{{ s }}</button>
          </div>
        </div>
      </div>

      <CoachMessageList
        v-else-if="!isEmpty"
        :key="active?.id ?? 'empty'"
        class="h-full"
        :conversation-id="active?.id ?? null"
        :messages="messages"
        @retry="onRetry"
      />
    </div>

    <div
      v-if="followUps.length"
      class="mt-3 flex shrink-0 flex-wrap items-center gap-2 [@media(max-width:767px)_and_(max-height:640px)]:hidden"
    >
      <span class="text-2xs text-ink-faint">接下来</span>
      <button
        v-for="f in followUps"
        :key="f"
        class="min-h-10 rounded-full border border-line bg-surface px-4 py-2 text-xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
        @click="useStarter(f)"
      >{{ f }}</button>
    </div>

    <div class="mt-2 min-h-0 shrink-0 space-y-2">
      <div class="flex items-center justify-between gap-2">
        <button
          ref="imageToggleRef"
          type="button"
          class="btn-ghost h-11 min-w-0 px-2.5 text-xs"
          :disabled="loadingHistory"
          :aria-expanded="imagesOpen"
          :aria-controls="imagePanelId"
          @click="imagesOpen = !imagesOpen"
        >
          <ImagePlus class="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{{ currentDraft.review ? '校对图片文字' : '拍照 / 图片' }}</span>
          <ChevronDown class="h-3.5 w-3.5 shrink-0 transition-transform" :class="{ 'rotate-180': imagesOpen }" aria-hidden="true" />
        </button>
        <details v-if="!demoMode" class="relative text-xs text-ink-soft">
          <summary class="cursor-pointer rounded-lg px-2 py-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink-soft">对话设置</summary>
          <div class="absolute bottom-full right-0 z-10 mb-1 w-64 space-y-2 rounded-xl border border-line bg-surface p-3 shadow-pop">
            <label class="flex cursor-pointer items-center gap-2 text-xs text-ink">
              <input type="checkbox" :checked="store.memoryEnabled" class="h-4 w-4 accent-ink" @change="store.setMemoryEnabled(($event.target as HTMLInputElement).checked)" />
              引用我的记忆库
            </label>
            <p class="text-xs leading-5">开启后会检索记忆库，并可能将内容发送给 AI 服务。</p>
            <p v-if="micSupported" class="text-xs leading-5">录音会上传到语音转写服务，结果先填入草稿。</p>
          </div>
        </details>
      </div>
      <CoachImageInput
        v-if="imagesOpen"
        :id="imagePanelId"
        :key="sessionVersion"
        :conversation-id="store.activeId"
        :session-version="sessionVersion"
        :model-value="currentDraft.review"
        @update:model-value="onOcrText"
        @insert="insertOcr"
        @close="closeImages"
      />
      <p v-if="sendError" role="alert" class="text-xs leading-5 text-danger">{{ sendError }}</p>
      <ChatInput
        ref="inputRef"
        class="coach-input"
        v-model="draft"
        :status="inputStatus"
        :max-length="2000"
        :max-height="120"
        :placeholder="loadingHistory ? '正在加载会话…' : '说说你卡在哪一步…'"
        @send="doSend"
        @stop="onStop"
      >
        <template #leading>
          <DictateButton :key="sessionVersion" @transcript="onDictateTranscript" />
        </template>
        <template #send-icon>
          <span class="flex items-center gap-1.5"><Sparkles class="h-3.5 w-3.5" />发送</span>
        </template>
        <template #stop-icon>
          <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-[3px] bg-ink/70" />停止</span>
        </template>
        <template #footer="{ length, max, over }">
          <div class="flex items-center justify-between gap-3">
            <span class="text-2xs leading-5 text-ink-soft">{{ over ? '草稿超出上限，请缩短后发送' : demoMode ? '演示回复，不消耗 AF' : '发送消息可能消耗 AF' }}</span>
            <span
              class="shrink-0 tabular-nums text-2xs"
              :class="over ? 'font-medium text-danger' : 'text-ink-faint'"
            >{{ length }} / {{ max }}</span>
          </div>
        </template>
      </ChatInput>
    </div>
  </div>
</template>

<style scoped>
.coach-empty-region {
  container: coach-empty / size;
}

.coach-input :deep(button[type='submit']:not(:disabled)) {
  @apply bg-brand text-on-accent hover:bg-brand/90;
}

.coach-empty-state :deep(p:first-of-type) {
  @apply font-display font-medium;
}

@container coach-empty (max-height: 240px) {
  .coach-empty-content {
    @apply px-2 py-1;
  }
  .coach-empty-state {
    @apply px-0 py-2;
  }
}

@container coach-empty (max-height: 165px) {
  .coach-empty-state > :deep(span) {
    display: none;
  }
  .coach-empty-state > :deep(p:first-of-type) {
    margin-top: 0;
  }
}
</style>
