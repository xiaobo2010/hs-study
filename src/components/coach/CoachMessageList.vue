<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowDown, BookmarkPlus, Copy, RefreshCw, Wand2 } from '@lucide/vue'
import { ChatMessage, TypingIndicator } from 'xiaobo-ui'
import { useCoachStore, type CoachMessage, type CoachToolEvent } from '@/stores/coach'
import { saveWritingPractice } from '@/api/writingPractice'
import { useAuthStore } from '@/stores/auth'
import { coachErrorText, coachToolErrorText } from './errors'
import { formatClock, shortRequestId } from './context'
import CoachArtifactView from './CoachArtifact.vue'
import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'
import { anchorScrollTop, resolveScrollIntent } from './scroll-follow'

const props = withDefaults(defineProps<{
  conversationId: string | null
  messages: CoachMessage[]
  suggestable?: boolean
  retryDisabled?: boolean
  chinese?: boolean
}>(), { suggestable: false, retryDisabled: false, chinese: false })

const emit = defineEmits<{
  retry: [messageId: string]
  suggest: [text: string]
}>()

const WINDOW = 30
const visibleCount = ref(WINDOW)
const scrollRef = ref<HTMLElement | null>(null)
const contentRef = ref<HTMLElement | null>(null)
const atBottom = ref(true)
const copiedId = ref<string | null>(null)
const copyFailedId = ref<string | null>(null)
const coach = useCoachStore()
const auth = useAuthStore()
const savingIds = ref<Set<string>>(new Set())
const savedIds = ref<Set<string>>(new Set())
const saveErrors = ref<Record<string, string>>({})
const isChinese = computed(() => coach.conversations.find((item) => item.id === props.conversationId)?.context?.subject === 'chinese')
const TOOL_LABELS: Record<string, string> = {
  search_references: '检索学科资料', search_web: '搜索网页', read_web_page: '读取网页',
  fetch_web_resource: '抓取公开资料', read_web_capture: '读取已保存快照',
  read_courseware_pages: '读取课件', get_math_bank_contract: '读取题库规则',
  propose_math_questions: '整理题目候选', search_memories: '检索个人记忆',
  read_memory: '读取个人记忆', save_memory: '保存个人记忆',
  plot_function: '绘制函数图像', render_mermaid: '绘制结构图',
  get_learning_profile: '查看学习档案', list_mistakes: '查看错题记录',
  read_mistake: '读取错题详情', calculate_math: '数学计算',
  ocr_attached_asset: '识别附加图片', search_math_bank: '检索数学题库',
  read_math_bank_question: '读取数学题', search_my_library: '检索资料库',
  read_reference_context: '读取资料上下文',
}
let copiedTimer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let followFrame: number | null = null
let resizeObserver: ResizeObserver | null = null
let lastFollowTop = 0

const visible = computed(() => props.messages.slice(-visibleCount.value))
const hasEarlier = computed(() => props.messages.length > visibleCount.value)

function scheduleFrame(cb: () => void): number {
  if (typeof requestAnimationFrame === 'function') return requestAnimationFrame(cb)
  return setTimeout(cb, 16) as unknown as number
}

function cancelFrame(id: number) {
  if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(id)
  else clearTimeout(id)
}

function flushFollow() {
  followFrame = null
  if (disposed || !atBottom.value) return
  const el = scrollRef.value
  if (!el) return
  el.scrollTop = el.scrollHeight
  lastFollowTop = el.scrollTop
}

function scheduleFollow() {
  if (disposed || followFrame !== null) return
  followFrame = scheduleFrame(flushFollow)
}

function scrollToBottom(behavior: ScrollBehavior = 'auto') {
  const el = scrollRef.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior })
  if (behavior === 'auto') {
    atBottom.value = true
    lastFollowTop = el.scrollTop
  }
}

function onScroll() {
  const el = scrollRef.value
  if (!el) return
  const intent = resolveScrollIntent({
    scrollHeight: el.scrollHeight,
    scrollTop: el.scrollTop,
    clientHeight: el.clientHeight,
    lastFollowTop,
    atBottom: atBottom.value,
  })
  atBottom.value = intent.atBottom
  lastFollowTop = intent.lastFollowTop
  if (intent.follow) scheduleFollow()
}

async function loadEarlier() {
  const el = scrollRef.value
  if (!el) return
  const prevTop = el.scrollTop
  const prevHeight = el.scrollHeight
  visibleCount.value += WINDOW
  await nextTick()
  if (disposed) return
  el.scrollTop = anchorScrollTop(prevHeight, el.scrollHeight, prevTop)
  atBottom.value = false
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

function toolLabel(event: CoachToolEvent): string {
  return TOOL_LABELS[event.name] ?? '学习工具'
}

function toolOutcome(event: CoachToolEvent): string {
  if (event.status === 'running') return '进行中'
  if (event.status === 'success') {
    return typeof event.durationMs === 'number' ? `完成 · ${(event.durationMs / 1000).toFixed(1)} 秒` : '完成'
  }
  const elapsed = typeof event.durationMs === 'number' ? ` · ${(event.durationMs / 1000).toFixed(1)} 秒` : ''
  return `${coachToolErrorText(event.code)}${elapsed}`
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

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      if (atBottom.value) scheduleFollow()
    })
    if (contentRef.value) resizeObserver.observe(contentRef.value)
    if (scrollRef.value) resizeObserver.observe(scrollRef.value)
  }
  nextTick(() => scrollToBottom('auto'))
})

onBeforeUnmount(() => {
  disposed = true
  if (copiedTimer) clearTimeout(copiedTimer)
  if (followFrame !== null) cancelFrame(followFrame)
  followFrame = null
  resizeObserver?.disconnect()
  resizeObserver = null
})

watch(
  () => [props.conversationId, auth.user?.id],
  async () => {
    savedIds.value = new Set()
    saveErrors.value = {}
    visibleCount.value = WINDOW
    atBottom.value = true
    await nextTick()
    if (disposed) return
    scrollToBottom('auto')
  },
)

watch(
  () => props.messages.length,
  (len, old) => {
    const added = props.messages.slice(old)
    if (added.some((m) => m.role === 'user')) atBottom.value = true
    if (atBottom.value) scheduleFollow()
  },
)
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <div
      ref="scrollRef"
      role="log"
      aria-label="教练对话"
      aria-live="off"
      class="min-h-0 flex-1 overflow-x-hidden overflow-y-auto overscroll-contain px-1 pb-4 md:px-2"
      @scroll.passive="onScroll"
    >
      <div v-if="hasEarlier" class="flex justify-center py-2">
        <button class="btn-ghost h-9 text-xs" @click="loadEarlier">
          加载更早的 {{ Math.min(WINDOW, messages.length - visibleCount) }} 条
        </button>
      </div>

      <div ref="contentRef" class="space-y-5">
        <template v-for="m in visible" :key="m.id">
          <div
            v-if="m.role === 'assistant' && m.progressPhase === 'analysis'"
            class="rounded-xl border px-3.5 py-3 text-xs leading-5 text-ink-soft"
            :class="chinese ? 'border-chinese/20 bg-chinese/[0.035]' : 'border-brand/20 bg-brand/[0.035]'"
            role="status"
            aria-live="polite"
          >AI 正在分析问题并判断是否需要检索资料、个人记忆或调用学习工具。可能需要一点时间，调用细节会显示在这里。</div>
          <section
            v-if="m.role === 'assistant' && m.toolEvents?.length"
            class="space-y-2 rounded-xl border border-line bg-surface/80 p-3"
            aria-label="AI 工具调用记录"
          >
            <h3 class="text-xs font-medium text-ink">AI 工具调用记录</h3>
            <p class="text-2xs leading-5 text-ink-faint">以下摘要由 AI 生成，仅用于说明调用意图；结果以最终回复与资料卡片为准。</p>
            <article
              v-for="event in m.toolEvents"
              :key="event.id"
              class="rounded-lg bg-ink/[0.025] px-3 py-2.5"
              :aria-label="`${toolLabel(event)}：${toolOutcome(event)}`"
            >
              <div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <b class="text-xs font-medium text-ink">{{ toolLabel(event) }}</b>
                <span class="text-2xs" :class="event.status === 'error' ? 'text-danger' : event.status === 'running' ? (chinese ? 'text-chinese' : 'text-brand') : 'text-success'">{{ toolOutcome(event) }}</span>
              </div>
              <p class="mt-1 text-2xs leading-5 text-ink-soft">第 {{ event.round }} 轮 · {{ event.description }}</p>
              <p class="mt-1 break-words text-2xs leading-5 text-ink-faint">{{ event.summary }}</p>
              <ChineseOvenLoader v-if="chinese && event.status === 'running'" compact class="mt-2" />
            </article>
          </section>
          <div v-if="m.status === 'pending' && chinese" class="flex flex-wrap items-center gap-2 py-1">
            <ChineseOvenLoader compact />
            <span class="text-2xs leading-5 text-ink-faint">教练正在思考</span>
          </div>
          <TypingIndicator v-else-if="m.status === 'pending'" label="教练正在思考" />
          <ChatMessage
            v-else
            :role="m.role"
            :text="m.content"
            :status="m.status"
            :error-code="m.errorCode"
            :error-text="coachErrorText(m.errorCode)"
            :time="formatClock(m.createdAt)"
          >
            <template v-for="(artifact, index) in m.artifacts" :key="index">
              <section
                v-if="m.status === 'streaming'"
                class="my-3 min-w-0 overflow-hidden rounded-xl border border-line bg-paper/70"
                :aria-label="artifact.title || (artifact.type === 'plot' ? '函数图像' : artifact.type === 'mermaid' ? '学习导图' : '网页来源')"
              >
                <header class="flex flex-wrap items-center justify-between gap-1 border-b border-line/70 px-3 py-2">
                  <h4 class="min-w-0 break-words text-xs font-semibold text-ink">{{ artifact.title || (artifact.type === 'plot' ? '函数图像' : artifact.type === 'mermaid' ? '学习导图' : '网页来源') }}</h4>
                  <span class="shrink-0 text-2xs text-ink-faint">{{ artifact.type === 'plot' ? '本地交互图' : artifact.type === 'mermaid' ? '结构图' : '待核实' }}</span>
                </header>
                <div class="flex items-center gap-2 px-3 py-3 text-2xs text-ink-faint">
                  <span class="inline-block h-3 w-3 animate-pulse rounded-full bg-ink/10" aria-hidden="true"></span>
                  {{ artifact.type === 'plot' ? '图像生成中…' : artifact.type === 'mermaid' ? '导图生成中…' : '来源生成中…' }}
                </div>
              </section>
              <CoachArtifactView v-else :artifact="artifact" />
            </template>
            <template v-if="m.status === 'error' || m.status === 'aborted'" #actions>
              <button
                class="btn-ghost h-10 px-3 text-xs"
                :aria-label="m.status === 'aborted' ? '重新生成这条回复' : '重试这条回复'"
                :disabled="retryDisabled"
                :title="retryDisabled ? '历史复盘为只读，请返回当前复盘后重试' : undefined"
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
                v-if="m.role === 'assistant' && m.status === 'done' && suggestable && m.content"
                type="button"
                class="btn-ghost h-10 px-3 text-xs"
                aria-label="把这条回复作为修改建议"
                @click="emit('suggest', m.content)"
              ><Wand2 class="h-3.5 w-3.5" />用作修改建议</button>
              <button
                v-if="m.role === 'assistant' && m.status === 'done' && isChinese"
                type="button"
                class="btn-ghost h-10 px-3 text-xs"
                :disabled="savingIds.has(m.id) || savedIds.has(m.id)"
                @click="savePractice(m)"
              ><BookmarkPlus class="h-3.5 w-3.5" />{{ savingIds.has(m.id) ? '保存中…' : savedIds.has(m.id) ? '已存到我的练习' : '存到我的练习' }}</button>
              <RouterLink v-if="savedIds.has(m.id)" :to="chinese ? '/chinese/practices' : '/library?tab=practice'" class="btn-ghost h-10 px-3 text-xs">查看我的练习</RouterLink>
              <span v-if="saveErrors[m.id]" class="w-full text-xs text-danger" role="alert">{{ saveErrors[m.id] }}</span>
            </template>
          </ChatMessage>
        </template>
      </div>
    </div>

    <Transition name="fade-slide">
      <div v-if="!atBottom" class="flex shrink-0 justify-center px-1 pb-2 pt-1">
        <button
          class="rounded-full border border-line bg-surface px-4 text-xs font-medium text-ink-soft shadow-pop"
          style="height: 2.75rem"
          aria-label="回到最新消息"
          @click="scrollToBottom('smooth')"
        >
          <span class="flex items-center gap-1.5"><ArrowDown class="h-3.5 w-3.5" />回到最新</span>
        </button>
      </div>
    </Transition>
  </div>
</template>
