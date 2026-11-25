<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { Minus, Plus } from 'lucide-vue-next'
import { isSafeMindmapSource } from './outlineMindmap'

const props = withDefaults(
  defineProps<{ source: string; selectedId?: string | null; label?: string }>(),
  { selectedId: null, label: '大纲思维导图' },
)
const emit = defineEmits<{ select: [id: string] }>()

const host = ref<HTMLDivElement | null>(null)
const svgBox = ref<HTMLDivElement | null>(null)
const error = ref('')
const loading = ref(false)
const zoom = ref(1)
const width = ref(360)
const height = ref(240)
let generation = 0
let disposed = false
let fitOnRender = true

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

async function render() {
  const current = ++generation
  error.value = ''
  if (!props.source.trim()) {
    svgBox.value?.replaceChildren()
    return
  }
  if (!isSafeMindmapSource(props.source)) {
    error.value = '这份导图源码不合规，已停止渲染。'
    return
  }
  loading.value = true
  const container = document.createElement('div')
  container.setAttribute('aria-hidden', 'true')
  container.style.cssText = 'position:fixed;left:-100000px;top:0;visibility:hidden;pointer-events:none;'
  if (!host.value) return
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
    const result = await mermaid.render(`outline-mindmap-${Math.random().toString(36).slice(2, 12)}`, props.source, container)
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
    root.setAttribute('width', String(Math.ceil(width.value * zoom.value)))
    root.setAttribute('height', String(Math.ceil(height.value * zoom.value)))
    root.setAttribute('preserveAspectRatio', 'xMidYMid meet')
    if (!svgBox.value) return
    svgBox.value.replaceChildren(document.importNode(root, true))
    if (fitOnRender) {
      fitOnRender = false
      fit()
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

function rescale() {
  const root = svgBox.value?.querySelector('svg')
  if (!root) return
  root.setAttribute('width', String(Math.ceil(width.value * zoom.value)))
  root.setAttribute('height', String(Math.ceil(height.value * zoom.value)))
}

function changeZoom(factor: number) {
  zoom.value = Math.max(0.2, Math.min(3, zoom.value * factor))
  rescale()
}

function fit() {
  zoom.value = Math.min(1.5, Math.max(0.2, ((svgBox.value?.clientWidth || 360) - 16) / width.value))
  rescale()
}

function pickNode(event: MouseEvent) {
  const target = (event.target as Element | null)?.closest?.('g.node')
  const id = target?.getAttribute('id') ?? ''
  const match = /flowchart-(n\d{1,4})-/.exec(id)
  if (match) emit('select', match[1])
}

watch(() => props.source, () => {
  fitOnRender = true
  render()
}, { flush: 'post' })
watch(() => props.selectedId, render, { flush: 'post' })
onBeforeUnmount(() => {
  disposed = true
  generation++
})
</script>

<template>
  <div class="min-w-0" data-testid="outline-mindmap">
    <div ref="host" aria-hidden="true" />
    <p v-if="loading" class="px-1 py-5 text-xs text-ink-faint" role="status">正在画导图…</p>
    <p v-if="error" class="rounded-md bg-sand/50 px-2 py-2 text-xs leading-5 text-ink-soft" role="status">{{ error }}</p>
    <p v-if="!source.trim() && !loading" class="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">
      还没有导图。写好草稿或改好节点后，点上面的「更新导图」。
    </p>
    <div class="mb-1 flex flex-wrap items-center gap-1">
      <button type="button" class="diagram-tool" aria-label="放大导图" @click="changeZoom(1.25)"><Plus class="h-3.5 w-3.5" />放大</button>
      <button type="button" class="diagram-tool" aria-label="缩小导图" @click="changeZoom(0.8)"><Minus class="h-3.5 w-3.5" />缩小</button>
      <button type="button" class="diagram-tool" aria-label="导图适应宽度" @click="fit">适应</button>
      <span class="ml-auto text-2xs text-ink-faint">{{ Math.round(zoom * 100) }}%</span>
    </div>
    <div
      ref="svgBox"
      class="svg-box overflow-auto rounded-xl border border-line/60 bg-white p-2"
      role="img"
      :aria-label="label"
      :style="{ maxHeight: '34rem' }"
      @click="pickNode"
    />
    <p class="mt-1 text-2xs text-ink-faint">图可缩放、横向滑动；点节点跳到对应行。</p>
  </div>
</template>

<style scoped>
.diagram-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-1 rounded-md border border-transparent px-2 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand;
}
.svg-box :deep(svg g.node) {
  cursor: pointer;
}
.svg-box :deep(svg g.node:hover) {
  opacity: 0.82;
}
</style>
