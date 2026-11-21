<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { AlertTriangle, CheckCircle2, CircleDashed, NotebookPen, RefreshCw } from 'lucide-vue-next'
import type { MistakeItem, MistakeStatus } from '@/mock/types'
import { ApiError } from '@/api/client'
import { fetchMistakes, masteredMistake, type MistakeFilters } from '@/api/math'
import { mistakeKnowledges, mistakeTypes } from '@/mock/math'
import { useMock } from '@/lib/mode'
import { PageHeader } from 'xiaobo-ui'

const loading = ref(true)
const list = ref<MistakeItem[]>([])
const knowledge = ref('all')
const errorType = ref('all')
const status = ref<'all' | MistakeStatus>('all')

const loadError = ref<ApiError | null>(null)
const actionError = ref('')
const masteredNote = ref('')
const masteredMarked = ref<string[]>([])
const markingId = ref<string | null>(null)

const knowledgeOptions = ref<string[]>([])
const errorTypeOptions = ref<string[]>([])
let loadSequence = 0

function toApiError(error: unknown, code: string, message: string): ApiError {
  return error instanceof ApiError ? error : new ApiError(code, message, 0)
}

function absorbOptions(items: MistakeItem[]) {
  for (const m of items) {
    if (m.knowledge && !knowledgeOptions.value.includes(m.knowledge)) {
      knowledgeOptions.value = [...knowledgeOptions.value, m.knowledge]
    }
    if (m.errorType && !errorTypeOptions.value.includes(m.errorType)) {
      errorTypeOptions.value = [...errorTypeOptions.value, m.errorType]
    }
  }
}

async function reload() {
  const sequence = ++loadSequence
  loading.value = true
  loadError.value = null
  try {
    const filters: MistakeFilters = {}
    if (!useMock) {
      if (knowledge.value !== 'all') filters.knowledge = knowledge.value
      if (errorType.value !== 'all') filters.errorType = errorType.value
      if (status.value !== 'all') filters.status = status.value
    }
    const items = await fetchMistakes(filters)
    if (sequence !== loadSequence) return
    list.value = items
    if (!useMock) absorbOptions(items)
  } catch (error) {
    if (sequence === loadSequence) loadError.value = toApiError(error, 'mistakes_load_failed', '错题加载失败')
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

onMounted(() => {
  void reload()
})

if (!useMock) {
  watch([knowledge, errorType, status], () => {
    void reload()
  })
}

const knowledgeChips = computed(() => (useMock ? mistakeKnowledges : knowledgeOptions.value))
const errorTypeChips = computed(() => (useMock ? mistakeTypes : errorTypeOptions.value))

const filtered = computed(() =>
  list.value.filter(
    (m) =>
      (knowledge.value === 'all' || m.knowledge === knowledge.value) &&
      (errorType.value === 'all' || m.errorType === errorType.value) &&
      (status.value === 'all' || m.status === status.value),
  ),
)

const statusMeta: Record<MistakeStatus, { label: string; cls: string }> = {
  unmastered: { label: '未掌握', cls: 'bg-danger/10 text-danger' },
  learning: { label: '巩固中', cls: 'bg-warn/10 text-warn' },
  mastered: { label: '已掌握', cls: 'bg-success/10 text-success' },
}

const statusFilters = computed<{ key: 'all' | MistakeStatus; label: string }[]>(() =>
  useMock
    ? [
        { key: 'all', label: '全部' },
        { key: 'unmastered', label: '未掌握' },
        { key: 'learning', label: '巩固中' },
        { key: 'mastered', label: '已掌握' },
      ]
    : [
        { key: 'all', label: '全部' },
        { key: 'unmastered', label: '未掌握' },
        { key: 'learning', label: '巩固中' },
      ],
)

function isMarked(id: string) {
  return masteredMarked.value.includes(id)
}

async function markMastered(id: string) {
  if (useMock) {
    const item = list.value.find((m) => m.id === id)
    if (item) {
      item.status = item.status === 'mastered' ? 'learning' : 'mastered'
    }
    return
  }
  if (markingId.value !== null) return
  markingId.value = id
  actionError.value = ''
  try {
    const out = await masteredMistake(id)
    if (!isMarked(id)) masteredMarked.value = [...masteredMarked.value, id]
    masteredNote.value = out.note
    await reload()
  } catch (error) {
    const e = toApiError(error, 'mastered_failed', '标记失败')
    actionError.value = `${e.code}：${e.message}`
  } finally {
    markingId.value = null
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="数学 · 错题本"
      title="错题本"
      desc="按知识点、错误类型、掌握状态三个维度整理，掌握销账，未掌握滚动复习。"
      accent="math"
    />

    <div>
      <div
        v-if="loadError"
        class="card mb-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5"
        role="alert"
      >
        <div class="flex items-center gap-1.5">
          <AlertTriangle class="h-4 w-4 text-danger" />
          <p class="text-xs font-medium text-danger">{{ loadError.code }}</p>
        </div>
        <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ loadError.message }}</p>
        <button type="button" class="btn-ghost mt-3" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button>
      </div>

      <div v-if="masteredNote" class="card mb-4 rounded-xl border-l-2 border-success bg-success/[0.04] p-3.5">
        <p class="text-[15px] leading-7 text-ink-soft">{{ masteredNote }}</p>
      </div>

      <div v-if="actionError" class="card mb-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5">
        <p class="text-[15px] leading-7 text-danger">{{ actionError }}</p>
      </div>

      <div class="card mb-4 space-y-3 p-4">
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="mr-1 w-14 text-xs text-ink-faint">知识点</span>
          <button
            v-for="k in ['all', ...knowledgeChips]"
            :key="k"
            class="chip border"
            :class="knowledge === k ? 'border-math/40 bg-math/[0.06] text-math' : 'border-line text-ink-faint hover:text-ink'"
            :aria-pressed="knowledge === k"
            @click="knowledge = k"
          >{{ k === 'all' ? '全部' : k }}</button>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="mr-1 w-14 text-xs text-ink-faint">错误类型</span>
          <button
            v-for="t in ['all', ...errorTypeChips]"
            :key="t"
            class="chip border"
            :class="errorType === t ? 'border-math/40 bg-math/[0.06] text-math' : 'border-line text-ink-faint hover:text-ink'"
            :aria-pressed="errorType === t"
            @click="errorType = t"
          >{{ t === 'all' ? '全部' : t }}</button>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="mr-1 w-14 text-xs text-ink-faint">掌握状态</span>
          <button
            v-for="s in statusFilters"
            :key="s.key"
            class="chip border"
            :class="status === s.key ? 'border-math/40 bg-math/[0.06] text-math' : 'border-line text-ink-faint hover:text-ink'"
            :aria-pressed="status === s.key"
            @click="status = s.key"
          >{{ s.label }}</button>
        </div>
      </div>

      <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint" role="status">正在加载错题…</div>
      <p v-else-if="!loadError" class="mb-3 text-xs text-ink-faint">共 {{ filtered.length }} 道错题</p>

      <div v-if="!loading && !loadError && filtered.length === 0" class="card grid place-items-center p-8 text-center sm:p-10">
        <NotebookPen class="h-8 w-8 text-ink-faint/60" />
        <p class="mt-3 text-sm text-ink-soft">{{ knowledge === 'all' && errorType === 'all' && status === 'all' ? '暂时还没有错题。' : '当前筛选条件下没有错题。' }}</p>
      </div>

      <div v-else-if="!loading && !loadError" class="space-y-3">
        <div v-for="m in filtered" :key="m.id" class="card p-4 md:p-5">
          <div class="flex flex-wrap items-start justify-between gap-3 sm:flex-nowrap">
            <p class="min-w-0 whitespace-pre-wrap break-words text-[17px] leading-8 text-ink">{{ m.stem }}</p>
            <span class="chip shrink-0" :class="statusMeta[m.status].cls">{{ statusMeta[m.status].label }}</span>
          </div>
          <div class="mt-2.5 flex flex-wrap items-center gap-2">
            <span class="chip bg-math/[0.06] text-math">{{ m.knowledge }}</span>
            <span class="chip bg-warn/[0.08] text-warn">{{ m.errorType }}</span>
            <span class="text-[13px] text-ink-faint">{{ m.date }} 收录</span>
          </div>
          <div class="mt-3 rounded-xl bg-ink/[0.02] p-3.5">
            <p class="text-xs font-medium text-ink-soft">错因分析</p>
            <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ m.analysis }}</p>
          </div>
          <div class="mt-3 flex justify-end">
            <button
              class="btn-ghost h-8"
              :class="m.status === 'mastered' || isMarked(m.id) ? 'text-success' : ''"
              :disabled="!useMock && (markingId === m.id || isMarked(m.id))"
              @click="markMastered(m.id)"
            >
              <component :is="m.status === 'mastered' || isMarked(m.id) ? CheckCircle2 : CircleDashed" class="h-4 w-4" />
              {{
                useMock
                  ? m.status === 'mastered'
                    ? '已标记掌握，点击撤销'
                    : '标记已掌握'
                  : isMarked(m.id)
                    ? '已记录掌握信号'
                    : '标记已掌握'
              }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
