<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Download, Minus, Plus, RotateCcw, Trash2 } from '@lucide/vue'
import { compileMathExpression } from '@/lib/math-expression'
import type { CoachPlotArtifact } from '@/types/coach'

const props = defineProps<{ artifact: CoachPlotArtifact }>()
const W = ref(640)
const H = computed(() => Math.max(230, Math.round(W.value * 0.625)))
const L = 46
const R = 14
const T = 20
const B = 42
const PW = computed(() => W.value - L - R)
const PH = computed(() => H.value - T - B)
const colors = ['#876044', '#326d76', '#a44e63', '#5b6f3d', '#7d60a4', '#b56b29', '#376cb1', '#88545f']
let nextId = 0
const rows = ref<Array<{ id: number; expression: string; draft: string; label?: string; visible: boolean; error: string }>>([])
const xRange = ref<[number, number]>([-5, 5])
const yRange = ref<[number, number]>([-5, 5])
const svgRef = ref<SVGSVGElement | null>(null)
let resizeObserver: ResizeObserver | undefined
const feedback = ref('')
const dragging = ref(false)
const drag = ref<{ pointerId: number; x: number; y: number; width: number; height: number; xr: [number, number]; yr: [number, number] } | null>(null)
const clipId = `plot-clip-${Math.random().toString(36).slice(2, 10)}`

onMounted(() => {
  if (!svgRef.value) return
  const resize = () => { W.value = Math.max(190, Math.round(svgRef.value?.getBoundingClientRect().width || 640)) }
  resize()
  resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(svgRef.value)
})
onBeforeUnmount(() => resizeObserver?.disconnect())

function resetView() {
  xRange.value = [...props.artifact.spec.xRange]
  yRange.value = [...props.artifact.spec.yRange]
}

watch(() => props.artifact, (artifact) => {
  rows.value = artifact.spec.functions.map((fn) => ({ id: nextId++, ...fn, draft: fn.expression, visible: true, error: '' }))
  resetView()
}, { immediate: true })

function apply(row: typeof rows.value[number]) {
  try {
    compileMathExpression(row.draft)
    row.expression = row.draft.trim()
    row.error = ''
    feedback.value = '已在本地更新图像'
  } catch (error) {
    row.error = error instanceof Error ? error.message : '表达式无法解析'
  }
}

function addFunction() {
  if (rows.value.length >= 8) return
  rows.value.push({ id: nextId++, expression: 'x', draft: 'x', visible: true, error: '' })
}

function format(value: number) {
  if (Math.abs(value) < 1e-12) return '0'
  if (Math.abs(value) >= 1e5 || Math.abs(value) < 0.001) return value.toExponential(1)
  return Number(value.toPrecision(5)).toString()
}

function ticks(range: [number, number]) {
  const span = range[1] - range[0]
  const count = W.value < 350 ? 3 : 5
  const base = 10 ** Math.floor(Math.log10(span / count))
  const ratio = span / count / base
  const step = (ratio <= 1 ? 1 : ratio <= 2 ? 2 : ratio <= 5 ? 5 : 10) * base
  const values: number[] = []
  for (let i = Math.ceil(range[0] / step); i <= Math.floor(range[1] / step) && values.length < 12; i++) values.push(i * step)
  return values
}

const xTicks = computed(() => ticks(xRange.value))
const yTicks = computed(() => ticks(yRange.value))
const sx = (x: number) => L + (x - xRange.value[0]) / (xRange.value[1] - xRange.value[0]) * PW.value
const sy = (y: number) => T + (yRange.value[1] - y) / (yRange.value[1] - yRange.value[0]) * PH.value

const curves = computed(() => rows.value.map((row, index) => {
  if (!row.visible) return { id: row.id, color: colors[index % colors.length], path: '' }
  let fn: (x: number) => number
  try {
    fn = compileMathExpression(row.expression)
  } catch {
    return { id: row.id, color: colors[index % colors.length], path: '' }
  }
  let path = ''
  let previous: { x: number; y: number; px: number; py: number } | null = null
  const span = xRange.value[1] - xRange.value[0]
  for (let i = 0; i <= 1600; i++) {
    const x = xRange.value[0] + span * i / 1600
    const y = fn(x)
    const px = sx(x)
    const py = sy(y)
    if (!Number.isFinite(y) || !Number.isFinite(py) || py < T - PH.value * 2 || py > T + PH.value * 3) {
      previous = null
      continue
    }
    let connected = previous !== null
    if (previous) {
      if (Math.abs(py - previous.py) > PH.value * 0.55) connected = false
      for (const fraction of [0.25, 0.5, 0.75]) {
        const inner = sy(fn(previous.x + (x - previous.x) * fraction))
        const expected = previous.py + (py - previous.py) * fraction
        if (!Number.isFinite(inner) || Math.abs(inner - expected) > PH.value * 0.18) connected = false
      }
    }
    path += `${connected ? 'L' : 'M'}${px.toFixed(3)},${py.toFixed(3)}`
    previous = { x, y, px, py }
  }
  return { id: row.id, color: colors[index % colors.length], path }
}))

function setView(xr: [number, number], yr: [number, number]) {
  const valid = [xr, yr].every(([min, max]) => Number.isFinite(min) && Number.isFinite(max) && max - min >= 1e-10 && Math.max(Math.abs(min), Math.abs(max)) <= 1e12)
  if (valid) {
    xRange.value = xr
    yRange.value = yr
  }
}

function zoom(factor: number, rx = 0.5, ry = 0.5) {
  const [xmin, xmax] = xRange.value
  const [ymin, ymax] = yRange.value
  const cx = xmin + (xmax - xmin) * rx
  const cy = ymax - (ymax - ymin) * ry
  setView([cx - (cx - xmin) * factor, cx + (xmax - cx) * factor], [cy - (cy - ymin) * factor, cy + (ymax - cy) * factor])
}

function wheel(event: WheelEvent) {
  const rect = svgRef.value?.getBoundingClientRect()
  if (!rect) return
  zoom(event.deltaY > 0 ? 1.15 : 1 / 1.15, Math.min(1, Math.max(0, ((event.clientX - rect.left) / rect.width * W.value - L) / PW.value)), Math.min(1, Math.max(0, ((event.clientY - rect.top) / rect.height * H.value - T) / PH.value)))
}

function pointerDown(event: PointerEvent) {
  if (event.button !== 0 || !svgRef.value) return
  const rect = svgRef.value.getBoundingClientRect()
  svgRef.value.setPointerCapture(event.pointerId)
  drag.value = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, width: rect.width, height: rect.height, xr: [...xRange.value], yr: [...yRange.value] }
  dragging.value = true
}

function pointerMove(event: PointerEvent) {
  const start = drag.value
  if (!start || event.pointerId !== start.pointerId) return
  const dx = (event.clientX - start.x) / start.width * W.value / PW.value * (start.xr[1] - start.xr[0])
  const dy = (event.clientY - start.y) / start.height * H.value / PH.value * (start.yr[1] - start.yr[0])
  setView([start.xr[0] - dx, start.xr[1] - dx], [start.yr[0] + dy, start.yr[1] + dy])
}

function pointerUp() {
  dragging.value = false
  drag.value = null
}

function pan(dx: number, dy: number) {
  const xs = (xRange.value[1] - xRange.value[0]) * dx
  const ys = (yRange.value[1] - yRange.value[0]) * dy
  setView([xRange.value[0] + xs, xRange.value[1] + xs], [yRange.value[0] + ys, yRange.value[1] + ys])
}

function exportSvg() {
  if (!svgRef.value) return
  try {
    const svg = svgRef.value.cloneNode(true) as SVGSVGElement
    svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    svg.setAttribute('width', String(W.value))
    svg.setAttribute('height', String(H.value))
    svg.removeAttribute('tabindex')
    const text = new XMLSerializer().serializeToString(svg)
    const url = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'function-plot.svg'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    feedback.value = '已导出当前视图 SVG'
  } catch {
    feedback.value = '导出失败，请重试'
  }
}
</script>

<template>
  <div class="min-w-0 p-2.5" data-testid="function-plot">
    <div class="mb-2 flex flex-wrap items-center gap-1">
      <button type="button" class="plot-tool" aria-label="放大图像" @click="zoom(1 / 1.4)"><Plus class="h-3.5 w-3.5" /><span>放大</span></button>
      <button type="button" class="plot-tool" aria-label="缩小图像" @click="zoom(1.4)"><Minus class="h-3.5 w-3.5" /><span>缩小</span></button>
      <button type="button" class="plot-tool" aria-label="重置图像视图" @click="resetView"><RotateCcw class="h-3.5 w-3.5" />重置</button>
      <button type="button" class="plot-tool ml-auto" aria-label="导出函数图像 SVG" @click="exportSvg"><Download class="h-3.5 w-3.5" />SVG</button>
    </div>
    <svg
      ref="svgRef"
      :viewBox="`0 0 ${W} ${H}`"
      role="img"
      :aria-label="`${artifact.title || '函数图像'}，使用方向键平移，加减键缩放`"
      tabindex="0"
      class="block w-full touch-none rounded-lg border border-line/70 focus:outline-brand"
      :class="dragging ? 'cursor-grabbing' : 'cursor-grab'"
      font-family="Georgia, serif"
      @wheel.prevent="wheel"
      @pointerdown="pointerDown"
      @pointermove="pointerMove"
      @pointerup="pointerUp"
      @pointercancel="pointerUp"
      @lostpointercapture="pointerUp"
      @keydown.left.prevent="pan(-0.15, 0)"
      @keydown.right.prevent="pan(0.15, 0)"
      @keydown.up.prevent="pan(0, 0.15)"
      @keydown.down.prevent="pan(0, -0.15)"
      @keydown.+.prevent="zoom(1 / 1.4)"
      @keydown.-.prevent="zoom(1.4)"
    >
      <title>{{ artifact.title || '函数图像' }}</title>
      <desc>{{ rows.filter(row => row.visible).map(row => `y = ${row.expression}`).join('；') }}</desc>
      <defs><clipPath :id="clipId"><rect :x="L" :y="T" :width="PW" :height="PH" /></clipPath></defs>
      <rect :width="W" :height="H" fill="#faf8f2" />
      <g v-for="x in xTicks" :key="`x-${x}`">
        <line :x1="sx(x)" :x2="sx(x)" :y1="T" :y2="H - B" stroke="#e6dfd2" stroke-width="1" />
        <text :x="sx(x)" :y="H - B + 21" fill="#71695d" font-size="13" text-anchor="middle">{{ format(x) }}</text>
      </g>
      <g v-for="y in yTicks" :key="`y-${y}`">
        <line :x1="L" :x2="W - R" :y1="sy(y)" :y2="sy(y)" stroke="#e6dfd2" stroke-width="1" />
        <text :x="L - 9" :y="sy(y) + 4" fill="#71695d" font-size="13" text-anchor="end">{{ format(y) }}</text>
      </g>
      <g :clip-path="`url(#${clipId})`">
        <line v-if="xRange[0] <= 0 && xRange[1] >= 0" :x1="sx(0)" :x2="sx(0)" :y1="T" :y2="H - B" stroke="#9a8b76" stroke-width="1.3" />
        <line v-if="yRange[0] <= 0 && yRange[1] >= 0" :x1="L" :x2="W - R" :y1="sy(0)" :y2="sy(0)" stroke="#9a8b76" stroke-width="1.3" />
        <path v-for="curve in curves" :key="curve.id" :d="curve.path" :stroke="curve.color" fill="none" stroke-width="2.3" stroke-linejoin="round" />
      </g>
      <rect :x="L" :y="T" :width="PW" :height="PH" fill="none" stroke="#cabfae" />
      <text :x="W - R - 2" :y="H - 8" fill="#71695d" font-size="14" text-anchor="end">x</text>
      <text :x="L - 20" y="14" fill="#71695d" font-size="14">y</text>
    </svg>
    <p class="my-1.5 text-2xs leading-5 text-ink-faint">拖动平移 · 滚轮或按钮缩放 · 编辑仅在本地生效</p>
    <div class="space-y-1.5">
      <form v-for="(row, index) in rows" :key="row.id" class="min-w-0" @submit.prevent="apply(row)">
        <label v-if="row.label" :for="`${clipId}-fn-${row.id}`" class="mb-0.5 block break-words text-2xs text-ink-soft">{{ row.label }}</label>
        <div class="flex min-w-0 items-center gap-1.5">
          <input v-model="row.visible" type="checkbox" class="h-4 w-4 shrink-0 accent-brand" :aria-label="`显示函数 ${index + 1}`" />
          <span class="shrink-0 font-serif text-xs" :style="{ color: colors[index % colors.length] }">y =</span>
          <input :id="`${clipId}-fn-${row.id}`" v-model="row.draft" :aria-label="`函数 ${index + 1} 表达式`" :aria-invalid="Boolean(row.error)" maxlength="160" spellcheck="false" class="h-8 min-w-0 flex-1 rounded-md border border-line bg-surface px-2 font-mono text-xs text-ink focus:border-brand focus:outline-hidden" />
          <button type="submit" class="plot-tool shrink-0">应用</button>
          <button v-if="rows.length > 1" type="button" class="plot-tool shrink-0 px-1.5" :aria-label="`删除函数 ${index + 1}`" @click="rows.splice(index, 1)"><Trash2 class="h-3.5 w-3.5" /></button>
        </div>
        <p v-if="row.error" class="mt-1 break-words text-2xs text-danger" role="alert">{{ row.error }}</p>
      </form>
    </div>
    <div class="mt-2 flex flex-wrap items-center justify-between gap-1.5">
      <button type="button" class="plot-tool" :disabled="rows.length >= 8" @click="addFunction"><Plus class="h-3.5 w-3.5" />添加函数</button>
      <span role="status" class="text-2xs text-ink-faint">{{ feedback }}</span>
    </div>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.plot-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-1 rounded-md border border-transparent px-2 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 focus-visible:outline-2 focus-visible:outline-brand disabled:cursor-not-allowed disabled:opacity-40;
}
</style>
