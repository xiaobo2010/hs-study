<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Maximize2, Minus, Plus, Ratio } from '@lucide/vue'
import { isSafeMindmapSource } from './outlineMindmap'
import type { AnnotationTone, MindmapDoc } from './outlineMindmap'
import {
  buildFlowMindmapSource,
  fitMapScale,
  MAP_MAX_ZOOM,
  MAP_MIN_ZOOM,
  MAP_READABLE_SCALE,
  mapStructureKey,
  planMapLayout,
  type MapPlan,
} from './flowMindmap'

const props = withDefaults(
  defineProps<{ doc: MindmapDoc | null; tones?: Record<string, AnnotationTone>; selectedId?: string | null; label?: string }>(),
  { tones: () => ({}), selectedId: null, label: '大纲思维导图' },
)
const emit = defineEmits<{ select: [id: string] }>()

const svgBox = ref<HTMLDivElement | null>(null)
const host = ref<HTMLDivElement | null>(null)
const error = ref('')
const loading = ref(false)
const zoom = ref(1)
const width = ref(360)
const height = ref(240)
const compact = ref(false)
const structureKey = ref('')
const empty = computed(() => !props.doc || (!props.doc.root.text.trim() && !props.doc.root.children.length))
const tooSmall = computed(() => zoom.value < MAP_READABLE_SCALE)

let generation = 0
let disposed = false
let refitNext = false
let renderTimer: ReturnType<typeof setTimeout> | null = null
let observer: ResizeObserver | null = null

function boxSize(): { w: number; h: number } {
  const box = svgBox.value
  return { w: (box?.clientWidth || 900) - 16, h: (box?.clientHeight || 480) - 16 }
}

function sanitize(svg: XMLDocument) {
  const root = svg.documentElement
  root.querySelectorAll('script, foreignObject, iframe, object, embed, image, audio, video').forEach((node) => node.remove())
  for (const node of [root, ...Array.from(root.querySelectorAll('*'))]) {
    for (const attribute of Array.from(node.attributes)) {
      if (/^on/i.test(attribute.name) || /^(?:href|xlink:href|src)$/i.test(attribute.name)) node.removeAttribute(attribute.name)
    }
  }
  root.removeAttribute('style')
}

function highlightSelection(svg: XMLDocument) {
  if (!props.selectedId) return
  const group = svg.querySelector(`g.node[id*="flowchart-${props.selectedId}-"]`)
  if (!group) return
  const shape = group.querySelector('rect, circle, path, polygon')
  if (!shape) return
  shape.setAttribute('style', 'stroke:rgb(var(--c-focus));stroke-width:3.5px')
}

function rescale() {
  const root = svgBox.value?.querySelector('svg')
  if (!root) return
  root.setAttribute('width', String(Math.ceil(width.value * zoom.value)))
  root.setAttribute('height', String(Math.ceil(height.value * zoom.value)))
}

function fitWhole() {
  const box = boxSize()
  zoom.value = fitMapScale(width.value, height.value, box.w, box.h)
  rescale()
}

function fitWidth() {
  const box = boxSize()
  if (!(width.value > 0)) return
  zoom.value = Math.max(MAP_MIN_ZOOM, Math.min(MAP_MAX_ZOOM, box.w / width.value))
  rescale()
}
function changeZoom(factor: number) {
  zoom.value = Math.max(MAP_MIN_ZOOM, Math.min(MAP_MAX_ZOOM, zoom.value * factor))
  rescale()
}

function resetZoom() {
  zoom.value = 1
  rescale()
}

async function render() {
  const current = ++generation
  error.value = ''
  if (!props.doc || empty.value) {
    svgBox.value?.replaceChildren()
    loading.value = false
    return
  }
  const doc = props.doc
  const box = boxSize()
  const plan: MapPlan = planMapLayout(doc, box.w, box.h)
  let source = ''
  try {
    source = buildFlowMindmapSource(doc, props.tones, plan)
  } catch {
    error.value = '导图节点编号异常，先检查节点句子有没有异常符号。'
    return
  }
  if (!isSafeMindmapSource(source)) {
    error.value = '这份导图源码不合规，已停止渲染。'
    return
  }
  loading.value = true
  const container = document.createElement('div')
  container.setAttribute('aria-hidden', 'true')
  container.style.cssText = 'position:fixed;left:-100000px;top:0;visibility:hidden;pointer-events:none;'
  if (!host.value) {
    loading.value = false
    return
  }
  host.value.appendChild(container)
  try {
    const { default: mermaid } = await import('mermaid')
    if (disposed || current !== generation) return
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      htmlLabels: false,
      suppressErrorRendering: true,
      maxTextSize: 20000,
      maxEdges: 160,
      theme: 'base',
      fontFamily: 'Georgia, "Noto Serif SC", serif',
      themeVariables: {
        primaryColor: '#f2ebde',
        primaryTextColor: '#423c32',
        primaryBorderColor: '#a18c70',
        lineColor: '#8d785d',
        secondaryColor: '#e8eee6',
        tertiaryColor: '#faf8f2',
        fontSize: '14px',
      },
      flowchart: { htmlLabels: false, useMaxWidth: true, curve: 'basis' },
    })
    const result = await mermaid.render(`outline-mindmap-${Math.random().toString(36).slice(2, 12)}`, source, container)
    if (disposed || current !== generation) return
    const parsed = new DOMParser().parseFromString(result.svg, 'image/svg+xml')
    const root = parsed.documentElement
    if (root.localName !== 'svg' || parsed.querySelector('parsererror')) throw new Error('导图无法显示')
    sanitize(parsed)
    highlightSelection(parsed)
    const viewBox = root.getAttribute('viewBox')?.split(/[\s,]+/).map(Number)
    if (viewBox?.length === 4 && viewBox.every(Number.isFinite) && viewBox[2] > 0 && viewBox[3] > 0) {
      width.value = viewBox[2]
      height.value = viewBox[3]
    }
    root.setAttribute('preserveAspectRatio', 'xMidYMid meet')
    if (!svgBox.value) return
    svgBox.value.replaceChildren(document.importNode(root, true))
    compact.value = plan.compact
    const key = mapStructureKey(doc, plan)
    const structureChanged = key !== structureKey.value
    structureKey.value = key
    if (structureChanged || refitNext) {
      refitNext = false
      fitWhole()
    } else {
      rescale()
    }
  } catch {
    if (!disposed && current === generation) error.value = '导图暂时画不出来，先检查节点句子有没有异常符号。'
  } finally {
    container.remove()
    if (!disposed && current === generation) loading.value = false
  }
}

function scheduleRender(delay = 320) {
  if (disposed) return
  if (renderTimer) clearTimeout(renderTimer)
  renderTimer = setTimeout(() => {
    renderTimer = null
    void render()
  }, delay)
}

function pickNode(event: MouseEvent) {
  const target = (event.target as Element | null)?.closest?.('g.node')
  const id = target?.getAttribute('id') ?? ''
  const match = /flowchart-(n\d{1,4})-/.exec(id)
  if (match) emit('select', match[1])
}

watch(() => props.doc, () => scheduleRender(), { flush: 'post' })
watch(() => props.tones, () => scheduleRender(), { flush: 'post' })
watch(() => props.selectedId, () => scheduleRender(0), { flush: 'post' })

function visibleBox(): { w: number; h: number } {
  const box = svgBox.value
  return { w: box?.clientWidth ?? 0, h: box?.clientHeight ?? 0 }
}

onMounted(() => {
  scheduleRender(0)
  if (typeof ResizeObserver === 'undefined' || !svgBox.value) return
  let last = visibleBox()
  observer = new ResizeObserver(() => {
    const now = visibleBox()
    if (!now.w || !now.h) return
    if (Math.abs(now.w - last.w) < 2 && Math.abs(now.h - last.h) < 2) return
    last = now
    refitNext = true
    scheduleRender(80)
  })
  observer.observe(svgBox.value)
  if (!last.w || !last.h) {
    requestAnimationFrame(() => {
      const now = visibleBox()
      if (now.w && now.h && (Math.abs(now.w - last.w) >= 2 || Math.abs(now.h - last.h) >= 2)) {
        last = now
        refitNext = true
        scheduleRender(0)
      }
    })
  }
})
onBeforeUnmount(() => {
  disposed = true
  generation++
  if (renderTimer) clearTimeout(renderTimer)
  observer?.disconnect()
  observer = null
})
</script>

<template>
  <div class="min-w-0" data-testid="outline-mindmap">
    <div ref="host" aria-hidden="true" />
    <div class="mb-1 flex flex-wrap items-center gap-1">
      <button type="button" class="diagram-tool" aria-label="导图适应全貌" @click="fitWhole"><Maximize2 class="h-3.5 w-3.5" />全貌</button>
      <button type="button" class="diagram-tool" aria-label="导图适应宽度" @click="fitWidth"><Ratio class="h-3.5 w-3.5" />适应宽度</button>
      <button type="button" class="diagram-tool" aria-label="放大导图" @click="changeZoom(1.25)"><Plus class="h-3.5 w-3.5" />放大</button>
      <button type="button" class="diagram-tool" aria-label="缩小导图" @click="changeZoom(0.8)"><Minus class="h-3.5 w-3.5" />缩小</button>
      <button type="button" class="diagram-tool" aria-label="导图恢复原始大小" @click="resetZoom">100%</button>
      <span class="ml-auto text-2xs tabular-nums text-ink-faint">{{ Math.round(zoom * 100) }}%</span>
    </div>
    <p v-if="loading" class="px-1 py-5 text-xs text-ink-faint" role="status">正在画导图…</p>
    <p v-if="error" class="rounded-md bg-sand/50 px-2 py-2 text-xs leading-5 text-ink-soft" role="status">{{ error }}</p>
    <p v-if="empty && !loading" class="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
      还没有导图。写好思路草稿或点「AI 生成大纲」，导图会自动画出来。
    </p>
    <div
      ref="svgBox"
      class="svg-box overflow-auto rounded-xl border border-line/60 bg-surface p-2"
      role="img"
      :aria-label="label"
      :style="{ height: 'clamp(19rem, 54vh, 34rem)' }"
      @click="pickNode"
    />
    <p v-if="compact" class="mt-1 text-2xs leading-5 text-ink-faint" role="status">长纲已用紧凑布局：子节点并入分支标签，改句子去下面的节点行。</p>
    <p v-if="tooSmall && !empty" class="mt-1 text-2xs leading-5 text-warn" role="status">
      当前是全貌缩放（{{ Math.round(zoom * 100) }}%），字偏小：点节点跳到对应行看详情，或点「100%」放大后横向滑动。
    </p>
    <p class="mt-1 text-2xs text-ink-faint">导图随修改自动更新；点节点跳到对应行。</p>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.diagram-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-1 rounded-md border border-transparent px-2 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 focus-visible:outline-2 focus-visible:outline-brand;
}
.svg-box :deep(svg g.node) {
  cursor: pointer;
}
.svg-box :deep(svg g.node:hover) {
  opacity: 0.82;
}
</style>
