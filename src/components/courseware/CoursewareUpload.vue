<script setup lang="ts">
import { computed, ref } from 'vue'
import { FileCode2, FileUp, LoaderCircle, ShieldCheck } from 'lucide-vue-next'
import { fetchStorage } from '@/api/account'
import { uploadCourseware, type CoursewareMeta } from '@/api/courseware'
import { useMock } from '@/lib/mode'
import { describeUploadError, oversizeMessage } from './uploadErrors'

export interface CoursewarePagePreview { number: number; title: string; text: string; html: string; readingHtml?: string; fontFamilies?: string[]; headings?: Array<{ level: number; text: string }> }
export interface CoursewareLocalPreview { id: string; title: string; sourceType: 'html'; pages: CoursewarePagePreview[]; createdAt: string }

const emit = defineEmits<{ preview: [document: CoursewareLocalPreview]; uploaded: [courseware: CoursewareMeta]; notice: [message: string] }>()
const input = ref<HTMLInputElement | null>(null)
const dragover = ref(false)
const reading = ref(false)
const fileName = ref('')
const error = ref('')
const accepted = '.html,.htm,.ppt,.pptx,text/html,application/vnd.ms-powerpoint,application/vnd.openxmlformats-officedocument.presentationml.presentation'
const helpId = 'courseware-upload-help'
const canSubmit = computed(() => !reading.value)

function cleanHtml(document: Document) {
  document.querySelectorAll('script,iframe,object,embed,link,meta,base,form,input,button,select,textarea,video,audio,source,svg,math').forEach((node) => node.remove())
  document.querySelectorAll('*').forEach((element) => {
    for (const attribute of [...element.attributes]) {
      const name = attribute.name.toLowerCase()
      const value = attribute.value.trim().toLowerCase()
      if (name.startsWith('on') || ['href', 'srcset', 'formaction', 'target'].includes(name)) element.removeAttribute(attribute.name)
      else if (name === 'src' && !/^data:image\/(?:png|jpe?g|gif|webp);base64,/.test(value)) element.removeAttribute(attribute.name)
      else if (name === 'style' && /(?:url\s*\(|expression\s*\(|javascript:|@import)/i.test(attribute.value)) element.removeAttribute(attribute.name)
    }
  })
  return document.body.innerHTML
}

function pageTitle(element: Element | Document, index: number) {
  const root = element instanceof Document ? element.body : element
  return root.querySelector('h1,h2,h3')?.textContent?.trim() || `第 ${index + 1} 页`
}

async function parseHtml(file: File) {
  const text = await file.text()
  const parsed = new DOMParser().parseFromString(text, 'text/html')
  const sections = [...parsed.querySelectorAll('body > section[data-page],body > section.slide,body > .slide')]
  const roots: Element[] = sections.length ? sections : [parsed.body]
  const pages = roots.slice(0, 200).map((root, index) => {
    const wrapper = parsed.createElement('div')
    wrapper.innerHTML = root.innerHTML
    const standalone = new DOMParser().parseFromString(wrapper.innerHTML, 'text/html')
    const html = cleanHtml(standalone)
    return { number: index + 1, title: pageTitle(root, index), text: standalone.body.textContent?.replace(/\s+/g, ' ').trim() ?? '', html }
  }).filter((page) => page.text || page.html)
  if (!pages.length) throw new Error('没有解析到可展示的课件内容。')
  return pages
}

async function handle(file?: File) {
  if (!file || reading.value) return
  error.value = ''
  fileName.value = file.name
  const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (!['html', 'htm', 'ppt', 'pptx'].includes(extension)) {
    error.value = '请选择 HTML、HTM、PPT 或 PPTX 文件。'
    return
  }
  if (!useMock) {
    reading.value = true
    let maxUploadMb: number | null = null
    try {
      try {
        const storage = await fetchStorage()
        const raw = (storage as { maxUploadMb?: unknown }).maxUploadMb
        if (typeof raw === 'number' && Number.isFinite(raw) && raw > 0) maxUploadMb = raw
      } catch {
        maxUploadMb = null
      }
      if (maxUploadMb && file.size > maxUploadMb * 1024 * 1024) {
        error.value = oversizeMessage(file.size, maxUploadMb)
        return
      }
      const result = await uploadCourseware(file, file.name.replace(/\.[^.]+$/, ''))
      emit('uploaded', result.courseware)
      emit('notice', `「${result.courseware.title}」已保存到个人空间，共 ${result.courseware.pageCount} 页。`)
    } catch (cause) {
      error.value = describeUploadError(cause, maxUploadMb)
    } finally {
      reading.value = false
    }
    return
  }
  if (['ppt', 'pptx'].includes(extension)) {
    error.value = '演示模式不转码 PPT；正式模式会上传转码，不调用 AI 生成。'
    return
  }
  if (file.size > 5 * 1024 * 1024) {
    error.value = '本机预览的 HTML 文件不能超过 5 MB。'
    return
  }
  reading.value = true
  try {
    const pages = await parseHtml(file)
    const document: CoursewareLocalPreview = {
      id: `local-course-${Date.now().toString(36)}`,
      title: file.name.replace(/\.(?:html?|HTML?)$/, '') || '未命名课件',
      sourceType: 'html',
      pages,
      createdAt: new Date().toISOString(),
    }
    emit('preview', document)
    emit('notice', `已在本机解析出 ${pages.length} 页，尚未上传到个人空间。`)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'HTML 解析失败，请检查文件后重试。'
  } finally {
    reading.value = false
  }
}

function choose(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  void handle(file)
}

function drop(event: DragEvent) {
  dragover.value = false
  void handle(event.dataTransfer?.files[0])
}
</script>

<template>
  <section class="card p-4 sm:p-5" aria-labelledby="courseware-upload-title" data-od-id="courseware-upload">
    <div class="flex items-start gap-3">
      <span class="grid size-10 shrink-0 place-items-center rounded-xl bg-brand/[0.07] text-brand"><FileUp class="size-5" aria-hidden="true" /></span>
      <div><h2 id="courseware-upload-title" class="font-display text-xl font-medium text-ink">导入一份课件</h2><p class="mt-1 text-sm leading-7 text-ink-soft">HTML 可先在本机预览；PPT / PPTX 上传后只转成 HTML，不用 AI 生成内容。</p></div>
    </div>
    <input ref="input" type="file" class="sr-only" :accept="accepted" @change="choose" />
    <button
      type="button"
      class="mt-4 flex min-h-36 w-full flex-col items-center justify-center rounded-xl border border-dashed border-line bg-paper px-4 py-6 text-center transition-colors hover:border-brand/40 hover:bg-brand/[0.03] focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand"
      :class="dragover ? 'border-brand bg-brand/[0.05]' : ''"
      :disabled="!canSubmit"
      :aria-describedby="helpId"
      @click="input?.click()"
      @dragenter.prevent="dragover = true"
      @dragover.prevent="dragover = true"
      @dragleave.prevent="dragover = false"
      @drop.prevent="drop"
    >
      <LoaderCircle v-if="reading" class="size-6 animate-spin text-brand" aria-hidden="true" />
      <FileCode2 v-else class="size-6 text-ink-soft" aria-hidden="true" />
      <span class="mt-2 text-sm font-medium text-ink">{{ reading ? (useMock ? '正在解析 HTML…' : '正在上传并解析…') : '选择或拖入课件文件' }}</span>
      <span class="mt-1 text-xs text-ink-faint">{{ fileName || 'HTML / PPT / PPTX' }}</span>
    </button>
    <p :id="helpId" class="mt-3 flex items-start gap-2 text-xs leading-6 text-ink-soft"><ShieldCheck class="mt-1 size-4 shrink-0" aria-hidden="true" />本机预览会移除脚本、表单、外链和嵌入内容。</p>
    <p v-if="error" class="mt-3 rounded-xl border border-danger/30 bg-danger/[0.04] px-3 py-2 text-sm leading-6 text-danger" role="alert">{{ error }}</p>
  </section>
</template>
