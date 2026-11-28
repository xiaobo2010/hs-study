<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { Cpu, ImagePlus, X } from 'lucide-vue-next'

const props = withDefaults(defineProps<{
  src?: string | null
  name?: string
  size?: 'xs' | 'sm' | 'md' | 'lg'
  editable?: boolean
  disabled?: boolean
}>(), {
  src: null,
  name: '模型',
  size: 'md',
  editable: false,
  disabled: false,
})

const emit = defineEmits<{ 'update:src': [value: string | null] }>()

const MAX_BYTES = 128 * 1024
const ACCEPT = 'image/png,image/jpeg,image/webp'
const ACCEPT_MIME = new Set(['image/png', 'image/jpeg', 'image/webp'])

const tileClass: Record<string, string> = {
  xs: 'size-5 rounded-md',
  sm: 'size-8 rounded-lg',
  md: 'size-10 rounded-xl',
  lg: 'size-16 rounded-xl',
}

const iconClass: Record<string, string> = {
  xs: 'size-3',
  sm: 'size-4',
  md: 'size-5',
  lg: 'size-7',
}

const inputRef = ref<HTMLInputElement | null>(null)
const failed = ref(false)
const error = ref('')
let generation = 0

watch(() => props.src, () => {
  generation += 1
  failed.value = false
})

onBeforeUnmount(() => {
  generation += 1
})

function pick() {
  if (props.disabled) return
  inputRef.value?.click()
}

function remove() {
  if (props.disabled) return
  error.value = ''
  emit('update:src', null)
}

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(new Error('read'))
    reader.readAsDataURL(file)
  })
}

function decodeImage(dataUrl: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve()
    image.onerror = () => reject(new Error('decode'))
    image.src = dataUrl
  })
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || props.disabled) return
  const token = ++generation
  error.value = ''
  const mime = (file.type || '').split(';')[0].trim().toLowerCase()
  if (!ACCEPT_MIME.has(mime)) {
    error.value = 'Logo 仅支持 PNG / JPEG / WebP 图片。'
    return
  }
  if (file.size >= MAX_BYTES) {
    error.value = 'Logo 需小于 128KB，请压缩或裁剪后再选。'
    return
  }
  try {
    const dataUrl = await readFile(file)
    if (token !== generation) return
    await decodeImage(dataUrl)
    if (token !== generation) return
    emit('update:src', dataUrl)
  } catch {
    if (token !== generation) return
    error.value = '这张图片无法解析，请换一张。'
  }
}
</script>

<template>
  <span :class="editable ? 'flex min-w-0 items-start gap-3' : ''">
    <span
      class="grid shrink-0 place-items-center overflow-hidden border border-line bg-ink/[0.05]"
      :class="tileClass[size]"
    >
      <img
        v-if="src && !failed"
        :src="src"
        :alt="`${name} Logo`"
        class="size-full object-cover"
        @error="failed = true"
      >
      <Cpu v-else class="text-ink-faint" :class="iconClass[size]" aria-hidden="true" />
    </span>
    <span v-if="editable" class="flex min-w-0 flex-col items-start gap-1.5">
      <span class="flex flex-wrap gap-2">
        <button type="button" class="btn-soft h-9 px-3 text-xs" :disabled="disabled" @click="pick">
          <ImagePlus class="size-4" aria-hidden="true" />{{ src ? '更换 Logo' : '添加 Logo' }}
        </button>
        <button v-if="src" type="button" class="btn-ghost h-9 px-3 text-xs" :disabled="disabled" @click="remove">
          <X class="size-4" aria-hidden="true" />移除
        </button>
      </span>
      <span v-if="error" class="text-2xs leading-5 text-danger" role="alert">{{ error }}</span>
      <span v-else class="text-2xs leading-5 text-ink-faint">PNG / JPEG / WebP 小图，小于 128KB；加载失败会回退默认图标。</span>
      <input ref="inputRef" type="file" class="hidden" :accept="ACCEPT" :disabled="disabled" @change="onFileChange">
    </span>
  </span>
</template>
