<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowDown, BookmarkPlus, Copy, RefreshCw } from 'lucide-vue-next'
import { ChatMessage, TypingIndicator } from 'xiaobo-ui'
import { useCoachStore, type CoachMessage } from '@/stores/coach'
import { saveWritingPractice } from '@/api/writingPractice'
import { useAuthStore } from '@/stores/auth'
import { formatClock, shortRequestId } from './context'
import CoachArtifactView from './CoachArtifact.vue'

const props = defineProps<{
  conversationId: string | null
  messages: CoachMessage[]
}>()

const emit = defineEmits<{
  retry: [messageId: string]
}>()

const WINDOW = 30
const visibleCount = ref(WINDOW)
const scrollRef = ref<HTMLElement | null>(null)
const atBottom = ref(true)
const copiedId = ref<string | null>(null)
const copyFailedId = ref<string | null>(null)
const coach = useCoachStore()
const auth = useAuthStore()
const savingIds = ref<Set<string>>(new Set())
const savedIds = ref<Set<string>>(new Set())
const saveErrors = ref<Record<string, string>>({})
const isChinese = computed(() => coach.conversations.find((item) => item.id === props.conversationId)?.context?.subject === 'chinese')
let copiedTimer: ReturnType<typeof setTimeout> | undefined
let disposed = false

const visible = () => props.messages.slice(-visibleCount.value)
const hasEarlier = () => props.messages.length > visibleCount.value

function scrollToBottom(behavior: ScrollBehavior = 'auto') {
  const el = scrollRef.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior })
  atBottom.value = true
}

function onScroll() {
  const el = scrollRef.value
  if (!el) return
  atBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}

async function loadEarlier() {
  const el = scrollRef.value
  if (!el) return
  const prevTop = el.scrollTop
  const prevHeight = el.scrollHeight
  visibleCount.value += WINDOW
  await nextTick()
  el.scrollTop = el.scrollHeight - prevHeight + prevTop
}

async function copyMessage(m: CoachMessage) {
  if (!m.content) return
  let ok = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(m.content)
      ok = true
    } else {
      const ta = document.createElement('textarea')
      ta.value = m.content
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      ok = document.execCommand('copy')
      ta.remove()
    }
  } catch {
    ok = false
  }
  if (disposed) return
  copiedId.value = ok ? m.id : null
  copyFailedId.value = ok ? null : m.id
  if (copiedTimer) clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => {
    copiedId.value = null
    copyFailedId.value = null
  }, 1600)
}

async function savePractice(message: CoachMessage) {
  if (!message.content.trim() || message.status !== 'done' || !isChinese.value || savingIds.value.has(message.id) || savedIds.value.has(message.id)) return
  const conversation = coach.conversations.find((item) => item.id === props.conversationId)
  const conversationId = props.conversationId
  const identity = auth.user?.id
  const messageId = String(message.serverId ?? message.id)
  savingIds.value = new Set([...savingIds.value, message.id])
  delete saveErrors.value[message.id]
  try {
    await saveWritingPractice({
      title: `${conversation?.context?.title || '写作教练'} · AI 示范`,
      kind: 'ai_revision',
      content: message.content,
      source: conversation?.context?.source || '/coach',
      metadata: {
        conversationId,
        messageId,
        origin: 'ai',
        subject: 'chinese',
      },
    }, { idempotencyKey: `practice:${conversationId}:${messageId}` })
    if (!disposed && props.conversationId === conversationId && auth.user?.id === identity) savedIds.value = new Set([...savedIds.value, message.id])
  } catch (cause) {
    if (!disposed && props.conversationId === conversationId && auth.user?.id === identity) saveErrors.value[message.id] = cause instanceof Error ? cause.message : '保存失败，请重试'
  } finally {
    savingIds.value.delete(message.id)
    savingIds.value = new Set(savingIds.value)
  }
}

onMounted(async () => {
  await nextTick()
  scrollToBottom('auto')
})

onBeforeUnmount(() => {
  disposed = true
  if (copiedTimer) clearTimeout(copiedTimer)
})

watch(
  () => [props.conversationId, auth.user?.id],
  async () => {
    savedIds.value = new Set()
    saveErrors.value = {}
    visibleCount.value = WINDOW
    atBottom.value = true
    await nextTick()
    scrollToBottom('auto')
  },
)

watch(
  () => props.messages.length,
  async (len, old) => {
    const added = props.messages.slice(old)
    if (added.some((m) => m.role === 'user')) atBottom.value = true
    if (atBottom.value) {
      await nextTick()
      scrollToBottom('auto')
    }
  },
)

watch(
  () => [props.messages[props.messages.length - 1]?.content, props.messages[props.messages.length - 1]?.artifacts?.length],
  async () => {
    if (!atBottom.value) return
    await nextTick()
    scrollToBottom('auto')
  },
)
</script>

<template>
  <div
    ref="scrollRef"
    role="log"
    aria-label="教练对话"
    aria-live="off"
    class="h-full min-w-0 overflow-x-hidden overflow-y-auto overscroll-contain px-1 pb-4 md:px-2"
    @scroll.passive="onScroll"
  >
    <div v-if="hasEarlier()" class="flex justify-center py-2">
      <button class="btn-ghost h-9 text-xs" @click="loadEarlier">
        加载更早的 {{ Math.min(WINDOW, messages.length - visibleCount) }} 条
      </button>
    </div>

    <div class="space-y-5">
      <template v-for="m in visible()" :key="m.id">
        <TypingIndicator v-if="m.status === 'pending'" label="教练正在思考" />

        <ChatMessage
          v-else
          :role="m.role"
          :text="m.content"
          :status="m.status"
          :error-code="m.errorCode"
          :time="formatClock(m.createdAt)"
        >
          <CoachArtifactView v-for="(artifact, index) in m.artifacts" :key="index" :artifact="artifact" />
          <template v-if="m.status === 'error' || m.status === 'aborted'" #actions>
            <button
              class="btn-ghost h-10 px-3 text-xs"
              :aria-label="m.status === 'aborted' ? '重新生成这条回复' : '重试这条回复'"
              @click="emit('retry', m.id)"
            >
              <RefreshCw class="h-3.5 w-3.5" />{{ m.status === 'aborted' ? '重新生成' : '重试' }}
            </button>
            <button
              v-if="m.content"
              class="btn-ghost h-10 px-3 text-xs"
              aria-label="复制这条消息"
              @click="copyMessage(m)"
            >
              <Copy class="h-3.5 w-3.5" />{{
                copiedId === m.id ? '已复制' : copyFailedId === m.id ? '复制失败' : '复制'
              }}
            </button>
            <span
              v-if="m.requestId"
              class="self-center font-mono text-2xs text-ink-faint"
              :title="shortRequestId(m.requestId)"
            >#{{ shortRequestId(m.requestId) }}</span>
          </template>

          <template v-else-if="m.content" #actions>
            <span
              v-if="m.memoryCount !== undefined && m.memoryCount > 0"
              class="chip h-7 bg-brand/[0.06] text-brand"
              title="本次回复检索了你的记忆库"
            >已引用 {{ m.memoryCount }} 条记忆</span>
            <button
              class="btn-ghost h-10 px-3 text-xs"
              :class="copyFailedId === m.id ? 'text-danger' : ''"
              aria-label="复制这条消息"
              @click="copyMessage(m)"
            >
              <Copy class="h-3.5 w-3.5" />{{
                copiedId === m.id ? '已复制' : copyFailedId === m.id ? '复制失败' : '复制'
              }}
            </button>
            <button
              v-if="m.role === 'assistant' && m.status === 'done' && isChinese"
              type="button"
              class="btn-ghost h-10 px-3 text-xs"
              :disabled="savingIds.has(m.id) || savedIds.has(m.id)"
              @click="savePractice(m)"
            ><BookmarkPlus class="h-3.5 w-3.5" />{{ savingIds.has(m.id) ? '保存中…' : savedIds.has(m.id) ? '已存到我的练习' : '存到我的练习' }}</button>
            <RouterLink v-if="savedIds.has(m.id)" to="/library?tab=practice" class="btn-ghost h-10 px-3 text-xs">查看我的练习</RouterLink>
            <span v-if="saveErrors[m.id]" class="w-full text-xs text-danger" role="alert">{{ saveErrors[m.id] }}</span>
          </template>
        </ChatMessage>
      </template>
    </div>

    <Transition name="fade-slide">
      <button
        v-if="!atBottom"
        class="sticky bottom-2 left-1/2 z-[1] -translate-x-1/2 rounded-full border border-line bg-surface px-4 text-xs font-medium text-ink-soft shadow-pop"
        style="height: 2.75rem"
        aria-label="回到最新消息"
        @click="scrollToBottom('smooth')"
      >
        <span class="flex items-center gap-1.5"><ArrowDown class="h-3.5 w-3.5" />回到最新</span>
      </button>
    </Transition>
  </div>
</template>
