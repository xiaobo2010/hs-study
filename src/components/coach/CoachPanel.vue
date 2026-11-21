<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Sparkles } from 'lucide-vue-next'
import { ChatInput, EmptyState, subjectNames, subjectSoft, subjectText } from 'xiaobo-ui'
import { useCoachStore } from '@/stores/coach'
import CoachMessageList from './CoachMessageList.vue'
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
const draft = ref('')
const importBusy = ref(false)
const importDone = ref<number | null>(null)

onMounted(() => {
  if (!demoMode) void store.ensureLoaded()
})

const active = computed(() => store.activeConversation)
const messages = computed(() => active.value?.messages ?? [])
const context = computed(() => active.value?.context ?? null)
const subject = computed(() => context.value?.subject ?? 'brand')
const isEmpty = computed(() => messages.value.length === 0)

const lastMessage = computed(() => messages.value[messages.value.length - 1])
const inputStatus = computed(() => {
  if (!store.isActiveBusy) return 'idle' as const
  return lastMessage.value?.status === 'pending' ? ('pending' as const) : ('streaming' as const)
})
const followUps = computed(() => {
  if (!lastMessage.value) return []
  if (lastMessage.value.role !== 'assistant') return []
  if (lastMessage.value.status !== 'done') return []
  if (store.isActiveBusy) return []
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

function ensureConversation() {
  if (!store.activeId) {
    void store.createConversation(context.value ?? undefined).then((id) => {
      store.selectConversation(id)
    })
  }
}

async function doSend() {
  const text = draft.value.trim()
  if (!text || store.isActiveBusy) return
  draft.value = ''
  await doSendText(text)
}

function useStarter(text: string) {
  draft.value = text
  inputRef.value?.focus()
}

function onDictateTranscript(text: string) {
  draft.value = appendTranscript(draft.value, text)
  inputRef.value?.focus()
}

async function doSendText(text: string) {
  const t = text.trim()
  if (!t || store.isActiveBusy) return
  ensureConversation()
  await store.send(t)
}

function onStop() {
  store.stop()
}

async function onRetry(messageId: string) {
  await store.retry(messageId)
}

function newConversation() {
  void store.createConversation(context.value ?? undefined).then((id) => {
    store.selectConversation(id)
  })
}

defineExpose({ newConversation })
</script>

<template>
  <div
    class="flex min-h-0 flex-col"
    :class="
      variant === 'drawer'
        ? 'h-full'
        : 'card h-full p-3 md:h-[calc(100dvh-17rem)] md:min-h-[26rem]'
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
      <div v-if="isEmpty" class="flex h-full overflow-y-auto">
        <div class="coach-empty-content w-full px-4 py-5 md:m-auto md:px-0 md:py-7">
          <EmptyState
            class="coach-empty-state"
            :icon="Sparkles"
            title="今天想练什么？"
            desc="说出具体的一题、一段或一个词，教练先问思路、再给提示，不直接给答案。"
          />
          <div class="mx-auto mt-3 flex max-w-md flex-wrap justify-center gap-2 md:mt-4">
            <button
              v-for="s in startersFor(subject)"
              :key="s"
              class="h-10 rounded-full border border-brand/20 bg-brand/[0.03] px-4 text-xs text-ink-soft transition-colors hover:border-brand/35 hover:bg-brand/[0.06] hover:text-brand"
              @click="useStarter(s)"
            >{{ s }}</button>
          </div>
        </div>
      </div>

      <CoachMessageList
        v-else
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
        class="h-10 rounded-full border border-brand/25 bg-brand/[0.04] px-4 text-xs text-brand transition-colors hover:bg-brand/[0.08]"
        @click="doSendText(f)"
      >{{ f }}</button>
    </div>

    <div v-if="!demoMode" class="mb-2 shrink-0">
      <div class="flex items-center gap-2">
        <button
          type="button"
          role="switch"
          :aria-checked="store.memoryEnabled"
          class="relative h-5 w-9 shrink-0 rounded-full transition-colors"
          :class="store.memoryEnabled ? 'bg-brand/70' : 'bg-ink/15'"
          aria-label="引用我的记忆库"
          @click="store.setMemoryEnabled(!store.memoryEnabled)"
        >
          <span
            class="absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all duration-150"
            :class="store.memoryEnabled ? 'left-[1.125rem]' : 'left-0.5'"
          />
        </button>
        <span class="text-xs font-medium text-ink-soft">引用我的记忆库</span>
      </div>
      <p class="mt-1 text-2xs leading-4 text-ink-faint">
        开启后对话会检索你的记忆库并可能将其内容发送给 AI 服务
      </p>
      <p v-if="micSupported && !demoMode" class="mt-1 text-2xs leading-4 text-ink-faint">
        麦克风录音上传到语音转写服务，转写结果先填入草稿，由你确认发送。
      </p>
    </div>

    <div class="mt-3 shrink-0">
      <ChatInput
        ref="inputRef"
        v-model="draft"
        :status="inputStatus"
        :max-length="2000"
        placeholder="描述你正在学的内容，或直接贴出题目…"
        @send="doSend"
        @stop="onStop"
      >
        <template #leading>
          <DictateButton @transcript="onDictateTranscript" />
        </template>
        <template #send-icon>
          <span class="flex items-center gap-1.5"><Sparkles class="h-3.5 w-3.5" />发送</span>
        </template>
        <template #stop-icon>
          <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-[3px] bg-ink/70" />停止</span>
        </template>
        <template #footer="{ length, max, over }">
          <div class="flex items-center justify-between gap-3">
            <span class="hidden text-2xs text-ink-faint md:block">Enter 发送 · Shift + Enter 换行</span>
            <span
              class="tabular-nums text-2xs"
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
