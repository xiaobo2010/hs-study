<script setup lang="ts">
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import { computed, onMounted, ref } from 'vue'
import { ChevronDown, Download } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { exportWritingWorkPdf, fetchEssayVersions, fetchWritingWorks } from '@/api/chinese'
import { useMock } from '@/lib/mode'
import type { EssayVersion, WritingVersion, WritingWork } from '@/mock/types'
import { writingErrorText } from './writingDraft'

const versions = ref<EssayVersion[]>([])
const changes = ref<string[]>([])
const compare = ref(false)
const works = ref<WritingWork[]>([])
const worksLoading = ref(false)
const worksError = ref('')
const compareWork = ref<WritingWork | null>(null)
const exportBusyId = ref<number | null>(null)
const exportErrors = ref<Record<number, string>>({})

function exportErrorText(err: unknown): string {
  if (err instanceof ApiError && err.code === 'pdf_font_unavailable') {
    return '服务器缺少中文字体，PDF 导出暂不可用'
  }
  return writingErrorText(err)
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

async function reloadWorks() {
  worksLoading.value = true
  worksError.value = ''
  try {
    works.value = await fetchWritingWorks()
  } catch (err) {
    worksError.value = writingErrorText(err)
  } finally {
    worksLoading.value = false
  }
}

onMounted(async () => {
  if (!useMock) {
    await reloadWorks()
    return
  }
  const library = await fetchEssayVersions()
  versions.value = library.versions
  changes.value = library.changes
})
</script>

<template>
  <section class="space-y-4" aria-label="习作库">
    <template v-if="useMock">
      <div v-if="!compare">
        <div
          v-for="v in versions"
          :key="v.id"
          class="card mb-3 flex flex-wrap items-center gap-2.5 p-4 transition-shadow hover:shadow-pop sm:gap-4"
        >
          <span
            class="grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-xl font-medium"
            :class="v.score >= 45 ? 'bg-success/10 text-success' : 'bg-warn/10 text-warn'"
          >{{ v.score }}</span>
          <div class="min-w-0 flex-1 basis-3/4 sm:basis-auto">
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
            title="演示模式不能导出；正式版可导出 PDF"
          >
            <Download class="h-4 w-4" />导出 PDF
          </button>
        </div>
      </div>

      <div v-else class="card p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 class="font-display text-xl font-medium text-ink">版本对比 · 话题「边界」</h2>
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
            <div class="mt-3 space-y-2.5 break-words">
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
      <Transition name="study-load" mode="out-in">
      <ChineseOvenLoader v-if="worksLoading" class="card p-8" />
      <div v-else-if="!works.length" class="card p-8 text-center text-[15px] text-ink-faint">
        还没有习作记录，去「习作批改」提交第一篇吧。
      </div>

      <div v-else-if="!compareWork">
        <div
          v-for="w in works"
          :key="w.id"
          class="card mb-3 flex flex-wrap items-center gap-2.5 p-4 transition-shadow hover:shadow-pop sm:gap-4"
        >
          <span
            v-if="workScore(w)"
            class="grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-xl font-medium"
            :class="scoreClass(workScore(w)!)"
          >{{ workScore(w)!.total }}</span>
          <div class="min-w-0 flex-1 basis-3/4 sm:basis-auto">
            <p class="font-display text-[17px] font-medium text-ink">{{ w.title }}</p>
            <p class="mt-0.5 text-xs text-ink-faint">
              {{ w.createdAt.slice(0, 10) }} · 共 {{ w.versions.length }} 个版本
              <template v-if="workScore(w)"> · 满分 {{ workScore(w)!.max }}</template>
            </p>
            <p v-if="w.versions.length" class="mt-1 line-clamp-1 text-[15px] text-ink-soft">
              最新版：{{ (w.versions[w.versions.length - 1]?.text ?? '').split('\n')[0] }}
            </p>
            <details v-if="typeof w.versions[w.versions.length - 1]?.framework?.topicText === 'string'" class="mt-2 text-xs text-ink-soft">
              <summary class="cursor-pointer py-2">查看本次题面</summary>
              <p class="mt-1 whitespace-pre-wrap break-words leading-7">{{ w.versions[w.versions.length - 1]?.framework?.topicText }}</p>
            </details>
            <p v-if="exportErrors[w.id]" class="mt-1.5 text-xs leading-5 text-danger">
              导出失败：{{ exportErrors[w.id] }}
            </p>
          </div>
          <div class="flex w-full flex-wrap items-center gap-2 sm:w-auto">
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
      </div>

      <div v-else class="card p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 class="font-display text-xl font-medium text-ink">版本对比 · 《{{ compareWork.title }}》</h2>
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
            <div class="mt-3 space-y-2.5 break-words">
              <details v-if="typeof v.framework?.topicText === 'string'" class="mb-3 border-b border-line pb-3 text-sm text-ink-soft"><summary class="cursor-pointer py-2">查看这一版的题面</summary><p class="mt-2 whitespace-pre-wrap leading-7">{{ v.framework.topicText }}</p></details>
              <p v-for="(line, i) in (v.text ?? '').split('\n')" :key="i" class="text-[15px] leading-7 text-ink-soft">
                {{ line }}
              </p>
            </div>
          </div>
        </div>

        <button class="btn-ghost mt-4" @click="compareWork = null">返回习作库</button>
      </div>
      </Transition>
    </template>
  </section>
</template>
