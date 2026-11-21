<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  BookMarked,
  ChevronDown,
  Download,
  FileText,
  PenLine,
  RefreshCw,
  Send,
  Sparkles,
} from 'lucide-vue-next'
import { ApiError } from '@/api/client'
import { useMock } from '@/lib/mode'
import type {
  CompositionOutline,
  CompositionTopic,
  EssayReviewData,
  EssayVersion,
  FrameworkFeedback,
  WritingMaterial,
  WritingVersion,
  WritingWork,
} from '@/mock/types'
import {
  exportWritingWorkPdf,
  fetchCompositionTopics,
  fetchEssayReview,
  fetchEssayVersions,
  fetchFrameworkFeedback,
  fetchOutline,
  fetchWritingMaterials,
  fetchWritingWorks,
  submitEssayForReview,
} from '@/api/chinese'
import { PageHeader } from 'xiaobo-ui'
import EssayReview from '@/components/EssayReview.vue'

const tabs = [
  { key: 'topic', title: '题目与大纲', icon: Sparkles },
  { key: 'framework', title: '框架评判', icon: PenLine },
  { key: 'review', title: '习作批改', icon: FileText },
  { key: 'library', title: '习作库', icon: BookMarked },
] as const

type TabKey = (typeof tabs)[number]['key']
const active = ref<TabKey>('topic')

const topics = ref<CompositionTopic[]>([])
const topicIdx = ref(0)
const outline = ref<CompositionOutline | null>(null)
const outlineLoading = ref(false)
const outlineError = ref('')
const outlineMode = ref<'guided' | 'reference'>('guided')

const thesis = ref('守住边界，是现代人安顿自我、走向丰盈的前提。')
const points = ref([
  '守时间的边界，把有限的日子过成复利。',
  '守心理的边界，在众声喧哗中站稳自己。',
  '守界不是封闭，而是以定为基，更好地走向世界。',
])
const feedback = ref<FrameworkFeedback | null>(null)
const feedbackLoading = ref(false)
const feedbackError = ref('')

const essayTitle = ref('')
const essayText = ref('')
const reviewData = ref<EssayReviewData | null>(null)
const reviewLoading = ref(false)
const reviewError = ref('')
const lastWorkId = ref<number | null>(null)
const lastVersionId = ref<number | null>(null)

const versions = ref<EssayVersion[]>([])
const changes = ref<string[]>([])
const compare = ref(false)

const works = ref<WritingWork[]>([])
const worksLoading = ref(false)
const worksError = ref('')
const compareWork = ref<WritingWork | null>(null)
const exportBusyId = ref<number | null>(null)
const exportErrors = ref<Record<number, string>>({})

const materials = ref<WritingMaterial[]>([])
const selectedMaterialIds = ref<number[]>([])

const currentTopic = computed(() => topics.value[topicIdx.value])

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

function errorText(err: unknown): string {
  if (err instanceof ApiError) return `${err.message}（${err.code}）`
  return err instanceof Error ? err.message : String(err)
}

function exportErrorText(err: unknown): string {
  if (err instanceof ApiError && err.code === 'pdf_font_unavailable') {
    return '服务器缺少中文字体，PDF 导出暂不可用'
  }
  return errorText(err)
}

async function exportPdf(work: WritingWork) {
  if (exportBusyId.value !== null) return
  exportBusyId.value = work.id
  delete exportErrors.value[work.id]
  try {
    const blob = await exportWritingWorkPdf(work.id)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `work-${work.id}.pdf`
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } catch (err) {
    exportErrors.value[work.id] = exportErrorText(err)
  } finally {
    exportBusyId.value = null
  }
}

function versionScore(version: WritingVersion): { total: number; max: number } | null {
  const score = version.feedback?.score
  if (!score) return null
  return { total: score.totalScore, max: score.totalMax }
}

function workScore(work: WritingWork): { total: number; max: number } | null {
  if (!work.versions.length) return null
  return versionScore(work.versions[work.versions.length - 1]!)
}

function scoreClass(score: { total: number; max: number }): string {
  return score.max > 0 && score.total / score.max >= 0.75
    ? 'bg-success/10 text-success'
    : 'bg-warn/10 text-warn'
}

const compareScoreView = computed(() => {
  const versions = compareWork.value?.versions ?? []
  const scored = versions
    .map(versionScore)
    .filter((s): s is { total: number; max: number } => s !== null)
  if (scored.length < 2) return null
  const first = scored[0]!
  const last = scored[scored.length - 1]!
  return { first, last, delta: last.total - first.total }
})

onMounted(async () => {
  void loadMaterials()
  if (useMock) {
    const [t, rv] = await Promise.all([fetchCompositionTopics(), fetchEssayReview()])
    topics.value = t
    reviewData.value = rv
    essayText.value = rv.paragraphs.map((p) => p.text).join('\n')
    const lib = await fetchEssayVersions()
    versions.value = lib.versions
    changes.value = lib.changes
    return
  }
  topics.value = await fetchCompositionTopics()
  void reloadWorks()
})

async function loadMaterials() {
  try {
    materials.value = await fetchWritingMaterials({ limit: 50 })
  } catch (err) {
    console.error('[composition] 素材列表加载失败:', err)
  }
}

async function reloadWorks() {
  worksLoading.value = true
  worksError.value = ''
  try {
    works.value = await fetchWritingWorks()
  } catch (err) {
    worksError.value = errorText(err)
  } finally {
    worksLoading.value = false
  }
}

function toggleMaterial(id: number) {
  selectedMaterialIds.value = selectedMaterialIds.value.includes(id)
    ? selectedMaterialIds.value.filter((x) => x !== id)
    : [...selectedMaterialIds.value, id]
}

async function generateOutline() {
  outlineLoading.value = true
  outlineError.value = ''
  try {
    outline.value = await fetchOutline({
      topicId: currentTopic.value?.id,
      mode: outlineMode.value,
      thesis: thesis.value.trim() || undefined,
      materialIds: selectedMaterialIds.value,
    })
  } catch (err) {
    outlineError.value = errorText(err)
  } finally {
    outlineLoading.value = false
  }
}

async function submitFramework() {
  feedbackLoading.value = true
  feedbackError.value = ''
  try {
    feedback.value = await fetchFrameworkFeedback({
      topicId: currentTopic.value?.id,
      thesis: thesis.value.trim(),
      points: points.value.map((p) => p.trim()).filter(Boolean),
      evidences: [],
      materialIds: selectedMaterialIds.value,
    })
  } catch (err) {
    feedbackError.value = errorText(err)
  } finally {
    feedbackLoading.value = false
  }
}

async function submitEssay() {
  reviewLoading.value = true
  reviewError.value = ''
  try {
    const result = await submitEssayForReview({
      topicId: currentTopic.value?.id,
      title: essayTitle.value.trim() || undefined,
      text: essayText.value,
      workId: lastWorkId.value ?? undefined,
      materialIds: selectedMaterialIds.value,
    })
    reviewData.value = result.review
    lastWorkId.value = result.workId
    lastVersionId.value = result.versionId
    if (!useMock) void reloadWorks()
  } catch (err) {
    reviewError.value = errorText(err)
  } finally {
    reviewLoading.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="语文 · 作文辅导"
      title="作文辅导工作台"
      desc="从题目到框架，从大纲到成文，AI 只做教练，不替你下笔。"
      accent="chinese"
    />

    <div class="mb-5 flex gap-1.5 overflow-x-auto pb-1">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="chip shrink-0 border transition-colors"
        :class="active === t.key ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        @click="active = t.key"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.title }}
      </button>
    </div>

    <div v-if="active === 'topic'" class="space-y-4">
      <div class="card p-5 md:p-6">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-xl font-semibold text-ink">今日作文题</h2>
          <button
            class="btn-ghost h-8"
            @click="topicIdx = (topicIdx + 1) % topics.length; outline = null"
          >
            <RefreshCw class="h-3.5 w-3.5" />换一道题
          </button>
        </div>
        <p class="mt-3 leading-8 text-ink-soft">{{ currentTopic?.material }}</p>
        <ul class="mt-3 space-y-1 text-[15px] text-ink-faint">
          <li v-for="r in currentTopic?.requirements" :key="r">· {{ r }}</li>
        </ul>
        <div class="mt-4 border-t border-line pt-4">
          <p class="mb-2 text-xs font-medium text-ink-soft">可能的思考角度</p>
          <div class="flex flex-wrap gap-2">
            <span
              v-for="h in currentTopic?.angleHints"
              :key="h"
              class="chip border border-chinese/20 bg-chinese/[0.04] text-chinese"
            >{{ h }}</span>
          </div>
        </div>
      </div>

      <div class="card p-5 md:p-6">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-xl font-semibold text-ink">写作大纲</h2>
          <div class="flex items-center gap-2">
            <div class="flex gap-1.5">
              <button
                v-for="m in (['guided', 'reference'] as const)"
                :key="m"
                class="chip border"
                :class="outlineMode === m ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-faint'"
                @click="outlineMode = m"
              >{{ m === 'guided' ? '引导式' : '参考式' }}</button>
            </div>
            <button v-if="!outline" class="btn-ink" :disabled="outlineLoading" @click="generateOutline">
              <Sparkles class="h-4 w-4" />{{ outlineLoading ? '生成中…' : '生成大纲' }}
            </button>
          </div>
        </div>
        <p v-if="!outline && !outlineLoading" class="mt-3 text-[15px] leading-7 text-ink-faint">
          确定立意后生成一份结构大纲：起承转合、分论点位置、素材落点，一次给齐。
        </p>
        <p v-if="outlineLoading" class="mt-3 text-[15px] leading-7 text-ink-faint">
          AI 正在拟大纲，通常需要十几秒，请稍候…
        </p>
        <p v-if="outlineError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
          大纲生成失败：{{ outlineError }}
        </p>
        <div v-if="materials.length" class="mt-4 border-t border-line pt-4">
          <p class="mb-2 text-xs font-medium text-ink-soft">引用素材（随大纲与框架评判请求提交）</p>
          <div class="flex flex-wrap gap-2">
            <button
              v-for="m in materials"
              :key="m.id"
              class="chip border"
              :class="selectedMaterialIds.includes(m.id) ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
              @click="toggleMaterial(m.id)"
            >
              {{ m.title }}
              <span v-if="m.origin === 'ai' && m.verification !== 'verified'" class="text-warn">（AI·未核实）</span>
            </button>
          </div>
        </div>
        <div v-if="outline" class="mt-4">
          <p class="font-display text-base font-semibold text-chinese">{{ outline.title }}</p>
          <div class="mt-3 space-y-2.5">
            <div v-for="(s, i) in outline.sections" :key="i" class="flex gap-3 rounded-xl bg-ink/[0.02] p-3.5">
              <span class="chip shrink-0 border border-chinese/25 text-chinese">{{ s.stage }}</span>
              <p class="text-[15px] leading-7 text-ink-soft">{{ s.content }}</p>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="active === 'framework'" class="grid gap-4 lg:grid-cols-[1fr_1.2fr]">
      <div class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-semibold text-ink">中心论点 / 分论点</h2>
        <p class="mt-1 text-xs text-ink-faint">按"是什么—为什么—怎么办"排布分论点，先搭骨架再动笔。</p>
        <div class="mt-4 space-y-4">
          <div>
            <label class="label">中心论点</label>
            <textarea v-model="thesis" rows="2" class="input" />
          </div>
          <div v-for="(p, i) in points" :key="i">
            <label class="label">分论点 {{ i + 1 }}</label>
            <textarea v-model="points[i]" rows="2" class="input" />
          </div>
          <div v-if="materials.length" class="border-t border-line pt-3">
            <p class="mb-2 text-xs font-medium text-ink-soft">引用素材</p>
            <div class="flex flex-wrap gap-2">
              <button
                v-for="m in materials"
                :key="m.id"
                class="chip border"
                :class="selectedMaterialIds.includes(m.id) ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
                @click="toggleMaterial(m.id)"
              >
                {{ m.title }}
                <span v-if="m.origin === 'ai' && m.verification !== 'verified'" class="text-warn">（AI·未核实）</span>
              </button>
            </div>
          </div>
          <button class="btn-ink w-full" :disabled="feedbackLoading" @click="submitFramework">
            <PenLine class="h-4 w-4" />{{ feedbackLoading ? '评判中…' : '提交框架评判' }}
          </button>
          <p v-if="feedbackError" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
            框架评判失败：{{ feedbackError }}
          </p>
        </div>
      </div>

      <div class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-semibold text-ink">评判意见</h2>
        <p v-if="!feedback && !feedbackLoading" class="mt-3 text-[15px] leading-7 text-ink-faint">
          提交后，AI 会检查：论点是否成立、是否切题、分论点之间是否有层次递进、句式是否统一。
        </p>
        <p v-if="feedbackLoading" class="mt-3 text-[15px] leading-7 text-ink-faint">
          AI 正在逐条评判，通常需要十几秒，请稍候…
        </p>
        <div v-else-if="feedback" class="mt-4 space-y-3.5">
          <div class="rounded-xl border-l-2 border-chinese bg-chinese/[0.03] p-4">
            <div class="flex items-center gap-2">
              <span class="chip" :class="verdictStyle[feedback.thesis.verdict]">{{ feedback.thesis.verdict }}</span>
              <p class="text-[15px] font-medium text-ink">中心论点</p>
            </div>
            <p class="mt-2 text-[15px] leading-7 text-ink-soft">{{ feedback.thesis.comment }}</p>
          </div>
          <div
            v-for="(p, i) in feedback.points"
            :key="i"
            class="rounded-xl border border-line p-4"
          >
            <div class="flex items-center gap-2">
              <span class="chip" :class="verdictStyle[p.verdict]">{{ p.verdict }}</span>
              <p class="text-[15px] font-medium text-ink">分论点 {{ i + 1 }}</p>
            </div>
            <p class="mt-2 text-[15px] leading-7 text-ink-soft">{{ p.comment }}</p>
          </div>
          <div class="rounded-xl bg-ink/[0.03] p-4">
            <p class="text-xs font-medium text-ink-soft">整体建议</p>
            <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ feedback.overall }}</p>
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="active === 'review'" class="space-y-4">
      <div class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-semibold text-ink">提交习作</h2>
        <div class="mt-4 grid gap-4">
          <div>
            <label class="label">标题</label>
            <input v-model="essayTitle" class="input" placeholder="习作标题（留空则由批改拟题）" />
          </div>
          <textarea v-model="essayText" rows="10" class="input" placeholder="粘贴你的习作全文…" />
          <div class="flex flex-wrap items-center justify-between gap-3">
            <p class="text-xs leading-5 text-ink-faint">
              批改包含三层反馈：逐段批注 · 分项维度评价 · 分数参考。
            </p>
            <button class="btn-ink" :disabled="reviewLoading" @click="submitEssay">
              <Send class="h-4 w-4" />{{ reviewLoading ? '批改中…' : '提交批改' }}
            </button>
          </div>
          <p v-if="reviewLoading" class="text-[15px] leading-7 text-ink-faint">
            AI 正在逐段批注与评分，通常需要几十秒，请稍候…
          </p>
          <p v-if="reviewError" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
            批改失败：{{ reviewError }}
          </p>
          <p v-if="lastVersionId && !useMock" class="text-xs text-ink-faint">
            已存入习作库：作品 #{{ lastWorkId }} · 第 {{ lastVersionId }} 号版本。
          </p>
        </div>
      </div>
      <EssayReview v-if="reviewData" :review="reviewData" accent="chinese" />
    </div>

    <div v-else class="space-y-4">
      <template v-if="useMock">
        <div v-if="!compare">
          <div
            v-for="v in versions"
            :key="v.id"
            class="card mb-3 flex items-center gap-4 p-4 transition-shadow hover:shadow-pop"
          >
            <span
              class="grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-xl font-semibold"
              :class="v.score >= 45 ? 'bg-success/10 text-success' : 'bg-warn/10 text-warn'"
            >{{ v.score }}</span>
            <div class="min-w-0 flex-1">
              <p class="font-display text-[17px] font-medium text-ink">{{ v.title }}</p>
              <p class="mt-0.5 text-xs text-ink-faint">{{ v.date }} · 满分 60</p>
              <p class="mt-1 line-clamp-1 text-[15px] text-ink-soft">{{ v.note }}</p>
            </div>
            <button v-if="v.id === 'boundary-v2'" class="btn-ghost shrink-0" @click="compare = true">
              版本对比<ChevronDown class="h-4 w-4 -rotate-90" />
            </button>
            <button
              class="btn-ghost shrink-0 opacity-50"
              disabled
              aria-disabled="true"
              title="演示模式暂不支持导出，正式版可将习作导出为 PDF"
            >
              <Download class="h-4 w-4" />导出 PDF
            </button>
          </div>
        </div>

        <div v-else class="card p-5 md:p-6">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="font-display text-xl font-semibold text-ink">版本对比 · 话题「边界」</h2>
            <div class="flex items-center gap-2 text-sm tabular-nums">
              <span class="chip bg-warn/10 text-warn">初稿 38</span>
              <span class="text-ink-faint">→</span>
              <span class="chip bg-success/10 text-success">二稿 46</span>
              <span class="chip bg-success text-white">+8 分</span>
            </div>
          </div>

          <div class="mt-4 grid gap-4 md:grid-cols-2">
            <div
              v-for="v in versions"
              :key="v.id"
              class="rounded-xl border border-line p-4"
              :class="v.id === 'boundary-v2' ? 'border-chinese/25' : ''"
            >
              <div class="flex items-baseline justify-between">
                <p class="font-display text-[17px] font-medium text-ink">{{ v.title }}</p>
                <span class="text-xs text-ink-faint">{{ v.date }}</span>
              </div>
              <div class="mt-3 space-y-2.5">
                <p v-for="(p, i) in v.paragraphs" :key="i" class="text-[15px] leading-7 text-ink-soft">
                  {{ p }}
                </p>
              </div>
            </div>
          </div>

          <div class="mt-4 rounded-xl bg-chinese/[0.03] p-4">
            <p class="text-xs font-medium text-chinese">批改轨迹 · 初稿到二稿的关键变化</p>
            <ul class="mt-2 space-y-1.5">
              <li v-for="(c, i) in changes" :key="i" class="text-[15px] leading-7 text-ink-soft">· {{ c }}</li>
            </ul>
          </div>

          <button class="btn-ghost mt-4" @click="compare = false">返回习作库</button>
        </div>
      </template>

      <template v-else>
        <p v-if="worksError" class="card border-danger/30 p-4 text-sm leading-6 text-danger">
          习作库加载失败：{{ worksError }}
        </p>
        <div v-if="worksLoading" class="card p-8 text-center text-sm text-ink-faint">正在加载习作库…</div>
        <div v-else-if="!works.length" class="card p-8 text-center text-[15px] text-ink-faint">
          还没有习作记录，去「习作批改」提交第一篇吧。
        </div>

        <template v-else-if="!compareWork">
          <div
            v-for="w in works"
            :key="w.id"
            class="card mb-3 flex items-center gap-4 p-4 transition-shadow hover:shadow-pop"
          >
            <span
              v-if="workScore(w)"
              class="grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-xl font-semibold"
              :class="scoreClass(workScore(w)!)"
            >{{ workScore(w)!.total }}</span>
            <div class="min-w-0 flex-1">
              <p class="font-display text-[17px] font-medium text-ink">{{ w.title }}</p>
              <p class="mt-0.5 text-xs text-ink-faint">
                {{ w.createdAt.slice(0, 10) }} · 共 {{ w.versions.length }} 个版本
                <template v-if="workScore(w)"> · 满分 {{ workScore(w)!.max }}</template>
              </p>
              <p v-if="w.versions.length" class="mt-1 line-clamp-1 text-[15px] text-ink-soft">
                最新版：{{ (w.versions[w.versions.length - 1]?.text ?? '').split('\n')[0] }}
              </p>
              <p v-if="exportErrors[w.id]" class="mt-1.5 text-xs leading-5 text-danger">
                导出失败：{{ exportErrors[w.id] }}
              </p>
            </div>
            <div class="flex shrink-0 items-center gap-2">
              <button
                class="btn-ghost"
                :disabled="exportBusyId === w.id"
                @click="exportPdf(w)"
              >
                <Download class="h-4 w-4" />{{ exportBusyId === w.id ? '导出中…' : '导出 PDF' }}
              </button>
              <button
                v-if="w.versions.length >= 2"
                class="btn-ghost"
                @click="compareWork = w"
              >
                版本对比<ChevronDown class="h-4 w-4 -rotate-90" />
              </button>
            </div>
          </div>
        </template>

        <div v-else class="card p-5 md:p-6">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="font-display text-xl font-semibold text-ink">版本对比 · 《{{ compareWork.title }}》</h2>
            <div class="flex items-center gap-2 text-sm tabular-nums">
              <span class="chip bg-ink/[0.06] text-ink-soft">{{ compareWork.versions.length }} 个版本</span>
              <template v-if="compareScoreView">
                <span class="chip bg-warn/10 text-warn">初稿 {{ compareScoreView.first.total }}</span>
                <span class="text-ink-faint">→</span>
                <span class="chip bg-success/10 text-success">最新 {{ compareScoreView.last.total }}</span>
                <span
                  class="chip"
                  :class="compareScoreView.delta >= 0 ? 'bg-success text-white' : 'bg-danger text-white'"
                >{{ compareScoreView.delta >= 0 ? '+' : '' }}{{ compareScoreView.delta }} 分</span>
              </template>
            </div>
          </div>

          <div class="mt-4 grid gap-4 md:grid-cols-2">
            <div
              v-for="v in compareWork.versions"
              :key="v.id"
              class="rounded-xl border border-line p-4"
              :class="v.versionNo === compareWork.versions.length ? 'border-chinese/25' : ''"
            >
              <div class="flex items-baseline justify-between">
                <div class="flex items-baseline gap-2">
                  <p class="font-display text-[17px] font-medium text-ink">第 {{ v.versionNo }} 版</p>
                  <span v-if="versionScore(v)" class="chip bg-ink/[0.06] text-ink-soft">
                    {{ versionScore(v)!.total }} / {{ versionScore(v)!.max }}
                  </span>
                </div>
                <span class="text-xs text-ink-faint">{{ v.createdAt.slice(0, 10) }}</span>
              </div>
              <div class="mt-3 space-y-2.5">
                <p v-for="(line, i) in (v.text ?? '').split('\n')" :key="i" class="text-[15px] leading-7 text-ink-soft">
                  {{ line }}
                </p>
              </div>
            </div>
          </div>

          <button class="btn-ghost mt-4" @click="compareWork = null">返回习作库</button>
        </div>
      </template>
    </div>
  </div>
</template>
