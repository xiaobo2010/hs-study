<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { Camera, ImagePlus, PenLine, RotateCcw, Trash2, Undo2 } from 'lucide-vue-next'

const props = withDefaults(defineProps<{ disabled?: boolean }>(), { disabled: false })
const emit = defineEmits<{ change: [hasContent: boolean]; error: [message: string] }>()

interface Point { x: number; y: number }
interface Stroke { color: string; width: number; points: Point[] }

const canvas = ref<HTMLCanvasElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const cameraInput = ref<HTMLInputElement | null>(null)
const color = ref('#30302e')
const width = ref(6)
const photoName = ref('')
const loading = ref(false)
const strokeCount = ref(0)
const logicalWidth = 1000
const logicalHeight = ref(1100)
const colors = [
  { value: '#30302e', label: '墨黑' },
  { value: '#a54732', label: '赭红' },
  { value: '#52634c', label: '深绿' },
]
const widths = [{ value: 3, label: '细' }, { value: 6, label: '中' }, { value: 10, label: '粗' }]
const locked = computed(() => props.disabled || loading.value)
let strokes: Stroke[] = []
let photo: HTMLImageElement | null = null
let activePointer: number | null = null
let observer: ResizeObserver | null = null
let imageSequence = 0
let mounted = true

function changed() {
  strokeCount.value = strokes.length
  emit('change', photo !== null || strokes.length > 0)
}

function drawStroke(context: CanvasRenderingContext2D, stroke: Stroke) {
  const first = stroke.points[0]
  if (!first) return
  context.strokeStyle = stroke.color
  context.fillStyle = stroke.color
  context.lineWidth = stroke.width
  context.lineCap = 'round'
  context.lineJoin = 'round'
  context.beginPath()
  if (stroke.points.length === 1) {
    context.arc(first.x, first.y, stroke.width / 2, 0, Math.PI * 2)
    context.fill()
    return
  }
  context.moveTo(first.x, first.y)
  for (const point of stroke.points.slice(1)) context.lineTo(point.x, point.y)
  context.stroke()
}

function render(target: HTMLCanvasElement) {
  const context = target.getContext('2d')
  if (!context) throw new Error('当前浏览器无法使用画布，请尝试更新浏览器。')
  context.setTransform(target.width / logicalWidth, 0, 0, target.height / logicalHeight.value, 0, 0)
  context.fillStyle = '#ffffff'
  context.fillRect(0, 0, logicalWidth, logicalHeight.value)
  if (photo) {
    const scale = Math.min(logicalWidth / photo.naturalWidth, logicalHeight.value / photo.naturalHeight)
    const imageWidth = photo.naturalWidth * scale
    const imageHeight = photo.naturalHeight * scale
    context.drawImage(photo, (logicalWidth - imageWidth) / 2, (logicalHeight.value - imageHeight) / 2, imageWidth, imageHeight)
  }
  for (const stroke of strokes) drawStroke(context, stroke)
}

function redraw() {
  if (canvas.value) render(canvas.value)
}

function resize() {
  const target = canvas.value
  if (!target) return
  const rect = target.getBoundingClientRect()
  const dpr = Math.min(window.devicePixelRatio || 1, 3)
  target.width = Math.max(1, Math.round(rect.width * dpr))
  target.height = Math.max(1, Math.round(rect.height * dpr))
  redraw()
}

function point(event: PointerEvent): Point {
  const rect = canvas.value!.getBoundingClientRect()
  return {
    x: Math.max(0, Math.min(logicalWidth, (event.clientX - rect.left) * logicalWidth / rect.width)),
    y: Math.max(0, Math.min(logicalHeight.value, (event.clientY - rect.top) * logicalHeight.value / rect.height)),
  }
}

function start(event: PointerEvent) {
  if (locked.value || activePointer !== null || (event.pointerType === 'mouse' && event.button !== 0)) return
  event.preventDefault()
  activePointer = event.pointerId
  canvas.value?.setPointerCapture(event.pointerId)
  strokes.push({ color: color.value, width: width.value, points: [point(event)] })
  changed()
  redraw()
}

function move(event: PointerEvent) {
  if (event.pointerId !== activePointer) return
  event.preventDefault()
  const stroke = strokes[strokes.length - 1]
  if (!stroke) return
  const events = event.getCoalescedEvents?.() ?? [event]
  for (const item of events.length ? events : [event]) stroke.points.push(point(item))
  redraw()
}

function end(event?: PointerEvent) {
  if (event && event.pointerId !== activePointer) return
  const pointer = activePointer
  activePointer = null
  if (pointer !== null && canvas.value?.hasPointerCapture(pointer)) canvas.value.releasePointerCapture(pointer)
}

function undo() {
  if (locked.value) return
  end()
  strokes.pop()
  changed()
  redraw()
}

function clearInk() {
  if (locked.value || !strokes.length || !window.confirm('清空全部笔迹？照片会保留。')) return
  end()
  strokes = []
  changed()
  redraw()
}

function blank() {
  if (locked.value) return
  if ((photo || strokes.length) && !window.confirm('换成空白手写板？当前照片和笔迹会清除。')) return
  end()
  photo = null
  photoName.value = ''
  strokes = []
  logicalHeight.value = 1100
  changed()
  void nextTick(resize)
}

async function chooseImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || locked.value) return
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    emit('error', '请选择 JPG、PNG 或 WebP 图片。')
    return
  }
  if (file.size > 15 * 1024 * 1024) {
    emit('error', '图片超过 15 MB，请换一张较小的照片。')
    return
  }
  if ((photo || strokes.length) && !window.confirm('使用新照片？当前照片和笔迹会被替换。')) return
  loading.value = true
  const sequence = ++imageSequence
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    if (!mounted || sequence !== imageSequence) return
    if (!image.naturalWidth || !image.naturalHeight || image.naturalWidth * image.naturalHeight > 40_000_000) {
      throw new Error('图片尺寸过大或无法读取，请选择较小的照片。')
    }
    end()
    photo = image
    photoName.value = file.name
    strokes = []
    logicalHeight.value = Math.round(Math.max(650, Math.min(1450, logicalWidth * image.naturalHeight / image.naturalWidth)))
    changed()
    await nextTick()
    resize()
  } catch (cause) {
    if (mounted) emit('error', cause instanceof Error && cause.message.startsWith('图片尺寸') ? cause.message : '这张照片无法打开，请换一张 JPG、PNG 或 WebP 图片。')
  } finally {
    URL.revokeObjectURL(url)
    if (mounted && sequence === imageSequence) loading.value = false
  }
}

async function exportPng(): Promise<Blob> {
  end()
  if (loading.value || (!photo && !strokes.length)) throw new Error('请先手写答案，或选择一张作答照片。')
  const output = document.createElement('canvas')
  output.width = 1600
  output.height = Math.round(logicalHeight.value * 1.6)
  render(output)
  const blob = await new Promise<Blob>((resolve, reject) => output.toBlob((value) => value ? resolve(value) : reject(new Error('答案图片生成失败，请重试。')), 'image/png'))
  if (blob.size > 8 * 1024 * 1024) throw new Error('合成后的图片超过 8 MB，请选择背景更简单的照片后重试。')
  return blob
}

defineExpose({ exportPng })

onMounted(() => {
  observer = new ResizeObserver(resize)
  if (canvas.value) observer.observe(canvas.value)
  window.addEventListener('resize', resize)
  resize()
})

onBeforeUnmount(() => {
  mounted = false
  imageSequence++
  observer?.disconnect()
  window.removeEventListener('resize', resize)
})
</script>

<template>
  <div class="min-w-0">
    <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" hidden :disabled="locked" @change="chooseImage" />
    <input ref="cameraInput" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden :disabled="locked" @change="chooseImage" />
    <div class="mb-4 flex flex-wrap gap-2">
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="cameraInput?.click()"><Camera class="size-4" aria-hidden="true" />拍照</button>
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="fileInput?.click()"><ImagePlus class="size-4" aria-hidden="true" />相册选图</button>
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="blank"><PenLine class="size-4" aria-hidden="true" />空白手写</button>
    </div>
    <div class="rounded-xl border border-line bg-paper p-2 sm:p-3">
      <div class="mb-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs leading-6 text-ink-soft">
        <p class="min-w-0 break-all">{{ loading ? '正在打开照片…' : photoName ? `照片：${photoName}` : '手写板' }}</p>
        <span>仅画板区域锁定滚动</span>
      </div>
      <canvas
        ref="canvas"
        class="solution-canvas block w-full rounded-lg"
        :style="{ aspectRatio: `${logicalWidth} / ${logicalHeight}` }"
        :aria-disabled="locked"
        aria-label="答案手写板，可用鼠标、触屏或手写笔书写，也可通过上方按钮上传作答照片"
        aria-describedby="solution-canvas-help"
        @pointerdown="start"
        @pointermove="move"
        @pointerup="end"
        @pointercancel="end"
        @lostpointercapture="end"
      >请使用上方的拍照或相册按钮上传作答图片。</canvas>
      <p id="solution-canvas-help" class="mt-2 text-xs leading-6 text-ink-soft">在空白处写解题步骤，也能直接在照片上补写。上下滑动页面请从画板外操作。</p>
    </div>
    <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <fieldset class="flex items-center gap-1" :disabled="locked">
          <legend class="sr-only">笔色</legend>
          <button v-for="item in colors" :key="item.value" type="button" class="pen-choice grid size-11 place-items-center rounded-lg border" :class="color === item.value ? 'border-ink-soft bg-sand/60' : 'border-transparent'" :aria-label="`${item.label}笔`" :aria-pressed="color === item.value" @click="color = item.value">
            <span class="size-4 rounded-full" :style="{ backgroundColor: item.value }" aria-hidden="true" />
          </button>
        </fieldset>
        <label class="flex min-h-11 items-center gap-2 text-sm text-ink-soft">粗细
          <select v-model="width" class="h-11 rounded-lg border border-line bg-surface px-2 text-base text-ink" :disabled="locked" aria-label="笔画粗细">
            <option v-for="item in widths" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
      </div>
      <div class="flex flex-wrap gap-1">
        <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked || !strokeCount" @click="undo"><Undo2 class="size-4" aria-hidden="true" />撤销</button>
        <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked || !strokeCount" @click="clearInk"><Trash2 class="size-4" aria-hidden="true" />清空笔迹</button>
      </div>
    </div>
    <p v-if="photoName" class="mt-2 flex items-start gap-1.5 text-xs leading-6 text-ink-soft"><RotateCcw class="mt-1 size-3.5 shrink-0" aria-hidden="true" />撤销、清空只影响笔迹；选择“空白手写”可移除照片。</p>
  </div>
</template>

<style scoped>
.solution-canvas {
  background: #fff;
  cursor: crosshair;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}
.solution-canvas[aria-disabled='true'] { cursor: wait; }
.pen-choice { transition: background-color var(--dur-fast) var(--ease-out); }
.pen-choice:focus-visible { outline: 2px solid rgb(var(--c-focus)); outline-offset: 2px; }
</style>
