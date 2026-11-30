<script setup lang="ts">
import { computed, inject, nextTick, onBeforeUnmount, onDeactivated, ref, useId, watch } from 'vue'
import { routeLocationKey } from 'vue-router'
import { Camera, ImagePlus, Loader2 } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { readStoredOcr, recognizeOcrImage, uploadOcrImage, type OcrAsset } from '@/api/ocr'
import { useMock } from '@/lib/mode'
import { appendOcrText } from '@/lib/ocr-text'

const props = defineProps<{ disabled?: boolean; targetKey?: string | number; currentText?: string; maxLength?: number; preserveImage?: boolean }>()
const emit = defineEmits<{ recognized: [text: string]; imageSelected: [file: File] }>()

interface QueuedImage {
  id: number
  file: File
  asset?: OcrAsset
  idempotencyKey?: string
  checkedStored?: boolean
  text?: string
}

const allowedTypes = ['image/jpeg', 'image/png', 'image/webp']
const maxImageBytes = 8 * 1024 * 1024
const hintId = useId()
const route = inject(routeLocationKey, null)
const picker = ref<HTMLInputElement | null>(null)
const camera = ref<HTMLInputElement | null>(null)
const queue = ref<QueuedImage[]>([])
const activeFile = ref('')
const notice = ref('')
const selectionError = ref('')
const failure = ref<{ id: number; text: string }>()
const busy = computed(() => activeFile.value !== '')
let nextId = 0
let activeRun: AbortController | undefined
let selectionVersion = 0
const pickerVersions = new WeakMap<HTMLInputElement, number>()

function openPicker(input: HTMLInputElement | null) {
  if (!input || props.disabled || activeRun) return
  pickerVersions.set(input, selectionVersion)
  input.click()
}

function addImages(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (props.disabled || activeRun || pickerVersions.get(input) !== selectionVersion) return
  if (!files.length) return

  notice.value = ''
  let rejected = 0
  for (const file of files) {
    if (file.size === 0 || file.size > maxImageBytes || !allowedTypes.includes(file.type)) {
      rejected++
      continue
    }
    queue.value.push({ id: ++nextId, file })
  }
  selectionError.value = rejected
    ? `${rejected} 张图片未能添加：仅支持 JPG、PNG、WebP，单张不超过 8 MB。`
    : ''
}

function removeImage(id: number) {
  if (props.disabled || activeRun) return
  queue.value = queue.value.filter((item) => item.id !== id)
  if (failure.value?.id === id) failure.value = undefined
}

function useOriginalImage() {
  if (props.disabled || activeRun || queue.value.length !== 1) return
  const item = queue.value[0]
  emit('imageSelected', item.file)
}

function cancelRun() {
  activeRun?.abort()
  activeRun = undefined
  activeFile.value = ''
}

function reset() {
  selectionVersion++
  cancelRun()
  queue.value = []
  failure.value = undefined
  notice.value = ''
  selectionError.value = ''
}

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) {
      selectionVersion++
      cancelRun()
    }
  },
  { flush: 'sync' },
)
watch(() => route?.fullPath, reset, { flush: 'sync' })
watch(() => props.targetKey, reset, { flush: 'sync' })
onBeforeUnmount(reset)
onDeactivated(reset)

function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

function errorText(error: unknown, uploaded: boolean): string {
  if (error instanceof ApiError) {
    if (error.code === 'idempotency_in_progress' || error.code === 'idempotency_store_unavailable') return error.message
    if (error.code === 'AI_QUOTA_EXCEEDED') return '当前 AI 额度不足，请查看账户用量后再试。'
    if (error.code === 'AI_QUOTA_UNAVAILABLE') return error.message
    if (error.status === 429) return '请求过于频繁，请稍后重试。'
    if (error.code === 'storage_quota_exceeded') return '图片存储空间不足，释放空间后可重试。'
    if (error.code === 'AI_NO_PROVIDER') return '图片识别服务暂不可用，请稍后重试。'
    if (error.code === 'AI_OCR_IMAGE_TOO_LARGE' || error.status === 413) {
      return '图片太大，换一张再试。'
    }
    if (error.code === 'AI_UNSUPPORTED_MEDIA' || error.status === 415) {
      return '格式不支持，换一张图片。'
    }
  }
  return uploaded ? '识别失败，请重试。' : '上传失败，请重试。'
}

async function recognize() {
  if (props.disabled || activeRun || !queue.value.length) return
  const run = new AbortController()
  activeRun = run
  failure.value = undefined
  selectionError.value = ''
  notice.value = ''
  let recognized = 0

  try {
    while (queue.value.length && activeRun === run) {
      const item = queue.value[0]
      activeFile.value = item.file.name || '图片'
      let text: string
      try {
        if (!item.asset) {
          const asset = await uploadOcrImage(item.file, run.signal)
          if (activeRun !== run) return
          item.asset = asset
        }

        text = item.text ?? ''
        if (!text && (item.idempotencyKey || (item.asset.ocrStatus === 'done' && !item.checkedStored))) {
          text = await readStoredOcr(item.asset.id, run.signal)
          if (activeRun !== run) return
          item.checkedStored = true
        }
        if (!text) {
          item.idempotencyKey ??= newIdempotencyKey()
          text = await recognizeOcrImage(item.asset.id, item.idempotencyKey, run.signal)
          if (activeRun !== run) return
          item.idempotencyKey = undefined
        }
        item.text = text
      } catch (error) {
        if (activeRun !== run) return
        if (error instanceof ApiError && error.status >= 400 && error.status < 500 && error.code !== 'idempotency_in_progress') {
          item.idempotencyKey = undefined
          if (error.status === 404) {
            item.asset = undefined
            item.checkedStored = false
          }
        }
        failure.value = { id: item.id, text: `「${activeFile.value}」${errorText(error, !!item.asset)}` }
        return
      }

      if (!text) {
        failure.value = {
          id: item.id,
          text: `「${activeFile.value}」没识别到文字，换一张清晰的图再试。`,
        }
        return
      }

      if (props.maxLength && appendOcrText(props.currentText ?? '', text).length > props.maxLength) {
        failure.value = { id: item.id, text: `追加后超过 ${props.maxLength} 字。精简后重试，识别结果已保留。` }
        return
      }

      queue.value.shift()
      recognized++
      notice.value = `已识别 ${recognized} 张，请校对文字。`
      emit('recognized', text)
      await nextTick()
    }
  } finally {
    if (activeRun === run) cancelRun()
  }
}
</script>

<template>
  <div class="ocr-toolbar min-w-0 space-y-1.5 pt-2" data-od-id="ocr-toolbar">
    <div class="flex flex-wrap items-center gap-2">
      <input
        ref="camera"
        data-ocr-camera
        type="file"
        :accept="allowedTypes.join(',')"
        capture="environment"
        hidden
        :disabled="disabled || busy"
        @change="addImages"
      />
      <input
        ref="picker"
        type="file"
        :accept="allowedTypes.join(',')"
        multiple
        hidden
        :disabled="disabled || busy"
        @change="addImages"
      />
      <button
        type="button"
        class="btn-ghost min-h-11 px-3 text-xs"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="openPicker(camera)"
      >
        <Camera class="h-4 w-4" aria-hidden="true" />
        拍照识别
      </button>
      <button
        type="button"
        class="btn-ghost min-h-11 px-3 text-xs"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="openPicker(picker)"
      >
        <ImagePlus class="h-4 w-4" aria-hidden="true" />
        上传图片
      </button>
      <button
        v-if="queue.length || busy"
        type="button"
        class="btn-soft min-h-11 px-3 text-xs"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="recognize"
      >
        <Loader2 v-if="busy && !$slots.pending" class="h-4 w-4 motion-safe:animate-spin" aria-hidden="true" />
        {{ busy ? '识别中…' : failure ? '重试识别' : '开始识别' }}
      </button>
      <button v-if="busy" type="button" class="btn-ghost min-h-11 px-3 text-xs" @click="cancelRun">取消识别</button>
      <button v-if="preserveImage && queue.length === 1" type="button" class="btn-ghost min-h-11 px-3 text-xs" :disabled="disabled || busy" @click="useOriginalImage">含图形，按原图解题</button>
    </div>
    <p :id="hintId" class="text-xs leading-5 text-ink-soft">
      {{ useMock ? '演示模式不上传，按顺序追加。' : '识别时上传，按顺序追加。' }}
    </p>
    <slot v-if="busy" name="pending" />
    <ol v-if="queue.length" class="list-decimal space-y-1 pl-5 text-sm text-ink">
      <li v-for="item in queue" :key="item.id" class="marker:text-ink-soft">
        <div class="flex min-w-0 items-center justify-between gap-2">
          <span class="break-all">{{ item.file.name || '图片' }}</span>
          <button
            type="button"
            class="btn-ghost h-9 shrink-0 px-2.5 text-xs"
            :disabled="disabled || busy"
            :aria-label="`移除 ${item.file.name || '图片'}`"
            @click="removeImage(item.id)"
          >移除</button>
        </div>
      </li>
    </ol>
    <p v-if="selectionError" role="alert" class="text-xs leading-5 text-danger">{{ selectionError }}</p>
    <p v-if="failure" role="alert" class="break-all text-xs leading-5 text-danger">{{ failure.text }}</p>
    <p role="status" :class="busy || notice ? 'break-all text-xs leading-5 text-ink-soft' : 'sr-only'">
      {{ busy ? `正在处理「${activeFile}」…` : notice }}
    </p>
  </div>
</template>
