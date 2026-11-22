<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { MessageCircle, PenLine, Sparkles } from 'lucide-vue-next'
import { fetchFrameworkFeedback, fetchOutline } from '@/api/chinese'
import OcrInput from '@/components/OcrInput.vue'
import { useCoachStore } from '@/stores/coach'
import type { CompositionOutline, CompositionTopic, FrameworkFeedback } from '@/mock/types'
import CompositionTopicCard from './CompositionTopicCard.vue'
import WritingMasthead from './WritingMasthead.vue'
import WritingMaterialPicker from './WritingMaterialPicker.vue'
import { appendRecognizedText, useWritingLeaveGuard, writingErrorText } from './writingDraft'

const topic = ref<CompositionTopic | null>(null)
const coach = useCoachStore()
const topicText = ref('')
const draft = ref('')
const materialIds = ref<number[]>([])
const outlineMode = ref<'guided' | 'reference'>('guided')
const outline = ref<CompositionOutline | null>(null)
const feedback = ref<FrameworkFeedback | null>(null)
const pending = ref<'outline' | 'feedback' | null>(null)
const error = ref('')

const lines = computed(() => draft.value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))
const snapshot = () => JSON.stringify([draft.value, materialIds.value, topic.value ? '' : topicText.value])
const submitted = ref(snapshot())
useWritingLeaveGuard(() => snapshot() !== submitted.value, '有尚未提交的大纲修改，确定离开吗？', () => pending.value !== null)

watch(topicText, () => {
  outline.value = null
  feedback.value = null
  error.value = ''
})

const verdictStyle: Record<string, string> = {
  贴合: 'bg-success/10 text-success',
  亮点: 'bg-success/10 text-success',
  合格: 'bg-ink/[0.06] text-ink-soft',
  可行: 'bg-success/10 text-success',
  待调整: 'bg-warn/10 text-warn',
  需调整: 'bg-warn/10 text-warn',
  需重写: 'bg-danger/10 text-danger',
  不成立: 'bg-danger/10 text-danger',
}

function appendOcr(recognized: string) {
  if (!pending.value) draft.value = appendRecognizedText(draft.value, recognized)
}

function askCoach() {
  const content = `作文题目与要求：${topicText.value.slice(0, 1000) || '未填写'}\n当前大纲：${draft.value.slice(0, 900)}`
  void coach.openWithContext({ subject: 'chinese', title: '写作大纲', source: '/chinese/composition/outline', content }, `请结合题目帮我检查论点与结构，先问一个能启发我的问题。\n\n${content}`)
}

async function generateOutline() {
  if (pending.value) return
  pending.value = 'outline'
  error.value = ''
  try {
    outline.value = await fetchOutline({
      topicId: topic.value?.id,
      topicText: topicText.value.trim() || undefined,
      mode: outlineMode.value,
      thesis: draft.value.trim() || undefined,
      materialIds: materialIds.value,
    })
    submitted.value = snapshot()
  } catch (err) {
    error.value = `大纲生成失败：${writingErrorText(err)}`
  } finally {
    pending.value = null
  }
}

async function submitFramework() {
  const [thesis, ...points] = lines.value
  if (pending.value || !thesis || !points.length) return
  pending.value = 'feedback'
  error.value = ''
  try {
    feedback.value = await fetchFrameworkFeedback({
      topicId: topic.value?.id,
      topicText: topicText.value.trim() || undefined,
      thesis,
      points,
      evidences: [],
      materialIds: materialIds.value,
    })
    submitted.value = snapshot()
  } catch (err) {
    error.value = `框架评判失败：${writingErrorText(err)}`
  } finally {
    pending.value = null
  }
}
</script>

<template>
  <div class="min-w-0">
    <WritingMasthead
      back-to="/chinese/composition"
      back-label="返回作文辅导"
      title="写作大纲"
      description="理清中心论点和分论点，再检查结构与层次。"
      artwork="outline"
    />

    <div class="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(15rem,0.46fr)]">
      <CompositionTopicCard v-model="topic" v-model:topic-text="topicText" class="xl:col-start-2 xl:row-start-1" :disabled="pending !== null" />
      <div class="min-w-0 space-y-4 xl:col-start-1 xl:row-start-1">
        <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6" aria-label="编辑大纲">
          <div>
            <h2 class="font-display text-xl font-medium text-ink">大纲草稿</h2>
            <p id="outline-format" class="mt-1 text-xs leading-6 text-ink-faint">首行写中心论点，之后每行写一个分论点。拍照识别后，请按这个格式校对。</p>
          </div>
          <div>
            <label class="sr-only" for="outline-draft">大纲正文</label>
            <textarea
              id="outline-draft"
              v-model="draft"
              rows="7"
              class="input block resize-y !text-base sm:min-h-[17rem]"
              :placeholder="'中心论点\n分论点一\n分论点二'"
              aria-describedby="outline-format outline-ocr-hint"
              :disabled="pending !== null"
            />
          </div>
          <div class="space-y-2">
            <OcrInput :target-key="topic?.id ?? 'custom'" :disabled="pending !== null" @recognized="appendOcr" />
            <p id="outline-ocr-hint" class="text-xs leading-5 text-ink-faint">识别文字会追加到草稿末尾。</p>
          </div>
          <WritingMaterialPicker v-model="materialIds" :disabled="pending !== null" />
          <button type="button" class="btn-ghost min-h-11" :disabled="pending !== null || (!topicText.trim() && !draft.trim())" @click="askCoach"><MessageCircle class="h-4 w-4" aria-hidden="true" />问写作教练</button>

          <div class="flex flex-wrap items-end justify-between gap-3 border-t border-line pt-4">
            <div>
              <label for="outline-format-choice" class="label">大纲生成方式</label>
              <select id="outline-format-choice" v-model="outlineMode" class="input h-10 min-w-28" :disabled="pending !== null">
                <option value="guided">引导式</option>
                <option value="reference">参考式</option>
              </select>
            </div>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn-ghost" :disabled="pending !== null" @click="generateOutline">
                <Sparkles class="h-4 w-4" aria-hidden="true" />{{ pending === 'outline' ? '生成中…' : '生成大纲' }}
              </button>
              <button type="button" class="btn-ink" :disabled="pending !== null || lines.length < 2" @click="submitFramework">
                <PenLine class="h-4 w-4" aria-hidden="true" />{{ pending === 'feedback' ? '评判中…' : '提交框架评判' }}
              </button>
            </div>
          </div>
          <p v-if="pending" class="text-sm text-ink-faint" role="status">{{ pending === 'outline' ? '正在生成大纲' : '正在评判框架' }}，通常需要十几秒。</p>
          <p v-if="error" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">{{ error }}</p>
        </section>

        <section v-if="outline" class="card min-w-0 p-4 sm:p-6" aria-label="生成的大纲">
          <h2 class="font-display text-xl font-medium text-ink">生成的大纲</h2>
          <p class="mt-2 break-words text-base font-medium text-chinese">{{ outline.title }}</p>
          <div class="mt-3 space-y-2.5">
            <div v-for="(section, index) in outline.sections" :key="index" class="flex flex-col items-start gap-2 rounded-xl bg-ink/[0.03] p-3.5 sm:flex-row sm:gap-3">
              <span class="chip max-w-full shrink-0 border border-chinese/25 text-chinese">{{ section.stage }}</span>
              <p class="min-w-0 break-words text-sm leading-7 text-ink-soft">{{ section.content }}</p>
            </div>
          </div>
        </section>

        <section v-if="feedback" class="card min-w-0 p-4 sm:p-6" aria-label="框架评判意见">
          <h2 class="font-display text-xl font-medium text-ink">框架评判意见</h2>
          <div class="mt-4 space-y-3.5">
            <div class="rounded-xl border-l-2 border-chinese bg-chinese/[0.03] p-4">
              <div class="flex flex-wrap items-center gap-2">
                <span class="chip" :class="verdictStyle[feedback.thesis.verdict]">{{ feedback.thesis.verdict }}</span>
                <p class="text-sm font-medium text-ink">中心论点</p>
              </div>
              <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ feedback.thesis.comment }}</p>
            </div>
            <div v-for="(point, index) in feedback.points" :key="index" class="rounded-xl border border-line p-4">
              <div class="flex flex-wrap items-center gap-2">
                <span class="chip" :class="verdictStyle[point.verdict]">{{ point.verdict }}</span>
                <p class="text-sm font-medium text-ink">分论点 {{ index + 1 }}</p>
              </div>
              <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ point.comment }}</p>
            </div>
            <div class="rounded-xl bg-ink/[0.03] p-4">
              <p class="text-xs font-medium text-ink-soft">整体建议</p>
              <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ feedback.overall }}</p>
            </div>
          </div>
        </section>
      </div>

    </div>
  </div>
</template>
