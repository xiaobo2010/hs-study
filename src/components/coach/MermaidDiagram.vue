<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Copy, Code2, Minus, Plus } from '@lucide/vue'
import { isSafeMermaidSource } from '@/api/coach'

const props = defineProps<{ source: string; title?: string }>()
const srcdoc = ref('')
const error = ref('')
const loading = ref(false)
const diagramHost = ref<HTMLDivElement | null>(null)
const showSource = ref(false)
const copyStatus = ref('')
const height = ref(260)
const zoom = ref(1)
const iframeRef = ref<HTMLIFrameElement | null>(null)
let svgMarkup = ''
let svgWidth = 360
let svgHeight = 260
let generation = 0
let disposed = false

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] ?? char)

function updateDocument() {
  const width = Math.ceil(svgWidth * zoom.value)
  const diagramHeight = Math.ceil(svgHeight * zoom.value)
  height.value = Math.min(520, Math.max(150, diagramHeight + 32))
  srcdoc.value = `<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; connect-src 'none'; img-src 'none'; font-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><meta name="referrer" content="no-referrer"><title>${escapeHtml(props.title || '学习导图')}</title><style>html,body{margin:0;min-width:100%;min-height:100%;background:#faf8f2}body{box-sizing:border-box;padding:10px}svg{display:block;width:${width}px;height:${diagramHeight}px;max-width:none!important;margin:auto}a{pointer-events:none}</style></head><body>${svgMarkup}</body></html>`
}

function changeZoom(factor: number) {
  zoom.value = Math.max(0.2, Math.min(3, zoom.value * factor))
  updateDocument()
}

function fit() {
  zoom.value = Math.min(1.5, Math.max(0.2, ((iframeRef.value?.clientWidth || 360) - 24) / svgWidth))
  updateDocument()
}

async function render() {
  const current = ++generation
  srcdoc.value = ''
  error.value = ''
  if (!isSafeMermaidSource(props.source)) {
    error.value = '此导图包含不支持或不安全的语法，已停止渲染。'
    showSource.value = true
    return
  }
  loading.value = true
  const id = `coach-diagram-${Math.random().toString(36).slice(2, 12)}`
  const container = document.createElement('div')
  container.setAttribute('aria-hidden', 'true')
  container.style.cssText = 'position:fixed;left:-100000px;top:0;visibility:hidden;pointer-events:none;'
  if (!diagramHost.value) return
  diagramHost.value.appendChild(container)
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
      mindmap: { useMaxWidth: true, padding: 12 },
    })
    const result = await mermaid.render(id, props.source, container)
    if (disposed || current !== generation) return
    const doc = new DOMParser().parseFromString(result.svg, 'image/svg+xml')
    const svg = doc.documentElement
    if (svg.localName !== 'svg' || doc.querySelector('parsererror')) throw new Error('导图无法显示')
    svg.querySelectorAll('script, foreignObject, iframe, object, embed, image, audio, video').forEach((node) => node.remove())
    for (const node of [svg, ...Array.from(svg.querySelectorAll('*'))]) {
      for (const attribute of Array.from(node.attributes)) {
        if (/^on/i.test(attribute.name) || /^(?:href|xlink:href|src)$/i.test(attribute.name)) node.removeAttribute(attribute.name)
      }
    }
    const viewBox = svg.getAttribute('viewBox')?.split(/[\s,]+/).map(Number)
    if (viewBox?.length === 4 && viewBox.every(Number.isFinite) && viewBox[2] > 0 && viewBox[3] > 0) {
      svgWidth = viewBox[2]
      svgHeight = viewBox[3]
    }
    svg.setAttribute('width', '100%')
    svg.setAttribute('height', '100%')
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet')
    svg.removeAttribute('style')
    svgMarkup = new XMLSerializer().serializeToString(svg)
    zoom.value = 1
    updateDocument()
  } catch {
    if (!disposed && current === generation) {
      error.value = '导图暂时无法渲染，可复制下方源码。'
      showSource.value = true
    }
  } finally {
    container.remove()
    if (!disposed && current === generation) loading.value = false
  }
}

async function copySource() {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(props.source)
    else {
      const input = document.createElement('textarea')
      input.value = props.source
      input.style.cssText = 'position:fixed;opacity:0;'
      document.body.appendChild(input)
      input.select()
      const copied = document.execCommand('copy')
      input.remove()
      if (!copied) throw new Error('copy')
    }
    copyStatus.value = '已复制'
  } catch {
    showSource.value = true
    copyStatus.value = '复制失败，请选中源码复制'
  }
}

onMounted(render)
watch(() => props.source, render, { flush: 'post' })
onBeforeUnmount(() => {
  disposed = true
  generation++
})
</script>

<template>
  <div class="min-w-0 p-2.5" data-testid="mermaid-diagram">
    <div ref="diagramHost" aria-hidden="true" />
    <p v-if="loading" class="px-1 py-5 text-xs text-ink-faint" role="status">正在绘制导图…</p>
    <p v-if="error" class="mb-2 rounded-md bg-sand/50 px-2 py-2 text-xs leading-5 text-ink-soft" role="status">{{ error }}</p>
    <div v-if="srcdoc" class="mb-1 flex flex-wrap items-center gap-1">
      <button type="button" class="diagram-tool" aria-label="放大导图" @click="changeZoom(1.25)"><Plus class="h-3.5 w-3.5" />放大</button>
      <button type="button" class="diagram-tool" aria-label="缩小导图" @click="changeZoom(0.8)"><Minus class="h-3.5 w-3.5" />缩小</button>
      <button type="button" class="diagram-tool" aria-label="导图适应宽度" @click="fit">适应</button>
      <span class="ml-auto text-2xs text-ink-faint">{{ Math.round(zoom * 100) }}%</span>
    </div>
    <iframe v-if="srcdoc" ref="iframeRef" :srcdoc="srcdoc" sandbox="" referrerpolicy="no-referrer" :title="title || '学习导图'" class="block w-full rounded-lg border border-line/60" :style="{ height: `${height}px` }" />
    <p v-if="srcdoc" class="mt-1 text-2xs text-ink-faint">图内可横向滑动查看</p>
    <div class="mt-1.5 flex flex-wrap items-center gap-1">
      <button type="button" class="diagram-tool" :aria-expanded="showSource" @click="showSource = !showSource"><Code2 class="h-3.5 w-3.5" />{{ showSource ? '收起源码' : '查看源码' }}</button>
      <button type="button" class="diagram-tool ml-auto" @click="copySource"><Copy class="h-3.5 w-3.5" />复制源码</button>
      <span v-if="copyStatus" role="status" class="text-2xs text-ink-faint">{{ copyStatus }}</span>
    </div>
    <pre v-if="showSource" tabindex="0" class="mt-1.5 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-surface p-2 font-mono text-2xs leading-5 text-ink-soft">{{ source }}</pre>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.diagram-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-1 rounded-md border border-transparent px-2 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
