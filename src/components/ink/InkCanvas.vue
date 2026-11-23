<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import InkToolbar, { type InkUiTool } from './InkToolbar.vue'
import {
  addInkItem,
  appendInkPoint,
  commitInkHistory,
  createInkAxes,
  createInkDocument,
  createInkHistory,
  createInkShape,
  createInkStroke,
  eraseInkAlongPath,
  eraseInkAt,
  finalizeInkStroke,
  inkPointFromPointer,
  redoInkHistory,
  renderInkDocument,
  renderInkToCanvas,
  serializeInkDocument,
  shouldStartInkPointer,
  undoInkHistory,
  type InkAxesKind,
  type InkDash,
  type InkDocument,
  type InkHistory,
  type InkShape,
  type InkShapeKind,
  type InkStroke,
} from '@/lib/ink'

const props = withDefaults(defineProps<{
  disabled?: boolean
  photo?: CanvasImageSource | null
  photoFit?: 'contain' | 'cover' | 'stretch'
  background?: string | null
  documentWidth?: number
  documentHeight?: number
  initialDocument?: InkDocument
  label?: string
}>(), { disabled: false, photo: null, photoFit: 'contain', background: '#ffffff', documentWidth: 1000, documentHeight: 1100, label: '通用手写笔记画布' })
const emit = defineEmits<{ change: [document: InkDocument]; error: [message: string] }>()
const canvas = ref<HTMLCanvasElement | null>(null)
const history = ref<InkHistory>(createInkHistory(props.initialDocument ?? createInkDocument(props.documentWidth, props.documentHeight)))
const tool = ref<InkUiTool>('pen')
const color = ref('#30302e')
const width = ref(7)
const lineDash = ref<InkDash>('solid')
const allowTouch = ref(true)
const active = ref<InkStroke | InkShape | null>(null)
const activePointer = ref<number | null>(null)
const eraserDocument = ref<InkDocument | null>(null)
let observer: ResizeObserver | null = null
let disposed = false
const displayDocument = computed(() => eraserDocument.value ?? active.value ? addActivePreview() : history.value.present)
const canUndo = computed(() => history.value.past.length > 0)
const canRedo = computed(() => history.value.future.length > 0)

function addActivePreview() {
  const current = active.value
  if (!current) return eraserDocument.value ?? history.value.present
  return addInkItem(eraserDocument.value ?? history.value.present, current)
}

function style() {
  return { color: color.value, width: width.value, lineDash: lineDash.value }
}

function redraw() {
  if (!canvas.value || disposed) return
  try {
    renderInkToCanvas(canvas.value, displayDocument.value, {
      photo: props.photo,
      photoFit: props.photoFit,
      background: props.background,
      devicePixelRatio: Math.min(window.devicePixelRatio || 1, 3),
    })
  } catch {
    emit('error', '画布渲染失败，请刷新页面后重试。')
  }
}

function commit(document: InkDocument) {
  history.value = commitInkHistory(history.value, document)
  active.value = null
  eraserDocument.value = null
  emit('change', history.value.present)
  redraw()
}

function point(event: PointerEvent) {
  const rect = canvas.value?.getBoundingClientRect()
  if (!rect) throw new Error('画布尚未就绪')
  return inkPointFromPointer(event, rect, history.value.present)
}

function start(event: PointerEvent) {
  if (props.disabled || !shouldStartInkPointer(event, activePointer.value, { allowTouch: allowTouch.value })) return
  event.preventDefault()
  const startPoint = point(event)
  activePointer.value = event.pointerId
  try { canvas.value?.setPointerCapture(event.pointerId) } catch { emit('error', '无法捕获这次书写，请重新落笔。') }
  if (tool.value === 'pen' || tool.value === 'highlighter') {
    active.value = createInkStroke(tool.value, style(), [startPoint])
  } else if (tool.value === 'eraser') {
    eraserDocument.value = eraseInkAt(history.value.present, startPoint, 12).document
  } else {
    active.value = createInkShape(tool.value as InkShapeKind, style(), startPoint, startPoint)
  }
  redraw()
}

function move(event: PointerEvent) {
  if (event.pointerId !== activePointer.value || props.disabled) return
  event.preventDefault()
  const events = event.getCoalescedEvents?.() ?? [event]
  for (const sample of events.length ? events : [event]) {
    const nextPoint = point(sample as PointerEvent)
    const current = active.value
    if (current?.kind === 'stroke') active.value = appendInkPoint(current, nextPoint)
    else if (current?.kind === 'shape') active.value = createInkShape(current.shape, current.style, current.start, nextPoint, current.id)
    else if (tool.value === 'eraser') eraserDocument.value = eraseInkAlongPath(eraserDocument.value ?? history.value.present, [nextPoint], 12).document
  }
  redraw()
}

function end(event?: PointerEvent) {
  if (event && activePointer.value !== null && event.pointerId !== activePointer.value) return
  const pointer = activePointer.value
  activePointer.value = null
  if (pointer !== null && canvas.value?.hasPointerCapture(pointer)) {
    try { canvas.value.releasePointerCapture(pointer) } catch { /* capture 已由浏览器释放 */ }
  }
  const current = active.value
  if (current?.kind === 'stroke') {
    const stroke = finalizeInkStroke(current)
    if (stroke) commit(addInkItem(history.value.present, stroke))
  } else if (current?.kind === 'shape') {
    if (current.start.x !== current.end.x || current.start.y !== current.end.y) commit(addInkItem(history.value.present, current))
    else { active.value = null; redraw() }
  } else if (eraserDocument.value) commit(eraserDocument.value)
}

function undo() {
  if (props.disabled || !canUndo.value) return
  end()
  history.value = undoInkHistory(history.value)
  emit('change', history.value.present)
  redraw()
}

function redo() {
  if (props.disabled || !canRedo.value) return
  history.value = redoInkHistory(history.value)
  emit('change', history.value.present)
  redraw()
}

function clear() {
  if (props.disabled || !history.value.present.items.length) return
  if (!window.confirm('清空全部笔迹、图形和坐标系？照片会保留。')) return
  end()
  commit(createInkDocument(history.value.present.width, history.value.present.height))
}

function insertAxes(kind: InkAxesKind) {
  if (props.disabled) return
  const document = history.value.present
  const item = createInkAxes(kind, { color: color.value, width: Math.max(2, width.value / 2), lineDash: 'solid' }, {
    x: document.width / 2, y: document.height / 2, width: document.width * 0.76, height: document.height * 0.62,
  })
  commit(addInkItem(document, item))
}

function keydown(event: KeyboardEvent) {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'z') return
  event.preventDefault()
  if (event.shiftKey) redo()
  else undo()
}

function reset(widthValue = props.documentWidth, heightValue = props.documentHeight) {
  end()
  history.value = createInkHistory(createInkDocument(widthValue, heightValue))
  emit('change', history.value.present)
  void nextTick(redraw)
}

async function exportPng(scale = 1.6): Promise<Blob> {
  end()
  const document = history.value.present
  const output = window.document.createElement('canvas')
  output.width = Math.round(document.width * scale)
  output.height = Math.round(document.height * scale)
  const context = output.getContext('2d')
  if (!context) throw new Error('当前浏览器无法生成笔记图片。')
  renderInkDocument(context, document, { width: output.width, height: output.height, devicePixelRatio: 1, background: props.background, photo: props.photo, photoFit: props.photoFit })
  return new Promise<Blob>((resolve, reject) => output.toBlob((value) => value ? resolve(value) : reject(new Error('笔记图片生成失败，请重试。')), 'image/png'))
}

watch(() => [props.photo, props.background, props.disabled], () => void nextTick(redraw))
watch(() => props.documentHeight, (height, previous) => { if (height !== previous) reset(props.documentWidth, height) })
onMounted(() => {
  observer = new ResizeObserver(redraw)
  if (canvas.value) observer.observe(canvas.value)
  void nextTick(redraw)
})
onBeforeUnmount(() => { disposed = true; end(); observer?.disconnect() })

defineExpose({
  exportPng,
  reset,
  undo,
  redo,
  getDocument: () => history.value.present,
  serialize: () => serializeInkDocument(history.value.present),
})
</script>

<template>
  <div class="min-w-0" :data-ink-count="history.present.items.length" data-ink-component>
    <InkToolbar
      v-model:tool="tool"
      v-model:color="color"
      v-model:width="width"
      v-model:line-dash="lineDash"
      v-model:allow-touch="allowTouch"
      :disabled="disabled"
      :can-undo="canUndo"
      :can-redo="canRedo"
      @undo="undo"
      @redo="redo"
      @clear="clear"
      @insert-axes="insertAxes"
    />
    <div class="mt-2 rounded-xl border border-line bg-paper p-2">
      <canvas
        ref="canvas"
        class="ink-canvas block w-full cursor-crosshair rounded-lg"
        :style="{ aspectRatio: `${history.present.width} / ${history.present.height}` }"
        :aria-label="label"
        :aria-disabled="disabled"
        :data-active-tool="tool"
        tabindex="0"
        data-ink-canvas
        @pointerdown="start"
        @pointermove="move"
        @pointerup="end"
        @pointercancel="end"
        @lostpointercapture="end"
        @keydown="keydown"
      >当前浏览器不支持画布，请使用新版浏览器。</canvas>
      <p class="mt-2 text-xs leading-6 text-ink-soft">手写笔支持轻重压感；鼠标使用稳定笔宽。关闭“触摸绘画”可避免平板手掌误触。Ctrl / Command + Z 撤销。</p>
    </div>
  </div>
</template>

<style scoped>
.ink-canvas { touch-action: none; user-select: none; -webkit-user-select: none; }
.ink-canvas:focus-visible { outline: 2px solid rgb(var(--c-focus)); outline-offset: 2px; }
.ink-canvas[aria-disabled='true'] { cursor: not-allowed; }
</style>
