<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { CheckCircle2, RefreshCw, ScrollText, Sparkles } from 'lucide-vue-next'
import type { DictationCard } from '@/api/chinese'
import { fetchDictationItems, submitDictationAttempt, type DictationAttemptResult, type DictationKind } from '@/api/chinese'
import { countDiffKinds, diffChars, type DiffChar } from '@/lib/diff'
import { useMock } from '@/lib/mode'
import { PageHeader } from 'xiaobo-ui'

type KindTab = 'dictation' | 'word_meaning' | 'translation'

const KIND_TABS: { key: KindTab; label: string; queueKind?: DictationKind }[] = [
  // 情境默写沿用后端默认 kind（dictation，生产种子的理解性默写内容均在该 kind 下）
  { key: 'dictation', label: '情境默写' },
  { key: 'word_meaning', label: '词义默写', queueKind: 'word_meaning' },
  { key: 'translation', label: '文言翻译', queueKind: 'translation' },
]

const KIND_META: Record<KindTab, { promptLabel: string; placeholder: string; emptyHint: string }> = {
  dictation: {
    promptLabel: '提示',
    placeholder: '凭记忆默写原句…',
    emptyHint: '（该题未提供提示）',
  },
  word_meaning: {
    promptLabel: '释义',
    placeholder: '写出对应的字 / 词…',
    emptyHint: '（后端未提供该题的释义题面）',
  },
  translation: {
    promptLabel: '句面',
    placeholder: '写出参考译文…',
    emptyHint: '（后端未提供该题的句面）',
  },
}

const ERROR_TYPE_LABELS: Record<string, string> = {
  typo: '错字',
  context_misread: '情境记误',
  meaning_incomplete: '释义不完整',
  keypoint_missed: '关键点缺失',
}

const tab = ref<'answer' | 'review'>('answer')

const kindTab = ref<KindTab>('dictation')
const allItems = ref<DictationCard[]>([])
const sourceFilter = ref('all')
const phenomenonFilter = ref('all')
const loading = ref(true)

const started = ref(false)
const idx = ref(0)
const input = ref('')
const currentDiff = ref<DiffChar[] | null>(null)
const attempt = ref<DictationAttemptResult | null>(null)
const judgeFallback = ref(false)
const submitError = ref('')
const submitting = ref(false)
const wrongIds = ref<string[]>([])
const finished = ref(false)

const sources = computed(() => {
  const set = new Set(allItems.value.map((i) => i.source))
  return ['all', ...Array.from(set)]
})

// phenomenon 过滤仅在题卡携带 phenomenon 类目时提供（mock 演示数据）；
// 真实模式 queue 响应不含 phenomenon 字段，后端也没有类目列表端点，故不显示。
// knownPhenomena 累积记录已发现的类目，避免按类目过滤后其余选项从下拉里消失
const knownPhenomena = ref<string[]>([])

const phenomena = computed(() => ['all', ...knownPhenomena.value])

const items = computed(() =>
  sourceFilter.value === 'all' ? allItems.value : allItems.value.filter((i) => i.source === sourceFilter.value),
)

const current = computed(() => items.value[idx.value])
const reviewItems = computed(() => allItems.value.filter((item) => wrongIds.value.includes(item.id)))

function phenomenaSupported(tabConf?: { queueKind?: DictationKind }): boolean {
  // 仅词义 / 翻译题型有 phenomenon 维度（后端 PHENOMENON_KINDS）
  return tabConf?.queueKind === 'word_meaning' || tabConf?.queueKind === 'translation'
}

const phenomenaVisible = computed(() => {
  const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
  return phenomenaSupported(tabConf) && knownPhenomena.value.length > 1
})

async function load() {
  loading.value = true
  try {
    const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
    const queueKind = tabConf?.queueKind
    const phenomenon = phenomenaSupported(tabConf) && phenomenonFilter.value !== 'all' ? phenomenonFilter.value : undefined
    const fetched = await fetchDictationItems({ kind: queueKind, phenomenon })
    allItems.value = fetched
    for (const item of fetched) {
      if (item.phenomenon && !knownPhenomena.value.includes(item.phenomenon)) {
        knownPhenomena.value.push(item.phenomenon)
      }
    }
    sourceFilter.value = 'all'
  } finally {
    loading.value = false
  }
}

function switchKind(key: KindTab) {
  if (kindTab.value === key) return
  kindTab.value = key
  phenomenonFilter.value = 'all'
  knownPhenomena.value = []
  reset()
  wrongIds.value = []
  load()
}

function switchPhenomenon() {
  reset()
  wrongIds.value = []
  load()
}

onMounted(load)

function start() {
  started.value = true
  idx.value = 0
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
  submitError.value = ''
  wrongIds.value = []
  finished.value = false
}

async function submitOne() {
  if (!current.value || submitting.value) return
  const text = input.value.trim()
  if (!text) return
  const tabConf = KIND_TABS.find((t) => t.key === kindTab.value)
  submitting.value = true
  submitError.value = ''
  try {
    attempt.value = await submitDictationAttempt({
      itemId: current.value.id,
      kind: tabConf?.queueKind,
      text,
    })
    judgeFallback.value = false
    currentDiff.value = attempt.value.diff
  } catch (error) {
    if (!useMock) {
      submitError.value = error instanceof Error ? error.message : '判分请求失败，请稍后重试'
      return
    }
    attempt.value = null
    judgeFallback.value = true
    currentDiff.value = diffChars(current.value.answer, text)
  } finally {
    submitting.value = false
  }
  const counts = countDiffKinds(currentDiff.value ?? [])
  const hasError = attempt.value ? !attempt.value.correct : counts.wrong + counts.miss + counts.extra > 0
  if (hasError) {
    wrongIds.value.push(current.value.id)
  }
}

const currentCounts = computed(() => {
  if (!currentDiff.value) return { wrong: 0, miss: 0, extra: 0 }
  return countDiffKinds(currentDiff.value)
})

function nextOne() {
  if (idx.value >= items.value.length - 1) {
    finished.value = true
    return
  }
  idx.value++
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
}

const correctCount = computed(() => items.value.length - new Set(wrongIds.value).size)

function reset() {
  started.value = false
  finished.value = false
  idx.value = 0
  input.value = ''
  currentDiff.value = null
  attempt.value = null
  judgeFallback.value = false
}

const diffCharCls: Record<DiffChar['kind'], string> = {
  ok: 'text-ink',
  wrong: 'rounded bg-danger/10 text-danger',
  miss: 'rounded border border-dashed border-danger/60 text-danger/70',
  extra: 'rounded bg-warn/10 text-warn line-through',
}

const wrongCountTotal = computed(() => currentCounts.value.wrong + currentCounts.value.miss + currentCounts.value.extra)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="语文 · 理解性默写"
      title="理解性默写"
      desc="情境、词义、翻译三题型，逐字对比自动标出错字、漏字与多字。"
      accent="chinese"
    />

    <div class="mb-5 flex gap-1.5">
      <button
        class="chip border transition-colors"
        :class="tab === 'answer' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        @click="tab = 'answer'"
      ><ScrollText class="h-3.5 w-3.5" />默写作答</button>
      <button
        class="chip border transition-colors"
        :class="tab === 'review' ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
        @click="tab = 'review'"
      ><Sparkles class="h-3.5 w-3.5" />易错句复习</button>
    </div>

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载题库…</div>

    <template v-else-if="tab === 'answer'">
      <div v-if="!started" class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-semibold text-ink">出题设置</h2>
        <div class="mt-4 flex flex-wrap gap-1.5">
          <button
            v-for="k in KIND_TABS"
            :key="k.key"
            class="chip border transition-colors"
            :class="kindTab === k.key ? 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese' : 'border-line bg-surface text-ink-faint hover:text-ink'"
            @click="switchKind(k.key)"
          >{{ k.label }}</button>
        </div>
        <div class="mt-4 flex max-w-sm flex-col gap-4">
          <div>
            <label class="label">篇目</label>
            <select v-model="sourceFilter" class="input">
              <option v-for="s in sources" :key="s" :value="s">{{ s === 'all' ? '全部篇目' : s === '' ? '未标注来源' : s }}</option>
            </select>
          </div>
          <div v-if="phenomenaVisible">
            <label class="label">文言现象</label>
            <select v-model="phenomenonFilter" class="input" @change="switchPhenomenon">
              <option v-for="p in phenomena" :key="p" :value="p">{{ p === 'all' ? '全部现象' : p }}</option>
            </select>
          </div>
        </div>
        <p class="mt-3 text-xs text-ink-faint">共 {{ items.length }} 题到期，按遗忘曲线今天该复习了。</p>
        <button class="btn-ink mt-4" :disabled="items.length === 0" @click="start"><RefreshCw class="h-4 w-4" />开始默写</button>
        <p v-if="items.length === 0" class="mt-2 text-xs text-ink-faint">当前筛选下暂无题目，可切换题型或现象类目。</p>
      </div>

      <div v-else-if="finished" class="card p-6 text-center">
        <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
        <p class="mt-3 font-display text-xl font-semibold text-ink">本轮完成 · 默对 {{ correctCount }} / {{ items.length }} 题</p>
        <p v-if="wrongIds.length" class="mt-1.5 text-[15px] text-ink-faint">
          错过的 {{ new Set(wrongIds).size }} 题已自动加入下方「易错句复习」。
        </p>
        <p v-else class="mt-1.5 text-[15px] text-ink-faint">全对！这批题目下次复习周期将延长到 7 天后。</p>
        <div class="mt-4 flex justify-center gap-2">
          <button class="btn-ghost" @click="reset">再来一轮</button>
          <button class="btn-ink" @click="tab = 'review'; reset()">查看易错题</button>
        </div>
      </div>

      <div v-else class="card p-5 md:p-6">
        <div class="flex items-center justify-between">
          <p class="text-[15px] font-medium text-ink-soft">第 {{ idx + 1 }} / {{ items.length }} 题</p>
          <span class="chip bg-chinese/[0.06] text-chinese">{{ current?.source || '未标注来源' }}</span>
        </div>
        <div class="mt-1.5 h-1 overflow-hidden rounded-full bg-ink/[0.06]">
          <div class="h-full rounded-full bg-chinese" :style="{ width: `${(idx / items.length) * 100}%` }" />
        </div>

        <p class="mt-5 text-[17px] leading-8 text-ink">
          <span class="text-ink-faint">{{ KIND_META[kindTab].promptLabel }}：</span>{{ current?.hint || KIND_META[kindTab].emptyHint }}
        </p>

        <div v-if="!currentDiff" class="mt-4">
          <textarea v-model="input" rows="2" class="input" :placeholder="KIND_META[kindTab].placeholder" @keydown.ctrl.enter="submitOne" />
          <button class="btn-ink mt-3" :disabled="!input.trim() || submitting" @click="submitOne">
            {{ submitting ? '判分中…' : '提交本题' }}
          </button>
          <p v-if="submitError" class="mt-2 text-[13px] text-danger" role="alert">
            判分未完成，本次作答未保存：{{ submitError }}
          </p>
        </div>

        <div v-else class="mt-4">
          <div class="rounded-xl bg-ink/[0.02] p-4 text-xl leading-10">
            <span
              v-for="(d, i) in currentDiff"
              :key="i"
              class="py-0.5 text-xl"
              :class="diffCharCls[d.kind]"
              :title="d.kind === 'wrong' && d.expected ? `应为：${d.expected}` : undefined"
            >{{ d.char }}</span>
          </div>
          <div class="mt-2.5 flex flex-wrap items-center gap-3 text-xs">
            <template v-if="wrongCountTotal > 0">
              <span class="flex items-center gap-1.5"><span class="rounded bg-danger/10 px-1 text-danger">字</span>错字 {{ currentCounts.wrong }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded border border-dashed border-danger/60 px-1 text-danger/70">字</span>漏字 {{ currentCounts.miss }} 个</span>
              <span class="flex items-center gap-1.5"><span class="rounded bg-warn/10 px-1 text-warn line-through">字</span>多字 {{ currentCounts.extra }} 个</span>
            </template>
            <span v-else class="font-medium text-success">本题全对</span>
            <span v-if="attempt?.errorType" class="chip bg-danger/10 text-danger">{{ ERROR_TYPE_LABELS[attempt.errorType] ?? attempt.errorType }}</span>
            <span v-if="attempt?.nextReviewAt" class="text-ink-faint">已安排后续复习</span>
            <span v-if="judgeFallback" class="text-ink-faint">判分接口暂不可用，已切换本地对比</span>
          </div>
          <div v-if="current?.commonErrors.length && wrongCountTotal > 0" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5">
            <p class="text-xs font-medium text-danger">常见错法</p>
            <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ current?.commonErrors.join('；') }}</p>
          </div>
          <div class="mt-3 rounded-xl bg-ink/[0.02] p-3.5">
            <p class="text-xs text-ink-faint">{{ kindTab === 'dictation' ? '正确答案' : '参考答案' }}</p>
            <p class="mt-1 font-display text-[17px] leading-8 text-ink">{{ attempt?.answer ?? current?.answer }}</p>
          </div>
          <button class="btn-ink mt-4" @click="nextOne">
            {{ idx >= items.length - 1 ? '完成本轮' : '下一题' }}
          </button>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="card p-5" :class="new Set(wrongIds).size ? 'border-chinese/30' : ''">
        <p class="text-[15px] font-medium text-ink-soft">
          {{ new Set(wrongIds).size ? `本轮错过的 ${new Set(wrongIds).size} 题` : '本轮没有错题' }}
        </p>
      </div>
      <div class="mt-3 space-y-3">
        <div
          v-for="item in reviewItems"
          :key="item.id"
          class="card p-4"
          :class="wrongIds.includes(item.id) ? 'border-danger/30' : ''"
        >
          <div class="flex items-center justify-between">
            <div class="flex flex-wrap items-center gap-2">
              <span class="chip bg-chinese/[0.06] text-chinese">{{ item.source || '未标注来源' }}</span>
              <span v-if="item.phenomenon" class="chip border border-chinese/20 text-chinese/80">{{ item.phenomenon }}</span>
            </div>
            <span v-if="wrongIds.includes(item.id)" class="chip bg-danger/10 text-danger">本轮有误</span>
          </div>
          <p class="mt-2.5 font-display text-[17px] leading-8 text-ink">{{ item.answer }}</p>
          <p class="mt-1 text-xs text-ink-faint">{{ item.hint }}</p>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <span v-for="e in item.commonErrors" :key="e" class="chip border border-warn/25 bg-warn/[0.05] text-warn">{{ e }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
