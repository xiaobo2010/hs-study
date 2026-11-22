<script setup lang="ts">
import { computed, inject, nextTick, onBeforeUnmount, onDeactivated, ref, useId, watch } from 'vue'
import { routeLocationKey } from 'vue-router'
import { Camera, ImagePlus, Loader2 } from 'lucide-vue-next'
import { ApiError } from '@/api/client'
import { readStoredOcr, recognizeOcrImage, uploadOcrImage, type OcrAsset } from '@/api/ocr'
import { useMock } from '@/lib/mode'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ recognized: [text: string] }>()

interface QueuedImage {
  id: number
  file: File
  asset?: OcrAsset
  idempotencyKey?: string
  checkedStored?: boolean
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
    ? `${rejected} 张图片无法添加。请选择非空且不超过 8 MB 的 JPG、PNG 或 WebP 图片。`
    : ''
}

function removeImage(id: number) {
  if (props.disabled || activeRun) return
  queue.value = queue.value.filter((item) => item.id !== id)
  if (failure.value?.id === id) failure.value = undefined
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
onBeforeUnmount(reset)
onDeactivated(reset)

function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

function errorText(error: unknown, uploaded: boolean): string {
  if (error instanceof ApiError) {
    if (error.code === 'AI_QUOTA_EXCEEDED') return 'AF 余额不足，补充后可重试。'
    if (error.status === 429) return '请求过于频繁，请稍后重试。'
    if (error.code === 'storage_quota_exceeded') return '图片存储空间不足，释放空间后可重试。'
    if (error.code === 'AI_NO_PROVIDER') return '图片识别服务暂不可用，请稍后重试。'
    if (error.code === 'AI_OCR_IMAGE_TOO_LARGE' || error.status === 413) {
      return '图片超过服务允许的大小，请移除后换一张较小的图片。'
    }
    if (error.code === 'AI_UNSUPPORTED_MEDIA' || error.status === 415) {
      return '图片格式不受支持，请移除后换一张图片。'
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

        text = ''
        if (item.idempotencyKey || (item.asset.ocrStatus === 'done' && !item.checkedStored)) {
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
      } catch (error) {
        if (activeRun !== run) return
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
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
          text: `「${activeFile.value}」未识别到文字。可以重试，或移除后换一张清晰的图片。`,
        }
        return
      }

      queue.value.shift()
      recognized++
      notice.value = `已识别 ${recognized} 张图片，请核对识别文字。`
      emit('recognized', text)
      await nextTick()
    }
  } finally {
    if (activeRun === run) cancelRun()
  }
}
</script>

<template>
  <div class="min-w-0 space-y-2 rounded-xl border border-line bg-sand/30 p-3">
    <div class="flex flex-wrap items-center gap-2">
      <input
        ref="camera"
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
        class="btn-ghost"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="openPicker(picker)"
      >
        <ImagePlus class="h-4 w-4" aria-hidden="true" />
        添加图片<span class="text-xs">（可选）</span>
      </button>
      <button
        type="button"
        class="btn-ghost"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="openPicker(camera)"
      >
        <Camera class="h-4 w-4" aria-hidden="true" />
        拍照
      </button>
      <button
        v-if="queue.length || busy"
        type="button"
        class="btn-soft"
        :disabled="disabled || busy"
        :aria-describedby="hintId"
        @click="recognize"
      >
        <Loader2 v-if="busy" class="h-4 w-4 motion-safe:animate-spin" aria-hidden="true" />
        {{ busy ? '识别中…' : failure ? '重试识别' : '开始识别' }}
      </button>
    </div>
    <p :id="hintId" class="text-xs leading-5 text-ink-soft">
      支持 JPG、PNG、WebP（每张不超过 8 MB），按列表顺序识别。
      {{ useMock ? '演示识别无需上传，也不消耗 AF。' : '点击开始后才上传，识别可能消耗 AF。' }}
    </p>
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
