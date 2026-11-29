<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Archive, BookMarked, Copy, Send, Sparkles } from '@lucide/vue'
import { submitEssayForReview } from '@/api/chinese'
import EssayReview from '@/components/EssayReview.vue'
import { useAuthStore } from '@/stores/auth'
import type { EssayReviewData } from '@/mock/types'
import { writingErrorText } from './writingDraft'
import { askCoachPolish } from './wenshuCoach'
import { count } from './wenshuEngine'
import { usePracticeSaver } from './wenshuPracticeSave'
import { copyText, showToast } from './wenshuStore'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import { flowArchivePayload, flowFullText, flowReviewContentKey, flowTransitionBlockers } from './compositionFlow'
import type { WenshuEssay, WenshuFlowDoc, WenshuFlowReviewSession } from './wenshuTypes'

const props = withDefaults(
  defineProps<{ doc: WenshuFlowDoc; session: WenshuFlowReviewSession<EssayReviewData>; essays?: WenshuEssay[]; disabled?: boolean }>(),
  { essays: () => [], disabled: false },
)
const emit = defineEmits<{ reviewed: [ok: boolean]; archived: [ok: boolean] }>()

const route = useRoute()
const auth = useAuthStore()
const practice = usePracticeSaver()

const reviewing = ref(false)
const reviewError = ref('')
const saving = ref(false)
const archiveError = ref('')
let alive = true
let generation = 0

onBeforeUnmount(() => {
  alive = false
  generation += 1
})

watch(() => auth.user?.id ?? '', () => {
  generation += 1
  reviewing.value = false
  saving.value = false
  reviewError.value = ''
  archiveError.value = ''
})

const text = computed(() => flowFullText(props.doc))
const transitionBlockers = computed(() => flowTransitionBlockers(props.doc))
const ready = computed(() => count(text.value) >= 20 && !transitionBlockers.value.length && !props.disabled)
const contentKey = computed(() => flowReviewContentKey(props.doc))
const savedSameCopy = computed(() => Boolean(props.session.savedId) && props.session.savedSnapshot === contentKey.value)

watch(contentKey, () => {
  if (props.session.review) props.session.stale = true
})
watch(() => props.doc.questionId, () => {
  generation += 1
  reviewing.value = false
  saving.value = false
  reviewError.value = ''
  archiveError.value = ''
})

async function ensureAuthReady(): Promise<boolean> {
  if (auth.loaded) return true
  try {
    await auth.loadSession()
    return true
  } catch {
    return false
  }
}

async function runReview(): Promise<void> {
  if (!auth.loaded || reviewing.value || !ready.value) return
  reviewing.value = true
  reviewError.value = ''
  let ticket: number | null = null
  try {
    if (!(await ensureAuthReady())) {
      if (alive) reviewError.value = '登录状态未就绪，评析没有发出、也没消耗额度；草稿都还在，稍后重试。'
      return
    }
    if (!alive || !ready.value) return
    const session = props.session
    ticket = generation
    const requestKey = contentKey.value
    try {
      const result = await submitEssayForReview({
        topicText: props.doc.topicText.trim() || undefined,
        title: props.doc.title.trim() || undefined,
        text: text.value,
        workId: session.workId ?? undefined,
        materialIds: [],
      })
      if (!alive || ticket !== generation) return
      session.review = result.review
      session.workId = result.workId
      session.versionId = result.versionId
      session.stale = contentKey.value !== requestKey
      emit('reviewed', true)
    } catch (err) {
      if (!alive || ticket !== generation) return
      reviewError.value = writingErrorText(err)
      emit('reviewed', false)
    }
  } finally {
    if (alive && (ticket === null || ticket === generation)) reviewing.value = false
  }
}

function runPolish(): void {
  if (!auth.loaded || !ready.value) return
  const result = askCoachPolish(props.doc.topicText, text.value, route.fullPath)
  if (!result.sent) {
    showToast('已取消：先精简全文再润色')
  } else if (result.truncated) {
    showToast('全文超长只发了前段，这次教练做局部润色，成品不是全文')
  }
}

async function archive(): Promise<void> {
  if (!auth.loaded || saving.value || !ready.value || savedSameCopy.value) return
  saving.value = true
  archiveError.value = ''
  let ticket: number | null = null
  try {
    if (!(await ensureAuthReady())) {
      if (alive) archiveError.value = '登录状态未就绪，归档没有发出；草稿都还在，稍后重试。'
      return
    }
    if (!alive || !ready.value || savedSameCopy.value) return
    const session = props.session
    ticket = generation
    const requestKey = contentKey.value
    try {
      const payload = flowArchivePayload(props.doc)
      const result = await practice.save({
        title: `全文习作 · ${payload.title}`,
        kind: 'paragraph',
        content: payload.content,
        source: props.doc.questionId ? `flow:${props.doc.questionId}` : 'flow:custom',
        metadata: { ...payload.metadata, kind: 'essay_full', rev: session.savedCount + 1 },
      })
      if (!alive || ticket !== generation) return
      if (result.status === 'stale') return
      if (result.status === 'failed') {
        archiveError.value = result.error
        emit('archived', false)
        return
      }
      session.savedId = result.practice.id
      session.savedSnapshot = requestKey
      session.savedCount += 1
      showToast(session.savedCount > 1 ? `已存为第 ${session.savedCount} 版归档` : '已归档到我的练习')
      emit('archived', true)
    } catch (err) {
      if (!alive || ticket !== generation) return
      archiveError.value = writingErrorText(err)
      emit('archived', false)
    }
  } finally {
    if (alive && (ticket === null || ticket === generation)) saving.value = false
  }
}
</script>

<template>
  <section class="card min-w-0 p-4 sm:p-6" aria-label="AI 点评与润色、保存归档">
    <h2 class="font-display text-xl font-medium text-ink">AI 点评与润色 · 保存归档</h2>
    <div class="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
      <button type="button" class="btn-ink h-10" :disabled="!ready || reviewing || !auth.loaded" @click="runReview">
        <Send class="h-4 w-4" aria-hidden="true" />{{ reviewing ? '评析中…' : 'AI 点评' }}
      </button>
      <button type="button" class="btn-ghost h-10" :disabled="!ready || !auth.loaded" @click="runPolish">
        <Sparkles class="h-4 w-4" aria-hidden="true" />AI 润色
      </button>
      <button type="button" class="btn-ghost h-10" :disabled="!ready || saving || savedSameCopy || !auth.loaded" @click="archive">
        <Archive class="h-4 w-4" aria-hidden="true" />{{
          saving ? '归档中…' : savedSameCopy ? '已归档' : session.savedCount ? `存为第 ${session.savedCount + 1} 版` : '保存归档'
        }}
      </button>
      <button type="button" class="btn-ghost h-10" :disabled="!text.trim()" @click="copyText(text, '全文已复制')">
        <Copy class="h-4 w-4" aria-hidden="true" />复制全文
      </button>
      <span
        class="chip"
        :class="session.versionId ? (session.stale ? 'bg-warn/10 text-warn' : 'bg-success/10 text-success') : 'bg-ink/[0.06] text-ink-soft'"
      >{{
        session.versionId ? (session.stale ? '评析基于旧稿' : `已评析 · 习作版本 ${session.versionId}`) : 'AI 点评：未评析'
      }}</span>
      <span
        class="chip"
        :class="savedSameCopy ? 'bg-success/10 text-success' : session.savedCount ? 'bg-warn/10 text-warn' : 'bg-ink/[0.06] text-ink-soft'"
      >{{
        savedSameCopy ? '已归档（当前稿）' : session.savedCount ? `已存 ${session.savedCount} 版 · 当前稿未归档` : '归档：未存'
      }}</span>
    </div>

    <ChineseOvenLoader v-if="reviewing || saving" class="mt-3" />
    <p v-if="reviewing" class="mt-3 text-sm text-ink-faint" role="status">评析中，草稿已保留</p>
    <p v-if="saving" class="mt-3 text-sm text-ink-faint" role="status">正在保存到我的练习…</p>
    <p v-if="transitionBlockers.length" class="mt-3 text-xs leading-6 text-danger">
      过渡段 {{ transitionBlockers.join('、') }} 的「过渡句」还没写（必填），先补上再评析归档。
    </p>
    <p v-else-if="!ready" class="mt-3 text-xs leading-6 text-ink-faint">写到 20 字再评析</p>
    <p v-if="reviewError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
      点评失败：{{ reviewError }}，草稿仍在
    </p>
    <p v-if="archiveError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
      归档失败：{{ archiveError }}，草稿仍在
    </p>
    <p v-if="session.review && session.stale" class="mt-3 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="status">
      评析基于旧稿，改定后可再评一次
    </p>

    <EssayReview v-if="session.review" class="mt-5" :review="session.review" accent="chinese" />

    <div class="mt-5 border-t border-line pt-4" aria-label="查看现有范文">
      <div class="flex flex-wrap items-baseline gap-2">
        <b class="font-display text-lg font-medium text-ink">查看现有范文</b>
        <span class="text-xs text-ink-faint">同题范文，读完照着改</span>
      </div>
      <div v-if="essays.length" class="mt-3 space-y-1.5">
        <RouterLink
          v-for="essay in essays.slice(0, 5)"
          :key="essay.id"
          :to="{ path: '/chinese/composition', query: { w: 'essays', essay: essay.id } }"
          class="flex items-baseline gap-2 rounded-xl bg-ink/[0.03] px-3 py-2 transition-colors hover:bg-ink/[0.06]"
        >
          <BookMarked class="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
          <b class="min-w-0 break-words text-sm font-medium text-ink">{{ essay.title }}</b>
          <span class="ml-auto shrink-0 text-xs text-ink-faint">{{ essay.score ? essay.score + ' 分 · ' : '' }}{{ essay.exam }}</span>
        </RouterLink>
      </div>
      <p v-else class="mt-2 rounded-xl border border-dashed border-line px-3 py-5 text-center text-xs leading-5 text-ink-faint">
        这题还没有对应范文。可以去
        <RouterLink to="/chinese/composition?w=essays" class="underline">范文库</RouterLink>
        找相近写法。
      </p>
    </div>
  </section>
</template>
