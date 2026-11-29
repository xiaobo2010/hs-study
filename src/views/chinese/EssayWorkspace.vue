<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { BookMarked, FileText, MessageCircle, Send } from '@lucide/vue'
import { fetchEssayReview, submitEssayForReview } from '@/api/chinese'
import EssayReview from '@/components/EssayReview.vue'
import OcrInput from '@/components/OcrInput.vue'
import { useMock } from '@/lib/mode'
import type { CompositionTopic, EssayReviewData } from '@/mock/types'
import CompositionTopicCard from './CompositionTopicCard.vue'
import CompositionExitHeader from './CompositionExitHeader.vue'
import WritingHistory from './WritingHistory.vue'
import WritingMasthead from './WritingMasthead.vue'
import WritingMaterialPicker from './WritingMaterialPicker.vue'
import { appendRecognizedText, useWritingLeaveGuard, writingErrorText } from './writingDraft'
import { askCoachEssay } from './wenshuCoach'
import { takeHandoff } from './wenshuStore'

const route = useRoute()
const history = computed(() => route.query.tab === 'history')
const topic = ref<CompositionTopic | null>(null)
const topicText = ref('')
const presetTopicText = ref('')
const draftVersion = ref(0)
let topicRevision = 0
const title = ref('')
const text = ref('')
const materialIds = ref<number[]>([])
const review = ref<EssayReviewData | null>(null)
const reviewing = ref(false)
const reviewError = ref('')
const workId = ref<number | null>(null)
const versionId = ref<number | null>(null)

const snapshot = () => JSON.stringify([title.value, text.value, materialIds.value, topic.value ? '' : topicText.value])
const saved = ref(snapshot())
useWritingLeaveGuard(() => snapshot() !== saved.value, '有尚未提交的作文修改，确定离开吗？', () => reviewing.value)

function appendOcr(recognized: string) {
  if (!reviewing.value) text.value = appendRecognizedText(text.value, recognized)
}

function askCoach() {
  askCoachEssay(topicText.value, text.value, route.fullPath)
}

function invalidateTopic(initial = false) {
  if (!initial) topicRevision++
  review.value = null
  workId.value = null
  versionId.value = null
  reviewError.value = ''
}

onMounted(async () => {
  const handoff = history.value ? null : takeHandoff('essay')
  if (handoff) {
    title.value = handoff.title ?? ''
    text.value = handoff.text
    presetTopicText.value = handoff.topicText ?? ''
    saved.value = snapshot()
  }
  if (history.value || !useMock || handoff) return
  const revision = topicRevision
  try {
    const example = await fetchEssayReview()
    if (revision !== topicRevision || reviewing.value || versionId.value !== null || snapshot() !== saved.value) return
    review.value = example
    if (snapshot() === saved.value) {
      text.value = example.paragraphs.map((paragraph) => paragraph.text).join('\n')
      saved.value = snapshot()
    }
  } catch (err) {
    reviewError.value = writingErrorText(err)
  }
})

async function submitEssay() {
  if (reviewing.value || !text.value.trim()) return
  reviewing.value = true
  reviewError.value = ''
  try {
    const result = await submitEssayForReview({
      topicId: topic.value?.id,
      topicText: topicText.value.trim() || undefined,
      title: title.value.trim() || undefined,
      text: text.value,
      workId: workId.value ?? undefined,
      materialIds: materialIds.value,
    })
    review.value = result.review
    workId.value = result.workId
    versionId.value = result.versionId
    saved.value = snapshot()
  } catch (err) {
    reviewError.value = writingErrorText(err)
  } finally {
    reviewing.value = false
  }
}

function startNewEssay() {
  if (snapshot() !== saved.value && !window.confirm('有尚未提交的作文修改，确定新写一篇吗？')) return
  draftVersion.value++
  title.value = ''
  text.value = ''
  materialIds.value = []
  review.value = null
  workId.value = null
  versionId.value = null
  reviewError.value = ''
  saved.value = snapshot()
}
</script>

<template>
  <div class="min-w-0">
    <CompositionExitHeader title="作文批改">
      <nav class="order-3 flex w-full flex-wrap items-center gap-1 sm:order-none sm:ml-4 sm:w-auto" aria-label="作文批改工作区">
        <RouterLink
          to="/chinese/composition/essay"
          class="chip border"
          :class="history ? 'border-line text-ink-soft' : 'border-chinese/30 bg-chinese/[0.06] text-chinese'"
          :aria-current="!history ? 'page' : undefined"
        ><FileText class="h-3.5 w-3.5" aria-hidden="true" /> 写作与批改</RouterLink>
        <RouterLink
          to="/chinese/composition/essay?tab=history"
          class="chip border"
          :class="history ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          :aria-current="history ? 'page' : undefined"
        ><BookMarked class="h-3.5 w-3.5" aria-hidden="true" /> 习作库</RouterLink>
      </nav>
    </CompositionExitHeader>
    <WritingMasthead
      class="mt-4"
      title="作文批改"
      description="录入议论文，检查观点、论据与分析，查看逐段批注和评分参考。"
      artwork="essay"
    />

    <div v-show="!history" class="space-y-4">
      <div class="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(15rem,0.38fr)]">
        <CompositionTopicCard v-model="topic" v-model:topic-text="topicText" class="xl:col-start-2 xl:row-start-1" :preset-topic="presetTopicText" :disabled="reviewing || history" @changed="invalidateTopic" />
        <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6 xl:col-start-1 xl:row-start-1" aria-label="编辑习作">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="font-display text-xl font-medium text-ink">习作草稿</h2>
            <button v-if="workId" type="button" class="btn-ghost h-8" :disabled="reviewing" @click="startNewEssay">新写一篇</button>
          </div>
          <div>
            <label for="essay-title" class="label">标题（可选）</label>
            <input id="essay-title" v-model="title" class="input" placeholder="例如：向内寻找答案" :disabled="reviewing" />
          </div>
          <div>
            <label for="essay-text" class="label">作文正文</label>
            <textarea
              id="essay-text"
              v-model="text"
              rows="8"
              class="input block resize-y !text-base sm:min-h-[22rem]"
              placeholder="输入或粘贴全文，也可拍照识别。"
              aria-describedby="essay-ocr-hint"
              :disabled="reviewing"
            />
          </div>
          <details class="rounded-xl border border-line/70 px-3.5 py-2.5">
            <summary class="cursor-pointer text-xs leading-6 text-ink-faint">辅助工具：拍照识别与素材引用</summary>
            <div class="mt-3 space-y-3">
              <div class="space-y-2">
                <OcrInput :target-key="`${topic?.id ?? 'custom'}:${draftVersion}`" :disabled="reviewing || history" @recognized="appendOcr" />
                <p id="essay-ocr-hint" class="text-xs leading-5 text-ink-faint">识别文字追加到文末，提交前可改。</p>
              </div>
              <WritingMaterialPicker v-model="materialIds" :max="10" :disabled="reviewing" />
            </div>
          </details>
          <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
            <p class="text-xs text-ink-faint">{{ text.trim().length }} 字</p>
            <button type="button" class="btn-ghost min-h-11 sm:ml-auto" :disabled="reviewing || (!topicText.trim() && !text.trim())" @click="askCoach"><MessageCircle class="h-4 w-4" aria-hidden="true" />问写作教练</button>
            <button type="button" class="btn-ink" :disabled="reviewing || !text.trim()" @click="submitEssay">
              <Send class="h-4 w-4" aria-hidden="true" />{{ reviewing ? '批改中…' : '提交批改' }}
            </button>
          </div>
          <p v-if="reviewing" class="text-sm text-ink-faint" role="status">评析中，草稿已保留</p>
          <p v-if="reviewError" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
            批改失败：{{ reviewError }}
          </p>
          <p v-if="versionId && !useMock" class="text-xs text-ink-faint" role="status">已存入习作库；再次提交会生成新版本。</p>
        </section>
      </div>
      <EssayReview v-if="review" :review="review" accent="chinese" />
    </div>

    <WritingHistory v-if="history" />
  </div>
</template>
