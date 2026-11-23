<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef } from 'vue'
import { Camera, ImagePlus, PenLine, RotateCcw } from 'lucide-vue-next'
import InkCanvas from '@/components/ink/InkCanvas.vue'
import type { InkDocument } from '@/lib/ink'

const props = withDefaults(defineProps<{ disabled?: boolean }>(), { disabled: false })
const emit = defineEmits<{ change: [hasContent: boolean]; error: [message: string] }>()
const ink = ref<InstanceType<typeof InkCanvas> | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const cameraInput = ref<HTMLInputElement | null>(null)
const photoName = ref('')
const loading = ref(false)
const inkCount = ref(0)
const logicalHeight = ref(1100)
const photo = shallowRef<HTMLImageElement | null>(null)
let imageSequence = 0
let mounted = true
const locked = computed(() => props.disabled || loading.value)

function changed() {
  emit('change', photo.value !== null || inkCount.value > 0)
}

function onInkChange(document: InkDocument) {
  inkCount.value = document.items.length
  changed()
}

function blank() {
  if (locked.value) return
  if ((photo.value || inkCount.value) && !window.confirm('换成空白手写板？当前照片、笔迹和图形会清除。')) return
  photo.value = null
  photoName.value = ''
  logicalHeight.value = 1100
  ink.value?.reset(1000, 1100)
  inkCount.value = 0
  changed()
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
  if ((photo.value || inkCount.value) && !window.confirm('使用新照片？当前照片和笔记会被替换。')) return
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
    photo.value = image
    photoName.value = file.name
    logicalHeight.value = Math.round(Math.max(650, Math.min(1450, 1000 * image.naturalHeight / image.naturalWidth)))
    await nextTick()
    ink.value?.reset(1000, logicalHeight.value)
    inkCount.value = 0
    changed()
  } catch (cause) {
    if (mounted) emit('error', cause instanceof Error && cause.message.startsWith('图片尺寸') ? cause.message : '这张照片无法打开，请换一张 JPG、PNG 或 WebP 图片。')
  } finally {
    URL.revokeObjectURL(url)
    if (mounted && sequence === imageSequence) loading.value = false
  }
}

async function exportPng(): Promise<Blob> {
  if (loading.value || (!photo.value && !inkCount.value)) throw new Error('请先手写答案，或选择一张作答照片。')
  const blob = await ink.value!.exportPng(1.6)
  if (blob.size > 8 * 1024 * 1024) throw new Error('合成后的图片超过 8 MB，请选择背景更简单的照片后重试。')
  return blob
}

defineExpose({ exportPng })
onBeforeUnmount(() => { mounted = false; imageSequence++ })
</script>

<template>
  <div class="min-w-0">
    <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" hidden :disabled="locked" @change="chooseImage" />
    <input ref="cameraInput" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden :disabled="locked" @change="chooseImage" />
    <div class="mb-3 flex flex-wrap gap-2">
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="cameraInput?.click()"><Camera class="size-4" aria-hidden="true" />拍照</button>
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="fileInput?.click()"><ImagePlus class="size-4" aria-hidden="true" />相册选图</button>
      <button type="button" class="btn-ghost min-h-11 px-3" :disabled="locked" @click="blank"><PenLine class="size-4" aria-hidden="true" />空白手写</button>
    </div>
    <div class="mb-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs leading-6 text-ink-soft">
      <p class="min-w-0 break-all">{{ loading ? '正在打开照片…' : photoName ? `照片：${photoName}` : '手写笔记' }}</p>
      <span>照片与笔记分层合成</span>
    </div>
    <InkCanvas ref="ink" :disabled="locked" :photo="photo" :document-height="logicalHeight" label="数学解答手写板，支持压感、图形、坐标系和照片叠写" @change="onInkChange" @error="emit('error', $event)" />
    <p v-if="photoName" class="mt-2 flex items-start gap-1.5 text-xs leading-6 text-ink-soft"><RotateCcw class="mt-1 size-3.5 shrink-0" aria-hidden="true" />撤销、重做、橡皮和清空只处理笔记；选择“空白手写”可移除照片。</p>
  </div>
</template>
