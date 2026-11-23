<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Download, Minus, PenLine, Plus, RotateCcw, Trash2, Move } from 'lucide-vue-next'
import InkCanvas from '@/components/ink/InkCanvas.vue'
import { createInkDocument, renderInkDocument, sanitizeInkDocument, type InkDocument } from '@/lib/ink'
import { buildPlotSvg, createDefaultPlotState, isPlotRange, PLOT_COLORS, samplePlotFunction, sanitizePlotState, type PlotState } from '@/lib/math-lab'

export type FunctionPlotSpec = PlotState

interface PlotRow {
  id: number
  expression: string
  draft: string
  color: string
  error: string
  visible: boolean
}

const props = defineProps<{ initial?: FunctionPlotSpec }>()
const emit = defineEmits<{ change: [snapshot: FunctionPlotSpec] }>()
const W = 760
const H = 440
const L = 58
const R = 20
const T = 24
const B = 48
const PW = W - L - R
const PH = H - T - B
const colors: string[] = [...PLOT_COLORS]
let nextId = 1
const rows = ref<PlotRow[]>([])
const xRange = ref<[number, number]>([-6, 6])
const yRange = ref<[number, number]>([-4, 4])
const xMin = ref('-6')
const xMax = ref('6')
const yMin = ref('-4')
const yMax = ref('4')
const windowError = ref('')
const feedback = ref('')
const svgRef = ref<SVGSVGElement | null>(null)
const dragging = ref(false)
let drag: { pointerId: number; x: number; y: number; width: number; height: number; xr: [number, number]; yr: [number, number] } | null = null
const clipId = `math-board-${Math.random().toString(36).slice(2, 9)}`
const PLOT_BACKGROUND = '#faf8f2'
const mode = ref<'plot' | 'ink'>('plot')
const annotation = ref<InkDocument>(createInkDocument(W, H))
const inkKey = ref(0)
const plotPhoto = ref<HTMLImageElement | null>(null)
let photoUrl: string | null = null
let photoToken = 0
const powerBase = ref('x')
const powerExponent = ref('2')
const powerError = ref('')
const trigChoice = ref('sin')
const trigError = ref('')
const trigGroups = [
  { label: '基本三角函数（弧度）', options: ['sin', 'cos', 'tan', 'sec', 'csc', 'cot'] },
  { label: '反三角函数（弧度）', options: ['asin', 'acos', 'atan'] },
  { label: '双曲函数', options: ['sinh', 'cosh', 'tanh', 'asinh', 'acosh', 'atanh'] },
]

function load(spec?: FunctionPlotSpec) {
  const source = (spec ? sanitizePlotState(spec) : null) ?? createDefaultPlotState()
  rows.value = source.functions.slice(0, 8).map((fn, index) => ({ id: nextId++, expression: fn.expression, draft: fn.expression, color: fn.color ?? colors[index % colors.length] ?? colors[0]!, visible: fn.visible !== false, error: '' }))
  if (!rows.value.length) rows.value = [{ id: nextId++, expression: 'x', draft: 'x', color: colors[0]!, visible: true, error: '' }]
  if (spec && Object.prototype.hasOwnProperty.call(spec, 'annotation')) {
    annotation.value = sanitizeInkDocument(spec.annotation) ?? createInkDocument(W, H)
    inkKey.value += 1
  }
  setRange(source.xRange, source.yRange, false)
  feedback.value = ''
}

watch(() => props.initial, load, { immediate: true, deep: true })

watch(
  () => [
    rows.value.map((row) => `${row.expression}|${row.visible}|${row.color}`).join('~'),
    xRange.value.join(','),
    yRange.value.join(','),
  ],
  () => {
    if (mode.value === 'ink') void refreshPhoto()
  },
)

function snapshot(): FunctionPlotSpec {
  return {
    functions: rows.value.map((row) => ({ expression: row.expression, color: row.color, visible: row.visible })),
    xRange: [...xRange.value],
    yRange: [...yRange.value],
    ...(annotation.value.items.length ? { annotation: annotation.value } : {}),
  }
}

function plotOnly(): PlotState {
  const { functions, xRange, yRange } = snapshot()
  return { functions, xRange, yRange }
}

async function refreshPhoto() {
  const token = ++photoToken
  const svg = buildPlotSvg(plotOnly(), {
    width: W,
    height: H,
    samples: 1200,
    padding: { left: L, right: R, top: T, bottom: B },
    background: PLOT_BACKGROUND,
  }).svg
  const objectUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }))
  const image = new Image()
  try {
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve()
      image.onerror = () => reject(new Error('图表格线底图生成失败'))
      image.src = objectUrl
    })
  } catch {
    URL.revokeObjectURL(objectUrl)
    if (token === photoToken) {
      plotPhoto.value = null
      feedback.value = '图表格线底图生成失败，仍可继续批注。'
    }
    return
  }
  if (token !== photoToken) {
    URL.revokeObjectURL(objectUrl)
    return
  }
  if (photoUrl) URL.revokeObjectURL(photoUrl)
  photoUrl = objectUrl
  plotPhoto.value = image
}

function setMode(next: 'plot' | 'ink') {
  if (mode.value === next) return
  mode.value = next
  feedback.value = next === 'ink' ? '批注固定在当前画布坐标，移动图像后笔迹不会跟随曲线。' : ''
  if (next === 'ink') void refreshPhoto()
}

function onInkChange(document: InkDocument) {
  annotation.value = document
  feedback.value = '有尚未保存的更改'
  emit('change', snapshot())
}

onBeforeUnmount(() => {
  photoToken += 1
  if (photoUrl) URL.revokeObjectURL(photoUrl)
  photoUrl = null
})

function changed() {
  feedback.value = '有尚未保存的更改'
  emit('change', snapshot())
}

function apply(row: PlotRow) {
  const expression = row.draft.trim()
  const sampled = samplePlotFunction(expression, [-1, 1], 2)
  if (sampled.error) {
    row.error = sampled.error
    return
  }
  row.expression = expression
  row.error = ''
  changed()
}

function addFunction() {
  if (rows.value.length >= 8) return
  rows.value.push({ id: nextId++, expression: 'x', draft: 'x', color: colors[rows.value.length % colors.length], visible: true, error: '' })
  changed()
}

function removeFunction(index: number) {
  if (rows.value.length <= 1) return
  rows.value.splice(index, 1)
  changed()
}

function pushExpression(expression: string): string | null {
  if (rows.value.length >= 8) return '最多 8 个函数，请先删除一个再添加。'
  const sampled = samplePlotFunction(expression, [-1, 1], 2)
  if (sampled.error) return sampled.error
  rows.value.push({ id: nextId++, expression, draft: expression, color: colors[rows.value.length % colors.length], visible: true, error: '' })
  changed()
  return null
}

function addPowerFunction() {
  const base = powerBase.value.trim()
  const exponent = powerExponent.value.trim()
  if (!base || !exponent) {
    powerError.value = '底数和幂次都不能为空。'
    return
  }
  powerError.value = pushExpression(`(${base})^(${exponent})`) ?? ''
}

function addTrigFunction() {
  trigError.value = pushExpression(`${trigChoice.value}(x)`) ?? ''
}

function format(value: number) {
  if (Math.abs(value) < 1e-12) return '0'
  if (Math.abs(value) >= 1e5 || Math.abs(value) < 0.001) return value.toExponential(1)
  return Number(value.toPrecision(5)).toString()
}

function ticks(range: [number, number]) {
  const span = range[1] - range[0]
  const base = 10 ** Math.floor(Math.log10(span / 5))
  const ratio = span / 5 / base
  const step = (ratio <= 1 ? 1 : ratio <= 2 ? 2 : ratio <= 5 ? 5 : 10) * base
  const values: number[] = []
  for (let i = Math.ceil(range[0] / step); i <= Math.floor(range[1] / step) && values.length < 14; i++) values.push(i * step)
  return values
}

const xTicks = computed(() => ticks(xRange.value))
const yTicks = computed(() => ticks(yRange.value))
const sx = (x: number) => L + (x - xRange.value[0]) / (xRange.value[1] - xRange.value[0]) * PW
const sy = (y: number) => T + (yRange.value[1] - y) / (yRange.value[1] - yRange.value[0]) * PH

const curves = computed(() => rows.value.map((row) => {
  if (!row.visible) return { id: row.id, color: row.color, path: '' }
  const sampled = samplePlotFunction(row.expression, xRange.value, 900)
  let path = ''
  let previousPy: number | null = null
  for (const point of sampled.points) {
    if (!point) { previousPy = null; continue }
    const py = sy(point.y)
    if (!Number.isFinite(py) || py < T - PH * 2 || py > T + PH * 3) { previousPy = null; continue }
    const connected = previousPy !== null && Math.abs(py - previousPy) <= PH * 0.55
    path += `${connected ? 'L' : 'M'}${sx(point.x).toFixed(2)},${py.toFixed(2)}`
    previousPy = py
  }
  return { id: row.id, color: row.color, path }
}))

function validRange(min: number, max: number) {
  return isPlotRange([min, max])
}

function setRange(xr: [number, number], yr: [number, number], notify = true) {
  if (!validRange(...xr) || !validRange(...yr)) return false
  xRange.value = [...xr]
  yRange.value = [...yr]
  ;[xMin.value, xMax.value] = xr.map(String)
  ;[yMin.value, yMax.value] = yr.map(String)
  windowError.value = ''
  if (notify) changed()
  return true
}

function applyWindow() {
  const xr: [number, number] = [Number(xMin.value), Number(xMax.value)]
  const yr: [number, number] = [Number(yMin.value), Number(yMax.value)]
  if (!setRange(xr, yr)) windowError.value = '请填写有限数值，且每轴最大值必须大于最小值。'
}

function zoom(factor: number) {
  const [x0, x1] = xRange.value
  const [y0, y1] = yRange.value
  const cx = (x0 + x1) / 2
  const cy = (y0 + y1) / 2
  setRange([cx - (cx - x0) * factor, cx + (x1 - cx) * factor], [cy - (cy - y0) * factor, cy + (y1 - cy) * factor])
}

function pan(dx: number, dy: number) {
  const xs = (xRange.value[1] - xRange.value[0]) * dx
  const ys = (yRange.value[1] - yRange.value[0]) * dy
  setRange([xRange.value[0] + xs, xRange.value[1] + xs], [yRange.value[0] + ys, yRange.value[1] + ys])
}

function pointerDown(event: PointerEvent) {
  if (event.button !== 0 || !svgRef.value) return
  const rect = svgRef.value.getBoundingClientRect()
  svgRef.value.setPointerCapture(event.pointerId)
  drag = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, width: rect.width, height: rect.height, xr: [...xRange.value], yr: [...yRange.value] }
  dragging.value = true
}

function pointerMove(event: PointerEvent) {
  if (!drag || drag.pointerId !== event.pointerId) return
  const dx = (event.clientX - drag.x) / drag.width * W / PW * (drag.xr[1] - drag.xr[0])
  const dy = (event.clientY - drag.y) / drag.height * H / PH * (drag.yr[1] - drag.yr[0])
  setRange([drag.xr[0] - dx, drag.xr[1] - dx], [drag.yr[0] + dy, drag.yr[1] + dy], false)
}

function pointerUp() {
  if (drag) changed()
  dragging.value = false
  drag = null
}

function resetView() {
  setRange([-6, 6], [-4, 4])
}

function annotationPng(): string | null {
  const doc = annotation.value
  if (!doc.items.length) return null
  const output = window.document.createElement('canvas')
  output.width = W
  output.height = H
  const context = output.getContext('2d')
  if (!context) return null
  renderInkDocument(context, doc, { width: W, height: H, devicePixelRatio: 1 })
  return output.toDataURL('image/png')
}

async function svgText() {
  const plot = buildPlotSvg(plotOnly(), {
    width: W,
    height: H,
    samples: 1200,
    padding: { left: L, right: R, top: T, bottom: B },
    background: PLOT_BACKGROUND,
  }).svg
  const png = annotationPng()
  if (!plot || !png) return plot
  return plot.replace('</svg>', `<image href="${png}" x="0" y="0" width="${W}" height="${H}" preserveAspectRatio="none"/></svg>`)
}

async function downloadSvg() {
  const text = await svgText()
  if (!text) return
  const url = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = '函数图像.svg'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  feedback.value = '已下载当前视图 SVG'
}

function applyProposal(spec: FunctionPlotSpec) {
  load(spec)
  changed()
  feedback.value = '已应用 AI 提议，请检查后保存'
}

defineExpose({ applyProposal, snapshot, svgText })
</script>

<template>
  <div class="min-w-0" data-od-id="function-board">
    <div class="flex flex-wrap items-center gap-2">
      <div class="flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label="函数画板模式">
        <button type="button" class="min-h-9 rounded-md px-3 text-xs inline-flex items-center gap-1" :class="mode === 'plot' ? 'bg-math/10 font-medium text-math' : 'text-ink-soft'" :aria-pressed="mode === 'plot'" @click="setMode('plot')"><Move class="size-3.5" aria-hidden="true" />移动图像</button>
        <button type="button" class="min-h-9 rounded-md px-3 text-xs inline-flex items-center gap-1" :class="mode === 'ink' ? 'bg-math/10 font-medium text-math' : 'text-ink-soft'" :aria-pressed="mode === 'ink'" @click="setMode('ink')"><PenLine class="size-3.5" aria-hidden="true" />涂鸦批注</button>
      </div>
      <button type="button" class="btn-ghost min-h-10 px-3" aria-label="放大图像" :disabled="mode === 'ink'" @click="zoom(1 / 1.4)"><Plus class="size-4" aria-hidden="true" />放大</button>
      <button type="button" class="btn-ghost min-h-10 px-3" aria-label="缩小图像" :disabled="mode === 'ink'" @click="zoom(1.4)"><Minus class="size-4" aria-hidden="true" />缩小</button>
      <button type="button" class="btn-ghost min-h-10 px-3" :disabled="mode === 'ink'" @click="resetView"><RotateCcw class="size-4" aria-hidden="true" />重置视图</button>
      <button type="button" class="btn-ghost ml-auto min-h-10 px-3" @click="downloadSvg"><Download class="size-4" aria-hidden="true" />下载 SVG</button>
    </div>

    <svg
      ref="svgRef"
      v-show="mode === 'plot'"
      :viewBox="`0 0 ${W} ${H}`"
      role="img"
      aria-label="交互式函数图像。方向键平移，加减键缩放。"
      tabindex="0"
      class="mt-3 block w-full touch-none rounded-xl border border-line bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-math"
      :class="dragging ? 'cursor-grabbing' : 'cursor-grab'"
      font-family="Georgia, serif"
      @wheel.prevent="zoom($event.deltaY > 0 ? 1.15 : 1 / 1.15)"
      @pointerdown="pointerDown"
      @pointermove="pointerMove"
      @pointerup="pointerUp"
      @pointercancel="pointerUp"
      @lostpointercapture="pointerUp"
      @keydown.left.prevent="pan(-0.12, 0)"
      @keydown.right.prevent="pan(0.12, 0)"
      @keydown.up.prevent="pan(0, 0.12)"
      @keydown.down.prevent="pan(0, -0.12)"
      @keydown.+.prevent="zoom(1 / 1.4)"
      @keydown.-.prevent="zoom(1.4)"
    >
      <title>函数探究图像</title>
      <desc>{{ rows.filter(row => row.visible).map(row => `y = ${row.expression}`).join('；') }}</desc>
      <defs><clipPath :id="clipId"><rect :x="L" :y="T" :width="PW" :height="PH" /></clipPath></defs>
      <rect :width="W" :height="H" fill="rgb(var(--c-surface))" />
      <g v-for="x in xTicks" :key="`x-${x}`">
        <line :x1="sx(x)" :x2="sx(x)" :y1="T" :y2="H - B" stroke="rgb(var(--c-line))" stroke-width="1" />
        <text :x="sx(x)" :y="H - B + 24" fill="rgb(var(--c-ink-soft))" font-size="14" text-anchor="middle">{{ format(x) }}</text>
      </g>
      <g v-for="y in yTicks" :key="`y-${y}`">
        <line :x1="L" :x2="W - R" :y1="sy(y)" :y2="sy(y)" stroke="rgb(var(--c-line))" stroke-width="1" />
        <text :x="L - 10" :y="sy(y) + 5" fill="rgb(var(--c-ink-soft))" font-size="14" text-anchor="end">{{ format(y) }}</text>
      </g>
      <g :clip-path="`url(#${clipId})`">
        <line v-if="xRange[0] <= 0 && xRange[1] >= 0" :x1="sx(0)" :x2="sx(0)" :y1="T" :y2="H - B" stroke="rgb(var(--c-ink-faint))" stroke-width="1.4" />
        <line v-if="yRange[0] <= 0 && yRange[1] >= 0" :x1="L" :x2="W - R" :y1="sy(0)" :y2="sy(0)" stroke="rgb(var(--c-ink-faint))" stroke-width="1.4" />
        <path v-for="curve in curves" :key="curve.id" :d="curve.path" :stroke="curve.color" fill="none" stroke-width="2.6" stroke-linejoin="round" />
      </g>
      <rect :x="L" :y="T" :width="PW" :height="PH" fill="none" stroke="rgb(var(--c-line))" />
      <text :x="W - R" :y="H - 10" fill="rgb(var(--c-ink-soft))" font-size="16" text-anchor="end">x</text>
      <text :x="L - 30" y="18" fill="rgb(var(--c-ink-soft))" font-size="16">y</text>
    </svg>
    <div v-if="mode === 'ink'" class="mt-3">
      <InkCanvas
        :key="inkKey"
        :photo="plotPhoto"
        photo-fit="stretch"
        :document-width="W"
        :document-height="H"
        :initial-document="annotation"
        label="函数图像涂鸦批注画布"
        @change="onInkChange"
      />
      <p class="mt-2 text-xs leading-6 text-ink-soft">批注固定在当前画布坐标；切回“移动图像”改变视图后，笔迹不会跟随曲线。</p>
    </div>
    <p v-if="mode === 'plot'" class="mt-2 text-xs leading-6 text-ink-soft">拖动平移，滚轮缩放；也可聚焦图像后使用方向键与加减键。</p>

    <div class="mt-5 space-y-3">
      <form v-for="(row, index) in rows" :key="row.id" @submit.prevent="apply(row)">
        <div class="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-center">
          <div class="flex min-w-0 items-center gap-2">
            <input v-model="row.visible" type="checkbox" class="size-4 shrink-0 accent-math" :aria-label="`显示函数 ${index + 1}`" @change="changed" />
            <span class="shrink-0 font-display text-base" :style="{ color: row.color }">y =</span>
            <input v-model="row.draft" class="input min-w-0 flex-1 font-mono text-sm" maxlength="160" spellcheck="false" :aria-label="`函数 ${index + 1} 表达式`" :aria-invalid="Boolean(row.error)" />
          </div>
          <div class="flex shrink-0 items-center justify-end gap-2 sm:justify-start">
            <button type="submit" class="btn-soft min-h-11 shrink-0 whitespace-nowrap px-3">应用</button>
            <button type="button" class="btn-ghost size-11 shrink-0 p-0" :disabled="rows.length <= 1" :aria-label="`删除函数 ${index + 1}`" @click="removeFunction(index)"><Trash2 class="size-4" aria-hidden="true" /></button>
          </div>
        </div>
        <p v-if="row.error" class="mt-1 text-xs leading-6 text-danger" role="alert">{{ row.error }}</p>
      </form>
      <button type="button" class="btn-ghost min-h-10" :disabled="rows.length >= 8" @click="addFunction"><Plus class="size-4" aria-hidden="true" />添加函数</button>
    </div>

    <div class="mt-5 space-y-3 rounded-xl border border-line bg-paper/60 p-3">
      <form @submit.prevent="addPowerFunction">
        <p class="text-xs font-medium text-ink">幂函数</p>
        <div class="mt-2 flex flex-wrap items-end gap-2">
          <label class="min-w-0 flex-1 basis-24 text-xs leading-6 text-ink-soft">底数<input v-model="powerBase" class="input mt-1 font-mono text-sm" maxlength="160" spellcheck="false" aria-label="幂函数底数" /></label>
          <label class="min-w-0 flex-1 basis-24 text-xs leading-6 text-ink-soft">幂次<input v-model="powerExponent" class="input mt-1 font-mono text-sm" maxlength="160" spellcheck="false" aria-label="幂函数幂次" /></label>
          <button type="submit" class="btn-soft min-h-10 shrink-0" :disabled="rows.length >= 8">添加幂函数</button>
        </div>
        <p v-if="powerError" class="mt-2 text-xs leading-6 text-danger" role="alert">{{ powerError }}</p>
      </form>
      <form class="border-t border-line pt-3" @submit.prevent="addTrigFunction">
        <p class="text-xs font-medium text-ink">三角函数</p>
        <div class="mt-2 flex flex-wrap items-end gap-2">
          <label class="min-w-0 flex-1 basis-40 text-xs leading-6 text-ink-soft">函数
            <select v-model="trigChoice" class="input mt-1 font-mono text-sm">
              <optgroup v-for="group in trigGroups" :key="group.label" :label="group.label">
                <option v-for="name in group.options" :key="name" :value="name">{{ name }}</option>
              </optgroup>
            </select>
          </label>
          <button type="submit" class="btn-soft min-h-10 shrink-0" :disabled="rows.length >= 8">添加三角函数</button>
        </div>
        <p class="mt-2 text-xs leading-6 text-ink-soft">三角函数按弧度计算，可直接使用 pi；反三角返回弧度。</p>
        <p v-if="trigError" class="mt-2 text-xs leading-6 text-danger" role="alert">{{ trigError }}</p>
      </form>
    </div>

    <form class="mt-5 border-t border-line pt-4" @submit.prevent="applyWindow">
      <h3 class="text-sm font-medium text-ink">观察窗口</h3>
      <div class="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <label class="text-xs leading-6 text-ink-soft">x 最小值<input v-model="xMin" class="input mt-1 font-mono text-sm" inputmode="decimal" /></label>
        <label class="text-xs leading-6 text-ink-soft">x 最大值<input v-model="xMax" class="input mt-1 font-mono text-sm" inputmode="decimal" /></label>
        <label class="text-xs leading-6 text-ink-soft">y 最小值<input v-model="yMin" class="input mt-1 font-mono text-sm" inputmode="decimal" /></label>
        <label class="text-xs leading-6 text-ink-soft">y 最大值<input v-model="yMax" class="input mt-1 font-mono text-sm" inputmode="decimal" /></label>
      </div>
      <p v-if="windowError" class="mt-2 text-xs text-danger" role="alert">{{ windowError }}</p>
      <button type="submit" class="btn-soft mt-3 min-h-10">更新窗口</button>
    </form>
    <p class="mt-3 text-xs leading-6 text-ink-soft" role="status">{{ feedback }}</p>
  </div>
</template>
