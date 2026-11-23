<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ArrowUpRight, Calculator, Check, FolderOpen, LineChart, LoaderCircle, Save, Sparkles, Wand2 } from 'lucide-vue-next'
import { PageHeader, SegmentedTabs, type TabItem } from 'xiaobo-ui'
import FunctionBoard, { type FunctionPlotSpec } from '@/components/math/FunctionBoard.vue'
import ScientificCalculator, { type CalculationHistoryItem, type CalculatorState } from '@/components/math/ScientificCalculator.vue'
import { useMock } from '@/lib/mode'
import { askMathLab, type MathLabAnswer } from '@/api/math-lab'
import { createDefaultPlotState, PLOT_COLORS, sanitizePlotState } from '@/lib/math-lab'
import { createCalculation, createFunctionPlot, fetchLibraryItem, type FunctionPlotStatePayload } from '@/api/library'

interface SavedExploration {
  id: string
  kind: 'function_plot' | 'calculation'
  title: string
  payload: { state: FunctionPlotSpec | CalculatorState; svg?: string; history?: CalculationHistoryItem[] }
  createdAt: string
  updatedAt: string
}

const route = useRoute()
const router = useRouter()
const tabs: TabItem[] = [{ key: 'plot', title: '函数画板', icon: LineChart }, { key: 'calculator', title: '科学计算器', icon: Calculator }]
const tab = ref(route.query.mode === 'calculator' ? 'calculator' : 'plot')
const plotBoard = ref<InstanceType<typeof FunctionBoard> | null>(null)
const calculator = ref<InstanceType<typeof ScientificCalculator> | null>(null)
const question = ref('')
const asking = ref(false)
const aiError = ref('')
const aiResult = ref<MathLabAnswer | null>(null)
let askController: AbortController | null = null
const proposalApplied = ref(false)
const saveOpen = ref(false)
const saveTitle = ref('')
const saving = ref(false)
const saveMessage = ref('')
const saveError = ref('')
const activeLabel = computed(() => tab.value === 'plot' ? '函数画板' : '科学计算器')
const currentState = computed<FunctionPlotSpec | CalculatorState>(() => tab.value === 'plot'
  ? plotBoard.value?.snapshot() ?? createDefaultPlotState()
  : calculator.value?.snapshot() ?? { expression: '', angleMode: 'rad' })

watch(tab, (value) => {
  aiResult.value = null
  aiError.value = ''
  proposalApplied.value = false
  void router.replace({ query: { ...route.query, mode: value } })
})

function openSave() {
  const state = currentState.value
  saveTitle.value = tab.value === 'plot'
    ? `函数探究 · ${'functions' in state ? state.functions[0]?.expression ?? '图像' : '图像'}`
    : `计算记录 · ${'expression' in state && state.expression ? state.expression : '未命名'}`
  saveMessage.value = ''
  saveError.value = ''
  saveOpen.value = true
}

function readSaved(): SavedExploration[] {
  try {
    const raw = localStorage.getItem('stairs-math-lab-resources')
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed as SavedExploration[] : []
  } catch {
    return []
  }
}

async function save() {
  if (saving.value || !saveTitle.value.trim()) return
  saving.value = true
  saveError.value = ''
  try {
    if (useMock) {
      const now = new Date().toISOString()
      const state = currentState.value
      const item: SavedExploration = {
        id: `local-math-${Date.now().toString(36)}`,
        kind: tab.value === 'plot' ? 'function_plot' : 'calculation',
        title: saveTitle.value.trim(),
        payload: { state, ...(tab.value === 'plot' ? { svg: (await plotBoard.value?.svgText()) ?? '' } : { history: calculator.value?.history ?? [] }) },
        createdAt: now,
        updatedAt: now,
      }
      localStorage.setItem('stairs-math-lab-resources', JSON.stringify([item, ...readSaved()]))
    } else if (tab.value === 'plot') {
      const state = currentState.value as FunctionPlotSpec
      const plotState: FunctionPlotStatePayload = {
        functions: state.functions.map((item) => ({ expression: item.expression, color: item.color ?? null, visible: item.visible !== false })),
        xRange: state.xRange,
        yRange: state.yRange,
        annotation: state.annotation ?? null,
      }
      await createFunctionPlot(saveTitle.value.trim(), {
        functions: state.functions.map((item) => item.expression),
        xRange: state.xRange,
        yRange: state.yRange,
        svg: (await plotBoard.value?.svgText()) ?? '',
        state: plotState,
      }, { idempotencyKey: crypto.randomUUID() })
    } else {
      const state = currentState.value as CalculatorState
      const calculated = calculator.value?.evaluateExpression()
      if (!calculated) throw new Error('请先完成一次有效计算，再保存。')
      await createCalculation(saveTitle.value.trim(), {
        expression: state.expression,
        result: calculated,
        angleMode: state.angleMode,
        history: (calculator.value?.history ?? []).map((item) => ({ expression: item.expression, result: item.display, angleMode: item.angleMode })),
      }, { idempotencyKey: crypto.randomUUID() })
    }
    saveMessage.value = useMock ? '已保存到演示个人空间' : '已保存到个人空间'
    saveOpen.value = false
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '保存失败，请稍后重试。'
  } finally {
    saving.value = false
  }
}

async function ask() {
  const text = question.value.trim()
  if (!text || asking.value) return
  asking.value = true
  aiError.value = ''
  aiResult.value = null
  proposalApplied.value = false
  askController?.abort()
  const controller = new AbortController()
  askController = controller
  const mode = tab.value as 'plot' | 'calculator'
  const state = currentState.value
  const askState = 'functions' in state
    ? { functions: state.functions, xRange: state.xRange, yRange: state.yRange }
    : state
  try {
    const result = await askMathLab({ mode, question: text, state: askState }, { signal: controller.signal, idempotencyKey: crypto.randomUUID() })
    if (controller.signal.aborted) return
    let proposal: FunctionPlotSpec | CalculatorState | undefined
    if (result.proposal) {
      if (mode === 'plot') {
        const clean = 'functions' in result.proposal ? sanitizePlotState(result.proposal) : null
        if (!clean) throw new Error('AI 返回的函数状态不完整，已阻止应用。')
        proposal = clean
      } else {
        if (!('expression' in result.proposal) || typeof result.proposal.expression !== 'string' || !['deg', 'rad'].includes(result.proposal.angleMode)) throw new Error('AI 返回的计算状态不完整，已阻止应用。')
        proposal = { expression: result.proposal.expression, angleMode: result.proposal.angleMode }
      }
    }
    aiResult.value = { answer: result.answer, ...(proposal ? { proposal } : {}) }
  } catch (cause) {
    if (!controller.signal.aborted) aiError.value = cause instanceof Error ? cause.message : '问答失败，请稍后重试。'
  } finally {
    if (askController === controller) {
      asking.value = false
      askController = null
    }
  }
}

function applyProposal() {
  const proposal = aiResult.value?.proposal
  if (!proposal) return
  if (tab.value === 'plot' && 'functions' in proposal) plotBoard.value?.applyProposal(proposal)
  if (tab.value === 'calculator' && 'expression' in proposal) calculator.value?.applyProposal(proposal)
  proposalApplied.value = true
}

onMounted(async () => {
  if (typeof route.query.resource !== 'string') return
  try {
    if (useMock) {
      const item = readSaved().find((resource) => resource.id === route.query.resource)
      if (!item) throw new Error('演示资源不存在或已被删除。')
      tab.value = item.kind === 'function_plot' ? 'plot' : 'calculator'
      await nextTick()
      if (item.kind === 'function_plot') {
        const state = sanitizePlotState(item.payload.state)
        if (!state) throw new Error('函数图像数据不完整，无法恢复。')
        plotBoard.value?.applyProposal(state)
      } else {
        calculator.value?.restoreHistory(item.payload.history ?? [])
        calculator.value?.applyProposal(item.payload.state as CalculatorState)
      }
      return
    }
    const detail = await fetchLibraryItem(route.query.resource)
    if (!['function_plot', 'calculation'].includes(detail.kind) || !detail.payload) throw new Error('这份资源不是可恢复的数学探究。')
    tab.value = detail.kind === 'function_plot' ? 'plot' : 'calculator'
    await nextTick()
    if (detail.kind === 'function_plot') {
      const payload = detail.payload
      const rawState = payload.state
      const state = sanitizePlotState(rawState)
      if (rawState !== undefined && rawState !== null && !state) throw new Error('函数图像数据不完整，无法恢复。')
      if (state) {
        plotBoard.value?.applyProposal(state)
      } else {
        const functions = Array.isArray(payload.functions) ? payload.functions.filter((item): item is string => typeof item === 'string') : []
        const legacy = sanitizePlotState({ functions: functions.map((expression, index) => ({ expression, color: PLOT_COLORS[index % PLOT_COLORS.length] })), xRange: payload.xRange, yRange: payload.yRange })
        if (!legacy) throw new Error('函数图像数据不完整，无法恢复。')
        plotBoard.value?.applyProposal(legacy)
      }
    } else {
      const payload = detail.payload
      const angleMode = payload.angleMode === 'deg' ? 'deg' : 'rad'
      const expression = typeof payload.expression === 'string' ? payload.expression : ''
      const history = Array.isArray(payload.history) ? payload.history.map((item, index) => ({
        expression: String(item.expression ?? ''), angleMode: item.angleMode === 'deg' ? 'deg' as const : 'rad' as const,
        display: String(item.result ?? ''), value: Number.isFinite(Number(item.result)) ? Number(item.result) : null, createdAt: Date.now() - index,
      })) : []
      calculator.value?.restoreHistory(history)
      calculator.value?.applyProposal({ expression, angleMode })
    }
  } catch (cause) {
    aiError.value = cause instanceof Error ? cause.message : '资源恢复失败。'
  }
})

onBeforeUnmount(() => askController?.abort())
</script>

<template>
  <div class="mx-auto max-w-[88rem]" data-od-id="math-lab-page">
    <PageHeader eyebrow="数学 · 探究实验室" title="把问题画出来，也算清楚" desc="函数图像与科学计算共享一个探究工作台。AI 可以提出建议，但只有你能应用修改和保存结果。" accent="math" compact />

    <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <SegmentedTabs v-model="tab" :tabs="tabs" accent="math" aria-label="数学探究工具" />
      <div class="flex flex-wrap gap-2">
        <RouterLink to="/library" class="btn-ghost min-h-10"><FolderOpen class="size-4" aria-hidden="true" />个人空间</RouterLink>
        <button type="button" class="btn-ink min-h-10 bg-math text-on-accent hover:bg-math/90" :title="useMock ? '保存到演示个人空间' : '保存到个人空间'" @click="openSave"><Save class="size-4" aria-hidden="true" />保存探究</button>
      </div>
    </div>

    <form v-if="saveOpen" class="card mb-4 p-4 sm:p-5" aria-labelledby="save-exploration-title" @submit.prevent="save">
      <div class="flex flex-wrap items-end gap-3">
        <div class="min-w-0 flex-1 basis-64">
          <label for="exploration-title" class="label">保存到个人空间</label>
          <input id="exploration-title" v-model="saveTitle" class="input" maxlength="80" required />
        </div>
        <button type="submit" class="btn-brand min-h-11 bg-math text-on-accent hover:bg-math/90" :disabled="saving || !saveTitle.trim()">{{ saving ? '保存中…' : '确认保存' }}</button>
        <button type="button" class="btn-ghost min-h-11" @click="saveOpen = false">取消</button>
      </div>
      <p id="save-exploration-title" class="mt-2 text-xs leading-6 text-ink-soft">演示模式会保存到此浏览器；正式模式由个人账户存储，不会伪装保存成功。</p>
      <p v-if="saveError" class="mt-2 text-xs text-danger" role="alert">{{ saveError }}</p>
    </form>
    <p v-if="saveMessage" class="mb-4 flex items-center gap-2 rounded-xl border border-success/30 bg-success/[0.05] px-4 py-3 text-sm text-success" role="status"><Check class="size-4" aria-hidden="true" />{{ saveMessage }}。<RouterLink to="/library" class="inline-flex items-center gap-1 font-medium underline underline-offset-4">去管理<ArrowUpRight class="size-3.5" /></RouterLink></p>

    <div class="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <section class="card min-w-0 p-4 sm:p-5" :aria-label="activeLabel">
        <FunctionBoard v-if="tab === 'plot'" ref="plotBoard" />
        <ScientificCalculator v-else ref="calculator" />
      </section>

      <aside class="card min-w-0 p-4 sm:p-5 xl:sticky xl:top-[calc(var(--shell-header-height)+1.5rem)]" aria-labelledby="math-ai-title">
        <div class="flex items-center gap-2">
          <span class="grid size-9 place-items-center rounded-xl bg-math/[0.07] text-math"><Sparkles class="size-4" aria-hidden="true" /></span>
          <div><h2 id="math-ai-title" class="font-display text-xl font-medium text-ink">问 AI，也保留决定权</h2><p class="text-xs text-ink-faint">{{ useMock ? '演示回复 · 不消耗 AF' : '提议经校验后才会展示' }}</p></div>
        </div>
        <form class="mt-4" @submit.prevent="ask">
          <label for="math-lab-question" class="label">关于当前{{ activeLabel }}的问题</label>
          <textarea id="math-lab-question" v-model="question" class="input min-h-28 resize-y text-sm leading-7" maxlength="1200" :placeholder="tab === 'plot' ? '例如：加一条直线，帮我比较它与 sin(x) 的交点' : '例如：给我一个能检查角度单位的计算式'" />
          <button type="submit" class="btn-ink mt-3 min-h-11 w-full bg-math text-on-accent hover:bg-math/90" :disabled="asking || !question.trim()"><LoaderCircle v-if="asking" class="size-4 animate-spin" aria-hidden="true" /><Wand2 v-else class="size-4" aria-hidden="true" />{{ asking ? '正在思考…' : useMock ? '获取演示提议' : '获取 AI 提议' }}</button>
        </form>
        <p v-if="aiError" class="mt-3 text-xs text-danger" role="alert">{{ aiError }}</p>
        <div v-if="aiResult" class="mt-4 border-t border-line pt-4" aria-live="polite">
          <p class="whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ aiResult.answer }}</p>
          <div v-if="aiResult.proposal" class="mt-3 rounded-xl border border-math/25 bg-math/[0.04] p-3">
            <p class="text-xs font-medium text-ink">AI 提议 · 尚未应用</p>
            <pre class="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono text-2xs leading-5 text-ink-soft">{{ JSON.stringify(aiResult.proposal, null, 2) }}</pre>
            <button type="button" class="btn-soft mt-3 min-h-10 w-full" :disabled="proposalApplied" @click="applyProposal"><Check class="size-4" aria-hidden="true" />{{ proposalApplied ? '已应用，可继续手动修改' : '检查并应用提议' }}</button>
          </div>
        </div>
        <p class="mt-4 border-t border-line pt-3 text-xs leading-6 text-ink-faint">提议不会自动覆盖你的表达式、观察窗口或计算历史。</p>
      </aside>
    </div>
  </div>
</template>
