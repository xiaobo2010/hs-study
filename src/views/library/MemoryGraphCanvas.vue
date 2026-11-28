<script setup lang="ts">
import { computed, ref } from 'vue'
import { Minus, Plus, Scan } from '@lucide/vue'
import type { MemoryGraphEdge, MemoryGraphNode } from '@/api/memory'

const props = defineProps<{
  nodes: MemoryGraphNode[]
  edges: MemoryGraphEdge[]
  selectedId: number | null
  neighbors: number[]
}>()

const emit = defineEmits<{ select: [id: number] }>()

const VIEW_W = 860
const VIEW_H = 540
const PAD = 54

const hoverId = ref<number | null>(null)
const scale = ref(1)
const panX = ref(0)
const panY = ref(0)
const panning = ref(false)
let panStart = { x: 0, y: 0, px: 0, py: 0 }

function mulberry32(seed: number): () => number {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

interface Point {
  x: number
  y: number
}

function buildLayout(nodes: MemoryGraphNode[], edges: MemoryGraphEdge[]): Map<number, Point> {
  const positions = new Map<number, Point>()
  const n = nodes.length
  if (n === 0) return positions
  if (n === 1) {
    positions.set(nodes[0].id, { x: VIEW_W / 2, y: VIEW_H / 2 })
    return positions
  }
  let seed = 7
  for (const node of nodes) seed = (seed * 31 + node.id) % 2147483647
  const rand = mulberry32(seed)
  const xs = new Float64Array(n)
  const ys = new Float64Array(n)
  const index = new Map<number, number>()
  nodes.forEach((node, i) => {
    index.set(node.id, i)
    const angle = i * 2.399963 + rand() * 0.5
    const radius = 40 + 170 * Math.sqrt((i + 0.6) / n)
    xs[i] = Math.cos(angle) * radius
    ys[i] = Math.sin(angle) * radius
  })
  const links: Array<{ a: number; b: number; rest: number }> = []
  for (const edge of edges) {
    const a = index.get(edge.source)
    const b = index.get(edge.target)
    if (a === undefined || b === undefined || a === b) continue
    const similarity = Math.min(Math.max(edge.similarity, 0.5), 1)
    links.push({ a, b, rest: 240 - similarity * 150 })
  }
  const iterations = n > 90 ? 150 : 230
  for (let step = 0; step < iterations; step++) {
    const cooling = 1 - (step / iterations) * 0.85
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let dx = xs[i] - xs[j]
        let dy = ys[i] - ys[j]
        let d2 = dx * dx + dy * dy
        if (d2 < 1) {
          dx = rand() - 0.49
          dy = rand() - 0.49
          d2 = dx * dx + dy * dy + 0.8
        }
        const d = Math.sqrt(d2)
        const force = Math.min(3400 / d2, 30) * cooling
        const ux = (dx / d) * force
        const uy = (dy / d) * force
        xs[i] += ux
        ys[i] += uy
        xs[j] -= ux
        ys[j] -= uy
      }
    }
    for (const link of links) {
      const dx = xs[link.b] - xs[link.a]
      const dy = ys[link.b] - ys[link.a]
      const d = Math.sqrt(dx * dx + dy * dy) || 0.01
      const force = (d - link.rest) * 0.05 * cooling
      const ux = (dx / d) * force
      const uy = (dy / d) * force
      xs[link.a] += ux
      ys[link.a] += uy
      xs[link.b] -= ux
      ys[link.b] -= uy
    }
  }
  let minX = Infinity
  let maxX = -Infinity
  let minY = Infinity
  let maxY = -Infinity
  for (let i = 0; i < n; i++) {
    minX = Math.min(minX, xs[i])
    maxX = Math.max(maxX, xs[i])
    minY = Math.min(minY, ys[i])
    maxY = Math.max(maxY, ys[i])
  }
  const spanX = Math.max(maxX - minX, 1)
  const spanY = Math.max(maxY - minY, 1)
  const factor = Math.min((VIEW_W - PAD * 2) / spanX, (VIEW_H - PAD * 2) / spanY)
  const offsetX = (VIEW_W - spanX * factor) / 2
  const offsetY = (VIEW_H - spanY * factor) / 2
  nodes.forEach((node, i) => {
    positions.set(node.id, {
      x: Math.round(((xs[i] - minX) * factor + offsetX) * 10) / 10,
      y: Math.round(((ys[i] - minY) * factor + offsetY) * 10) / 10,
    })
  })
  return positions
}

const layout = computed(() => buildLayout(props.nodes, props.edges))

const edgeViews = computed(() => {
  const views: Array<{ key: string; from: Point; to: Point; hot: boolean; dim: boolean }> = []
  for (const edge of props.edges) {
    const from = layout.value.get(edge.source)
    const to = layout.value.get(edge.target)
    if (!from || !to) continue
    const hot = props.selectedId !== null && (edge.source === props.selectedId || edge.target === props.selectedId)
    views.push({
      key: `${edge.source}-${edge.target}`,
      from,
      to,
      hot,
      dim: props.selectedId !== null && !hot,
    })
  }
  return views
})

const transform = computed(() => {
  const cx = VIEW_W / 2
  const cy = VIEW_H / 2
  const s = scale.value
  return `translate(${cx * (1 - s) + panX.value} ${cy * (1 - s) + panY.value}) scale(${s})`
})

function isRelated(id: number): boolean {
  return id === props.selectedId || props.neighbors.includes(id)
}

function dotClass(node: MemoryGraphNode): Record<string, boolean> {
  const tone = node.subject ?? 'none'
  const stroked = !node.indexed || node.status !== 'active'
  const strokeTone = node.status === 'failed' ? 'sc-failed' : `sc-${tone}`
  return {
    [`t-${tone}`]: node.indexed,
    hollow: !node.indexed,
    'is-stroked': stroked,
    'is-dashed': node.status === 'pending',
    [strokeTone]: stroked,
  }
}

function nodeR(node: MemoryGraphNode): number {
  return node.id === props.selectedId ? 8.5 : 6.5
}

function labelVisible(id: number): boolean {
  return id === hoverId.value || (props.selectedId !== null && isRelated(id))
}

function shortTitle(title: string): string {
  return title.length > 14 ? `${title.slice(0, 13)}…` : title
}

function selectNode(id: number) {
  emit('select', id)
}

function zoomBy(factor: number) {
  scale.value = Math.min(2.4, Math.max(0.7, Number((scale.value * factor).toFixed(3))))
}

function resetView() {
  scale.value = 1
  panX.value = 0
  panY.value = 0
}

function onPanStart(event: PointerEvent) {
  if (event.pointerType !== 'mouse') return
  const target = event.currentTarget as SVGRectElement
  panStart = {
    x: event.clientX,
    y: event.clientY,
    px: panX.value,
    py: panY.value,
  }
  panning.value = true
  target.setPointerCapture(event.pointerId)
}

function onPanMove(event: PointerEvent) {
  if (!panning.value) return
  const svg = (event.currentTarget as SVGRectElement).ownerSVGElement
  const factor = svg ? VIEW_W / svg.getBoundingClientRect().width : 1
  panX.value = panStart.px + (event.clientX - panStart.x) * factor
  panY.value = panStart.py + (event.clientY - panStart.y) * factor
}

function onPanEnd(event: PointerEvent) {
  if (!panning.value) return
  panning.value = false
  const target = event.currentTarget as SVGRectElement
  if (target.hasPointerCapture(event.pointerId)) target.releasePointerCapture(event.pointerId)
}
</script>

<template>
  <div class="relative min-w-0">
    <svg
      :viewBox="`0 0 ${VIEW_W} ${VIEW_H}`"
      class="block h-[300px] w-full select-none sm:h-[380px] lg:h-[460px]"
      aria-hidden="true"
    >
      <rect
        x="0"
        y="0"
        :width="VIEW_W"
        :height="VIEW_H"
        class="graph-canvas-bg"
        :class="{ 'is-panning': panning }"
        @pointerdown="onPanStart"
        @pointermove="onPanMove"
        @pointerup="onPanEnd"
        @pointercancel="onPanEnd"
      />
      <g :transform="transform">
        <line
          v-for="edge in edgeViews"
          :key="edge.key"
          class="graph-edge"
          :class="{ 'is-hot': edge.hot, 'is-dim': edge.dim }"
          :x1="edge.from.x"
          :y1="edge.from.y"
          :x2="edge.to.x"
          :y2="edge.to.y"
        />
        <g
          v-for="(node, i) in nodes"
          :key="node.id"
          class="graph-node"
          :class="{ 'is-selected': node.id === selectedId, 'is-dim': selectedId !== null && !isRelated(node.id) }"
          :style="{ animationDelay: `${Math.min(i * 16, 560)}ms` }"
          @mouseenter="hoverId = node.id"
          @mouseleave="hoverId = null"
          @click="selectNode(node.id)"
        >
          <title>{{ node.title }}</title>
          <circle class="graph-ring" :cx="layout.get(node.id)?.x" :cy="layout.get(node.id)?.y" r="13" />
          <circle
            class="graph-dot"
            :class="dotClass(node)"
            :cx="layout.get(node.id)?.x"
            :cy="layout.get(node.id)?.y"
            :r="nodeR(node)"
          />
          <text
            v-if="labelVisible(node.id)"
            class="graph-label"
            :x="layout.get(node.id)?.x"
            :y="(layout.get(node.id)?.y ?? 0) + 27"
            text-anchor="middle"
          >{{ shortTitle(node.title) }}</text>
          <circle
            class="graph-hit"
            :cx="layout.get(node.id)?.x"
            :cy="layout.get(node.id)?.y"
            r="17"
          />
        </g>
      </g>
    </svg>

    <div class="absolute right-2 top-2 flex gap-1">
      <button type="button" class="graph-tool" aria-label="放大" @click="zoomBy(1.25)">
        <Plus class="size-3.5" aria-hidden="true" />
      </button>
      <button type="button" class="graph-tool" aria-label="缩小" @click="zoomBy(0.8)">
        <Minus class="size-3.5" aria-hidden="true" />
      </button>
      <button type="button" class="graph-tool" aria-label="重置视图" @click="resetView">
        <Scan class="size-3.5" aria-hidden="true" />
      </button>
    </div>
    <p class="mt-2 text-2xs leading-5 text-ink-faint">点一下节点看详情；桌面端可按住背景拖动，右上角缩放。</p>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.graph-canvas-bg {
  fill: transparent;
  cursor: grab;
}

.graph-canvas-bg.is-panning {
  cursor: grabbing;
}

.graph-edge {
  stroke: rgb(var(--c-ink) / 0.16);
  stroke-width: 1.25;
  transition: stroke 160ms var(--ease-soft);
}

.graph-edge.is-hot {
  stroke: rgb(var(--c-ink) / 0.42);
  stroke-width: 1.75;
}

.graph-edge.is-dim {
  stroke: rgb(var(--c-ink) / 0.07);
}

.graph-node {
  cursor: pointer;
  transform-box: fill-box;
  transform-origin: center;
  animation: graph-pop 320ms var(--ease-soft) both;
  transition: opacity 160ms var(--ease-soft);
}

.graph-node.is-dim {
  opacity: 0.4;
}

.graph-dot.t-chinese { fill: rgb(var(--c-chinese)); }
.graph-dot.t-math { fill: rgb(var(--c-math)); }
.graph-dot.t-english { fill: rgb(var(--c-english)); }
.graph-dot.t-none { fill: rgb(var(--c-ink-soft)); }

.graph-dot.hollow {
  fill: var(--c-surface);
}

.graph-dot.is-stroked {
  stroke-width: 2.25;
}

.graph-dot.is-dashed {
  stroke-dasharray: 3 2;
}

.graph-dot.sc-chinese { stroke: rgb(var(--c-chinese)); }
.graph-dot.sc-math { stroke: rgb(var(--c-math)); }
.graph-dot.sc-english { stroke: rgb(var(--c-english)); }
.graph-dot.sc-none { stroke: rgb(var(--c-ink-soft)); }
.graph-dot.sc-failed { stroke: rgb(var(--c-danger)); }

.graph-ring {
  fill: none;
  stroke: rgb(var(--c-ink-soft));
  stroke-width: 1.5;
  opacity: 0;
  transition: opacity 160ms var(--ease-soft);
}

.graph-node:hover .graph-ring {
  opacity: 0.45;
}

.graph-node.is-selected .graph-ring {
  stroke: rgb(var(--c-brand));
  stroke-width: 2.5;
  opacity: 1;
}

.graph-label {
  font-family: var(--font-body);
  font-size: 13px;
  fill: rgb(var(--c-ink-soft));
  paint-order: stroke;
  stroke: var(--c-surface);
  stroke-width: 3.5px;
  stroke-linejoin: round;
  pointer-events: none;
}

.graph-hit {
  fill: transparent;
}

.graph-tool {
  display: inline-flex;
  height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  border-radius: 9999px;
  border: 1px solid var(--c-line);
  background: var(--c-surface);
  padding: 0 0.5rem;
  color: rgb(var(--c-ink-soft));
  transition: color 160ms var(--ease-soft), background-color 160ms var(--ease-soft);
}

.graph-tool:hover {
  background: rgb(var(--c-sand) / 0.8);
  color: rgb(var(--c-ink));
}

@keyframes graph-pop {
  from {
    opacity: 0;
    transform: scale(0.55);
  }
}

@media (prefers-reduced-motion: reduce) {
  .graph-node,
  .graph-edge,
  .graph-ring,
  .graph-tool {
    animation: none;
    transition: none;
  }
}
</style>
