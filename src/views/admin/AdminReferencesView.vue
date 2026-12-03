<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { Download, ExternalLink, FileText, Plus, Upload, X } from '@lucide/vue'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import {
  createAdminReference, fetchAdminReference, fetchAdminReferenceFile, fetchAdminReferences,
  reindexAdminReference, reviewAdminReference, updateAdminReference, uploadAdminReferenceFile,
  type AdminReference, type AdminReferenceDetail, type AdminReferenceInput,
} from '@/api/adminReferences'
import { ApiError } from '@/api/client'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'
import { pollJob } from '@/lib/job'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import AdminResourcePager from '@/components/admin/AdminResourcePager.vue'
import { adminResourceError, labelOf, subjects, useAdminResourcePages } from '@/components/admin/adminResourceSupport'
import { formatDateTime } from '@/components/admin/format'
import { pushToast } from '@/components/admin/toast'

const defaultFilters = () => ({ q: '', subject: '', limit: 20 })
const draft = ref(defaultFilters())
type Query = { q?: string; subject?: string; limit: number }
const { rows, query, loading, error, nextCursor, page, apply, reload, next, previous } = useAdminResourcePages(
  (params: Query & { cursor?: string }) => fetchAdminReferences(params), { limit: 20 } as Query,
)
const hasFilters = computed(() => Boolean(query.value.q || query.value.subject))

function applyFilters() {
  void apply({ q: draft.value.q.trim() || undefined, subject: draft.value.subject || undefined, limit: draft.value.limit })
}

function clearFilters() {
  draft.value = { ...defaultFilters(), limit: query.value.limit }
  applyFilters()
}

function message(cause: unknown, fallback: string) {
  if (cause instanceof ApiError && cause.status === 409) return '资料已被其他操作更新。请加载最新版本，核对后再提交。'
  return adminResourceError(cause, fallback)
}

function reviewState(item: AdminReference) {
  if (item.reviewStatus === 'removed' || item.status !== 'active') return { label: '已移除', tone: 'danger' } as const
  if (item.reviewStatus === 'retained') return { label: '已保留', tone: 'success' } as const
  return { label: '默认可用 · 待复核', tone: 'warn' } as const
}

function bytes(size: number | null) {
  if (size === null) return ''
  return size < 1024 * 1024 ? `${Math.max(1, Math.round(size / 1024))} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`
}

function indexState(item: AdminReference) {
  if (item.indexStatus === 'ready') return { label: '索引就绪', tone: 'success' } as const
  if (item.indexStatus === 'pending') return { label: '索引构建中', tone: 'warn' } as const
  if (item.indexStatus === 'failed') return { label: '索引失败', tone: 'danger' } as const
  return { label: '待重建索引', tone: 'neutral' } as const
}

function sourceHref(value: string | null) {
  if (!value) return undefined
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : undefined
  } catch {
    return undefined
  }
}

const editorOpen = ref(false)
const editorId = ref<number | null>(null)
const detail = shallowRef<AdminReferenceDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const actionError = ref('')
const conflicted = ref(false)
const saving = ref(false)
const uploading = ref(false)
const reviewing = ref<'retain' | 'remove' | null>(null)
const indexing = ref(false)
const indexActionError = ref('')
let indexController: AbortController | null = null
const busy = computed(() => saving.value || uploading.value || reviewing.value !== null || indexing.value)
const blankForm = (): AdminReferenceInput => ({ title: '', subject: 'chinese', sourceUrl: '', content: '' })
const form = ref(blankForm())
const reviewNote = ref('')
const selectedFile = shallowRef<File | null>(null)
const uploadInput = ref<HTMLInputElement | null>(null)
const changed = computed(() => {
  const saved = detail.value
  return !saved || Object.entries(form.value).some(([key, value]) => value !== (saved[key as keyof AdminReferenceInput] ?? ''))
})
let detailSequence = 0

function setDetail(item: AdminReferenceDetail) {
  detail.value = item
  editorId.value = item.id
  form.value = { title: item.title, subject: item.subject, sourceUrl: item.sourceUrl || '', content: item.content }
  reviewNote.value = item.reviewNote || ''
}

async function openEditor(id: number | null = null) {
  if (busy.value) return
  const sequence = ++detailSequence
  editorId.value = id
  editorOpen.value = true
  detail.value = null
  detailError.value = ''
  actionError.value = ''
  conflicted.value = false
  selectedFile.value = null
  indexActionError.value = ''
  form.value = blankForm()
  reviewNote.value = ''
  detailLoading.value = id !== null
  if (id === null) return
  try {
    const item = await fetchAdminReference(id)
    if (sequence === detailSequence) setDetail(item)
  } catch (cause) {
    if (sequence === detailSequence) detailError.value = message(cause, '资料详情加载失败，请重试。')
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}

function closeEditor() {
  if (busy.value && !indexing.value) return
  cancelIndexWait()
  ++detailSequence
  editorOpen.value = false
  detailLoading.value = false
  selectedFile.value = null
}

function cancelIndexWait() {
  indexController?.abort()
  indexController = null
  indexing.value = false
}

async function rebuildIndex() {
  const current = detail.value
  if (!current || busy.value || changed.value || conflicted.value) return
  const controller = new AbortController()
  indexController = controller
  indexing.value = true
  indexActionError.value = ''
  actionError.value = ''
  try {
    const job = await reindexAdminReference(current.id, current.version, controller.signal)
    if (controller.signal.aborted) return
    detail.value = { ...current, indexStatus: 'pending', indexError: null }
    void reload()
    await pollJob(job.jobId, { signal: controller.signal })
    if (controller.signal.aborted) return
    const latest = await fetchAdminReference(current.id)
    if (controller.signal.aborted) return
    setDetail(latest)
    if (latest.indexStatus === 'ready') pushToast('检索索引已重建。')
    else indexActionError.value = latest.indexError || '任务已结束，索引尚未就绪，请刷新状态或重试。'
    void reload()
  } catch (cause) {
    if (controller.signal.aborted) return
    indexActionError.value = message(cause, '索引重建失败，请重试。')
    if (cause instanceof ApiError && cause.status === 409) conflicted.value = true
    const latest = await fetchAdminReference(current.id).catch(() => null)
    if (!controller.signal.aborted && latest) setDetail(latest)
    if (!controller.signal.aborted) void reload()
  } finally {
    if (indexController === controller) {
      indexing.value = false
      indexController = null
    }
  }
}

function failAction(cause: unknown, fallback: string) {
  actionError.value = message(cause, fallback)
  conflicted.value = cause instanceof ApiError && cause.status === 409
}

async function save() {
  if (busy.value || conflicted.value) return
  const input = { ...form.value, title: form.value.title.trim(), sourceUrl: form.value.sourceUrl.trim(), content: form.value.content.trim() }
  if (!input.title || !input.content) {
    actionError.value = '请填写标题和资料正文。'
    return
  }
  if (input.sourceUrl && !sourceHref(input.sourceUrl)) {
    actionError.value = '来源链接须为有效的 http 或 https 地址。'
    return
  }
  const current = detail.value
  saving.value = true
  actionError.value = ''
  try {
    const patch = current ? Object.fromEntries(Object.entries(input).filter(([key, value]) => value !== (current[key as keyof AdminReferenceInput] ?? ''))) : input
    if (current && !Object.keys(patch).length) {
      pushToast('内容没有变化，无需保存。')
      return
    }
    const item = current
      ? await updateAdminReference(current.id, { ...patch, expectedVersion: current.version })
      : await createAdminReference(input)
    setDetail(item)
    pushToast(current ? '资料已保存；正文变化后请重建检索索引。' : '资料已创建，请重建检索索引，也可附上 PDF 原件。')
    void reload()
  } catch (cause) {
    failAction(cause, '资料保存失败，请重试。')
  } finally {
    saving.value = false
  }
}

function chooseFile(event: Event) {
  actionError.value = ''
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  selectedFile.value = null
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.pdf') || (file.type && file.type !== 'application/pdf')) {
    actionError.value = '请选择 PDF 格式的文件。'
    input.value = ''
    return
  }
  if (!file.size || file.size > 20 * 1024 * 1024) {
    actionError.value = 'PDF 文件须大于 0 字节且不超过 20 MB。'
    input.value = ''
    return
  }
  selectedFile.value = file
}

async function upload() {
  const current = detail.value
  const file = selectedFile.value
  if (!current || !file || busy.value || changed.value || conflicted.value) return
  uploading.value = true
  actionError.value = ''
  try {
    setDetail(await uploadAdminReferenceFile(current.id, file, current.version))
    selectedFile.value = null
    if (uploadInput.value) uploadInput.value.value = ''
    pushToast('PDF 已上传，资料待重新复核。')
    void reload()
  } catch (cause) {
    failAction(cause, 'PDF 上传失败，请重试。')
  } finally {
    uploading.value = false
  }
}

async function review(decision: 'retain' | 'remove') {
  const current = detail.value
  if (!current || busy.value || changed.value || conflicted.value) return
  reviewing.value = decision
  actionError.value = ''
  try {
    setDetail(await reviewAdminReference(current.id, { decision, note: reviewNote.value.trim() || undefined, expectedVersion: current.version }))
    pushToast(decision === 'retain' ? '已保留，资料继续可用。' : '已移除，原记录与附件仍保留供追溯。')
    void reload()
  } catch (cause) {
    failAction(cause, '资料复核失败，请重试。')
  } finally {
    reviewing.value = null
  }
}

const previewDialog = ref<HTMLDialogElement | null>(null)
const previewItem = shallowRef<AdminReference | null>(null)
const previewUrl = ref('')
const previewLoading = ref(false)
const previewError = ref('')
const downloadingId = ref<number | null>(null)
const fileError = ref('')
let previewSequence = 0

function clearPreview() {
  ++previewSequence
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
  previewItem.value = null
  previewLoading.value = false
}

function closePreview() {
  previewDialog.value?.close()
  clearPreview()
}

async function preview(item: AdminReference) {
  clearPreview()
  const sequence = previewSequence
  previewItem.value = item
  previewLoading.value = true
  previewError.value = ''
  fileError.value = ''
  await nextTick()
  if (!previewDialog.value?.open) previewDialog.value?.showModal()
  try {
    const blob = await fetchAdminReferenceFile(item.id)
    if (sequence === previewSequence) previewUrl.value = URL.createObjectURL(blob)
  } catch (cause) {
    if (sequence === previewSequence) previewError.value = message(cause, 'PDF 预览加载失败，请重试或下载文件。')
  } finally {
    if (sequence === previewSequence) previewLoading.value = false
  }
}

async function download(item: AdminReference) {
  if (downloadingId.value !== null) return
  downloadingId.value = item.id
  fileError.value = ''
  try {
    const blob = await fetchAdminReferenceFile(item.id, true)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = item.fileName || `reference-${item.id}.pdf`
    document.body.append(anchor)
    try {
      anchor.click()
    } finally {
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
    pushToast('PDF 已生成下载，请在浏览器下载列表中查看。')
  } catch (cause) {
    fileError.value = message(cause, 'PDF 下载失败，请重试。')
  } finally {
    downloadingId.value = null
  }
}

onMounted(applyFilters)
onBeforeUnmount(() => {
  cancelIndexWait()
  ++detailSequence
  clearPreview()
})
</script>

<template>
  <div class="min-w-0">
    <PageHeader eyebrow="运营台" title="共享资料" desc="管理供学习检索使用的参考资料与 PDF。新资料默认可用，复核后可保留或移除。" compact />

    <section class="card min-w-0" aria-labelledby="references-title">
      <div class="flex flex-wrap items-center justify-between gap-3 px-4 py-5 md:px-5">
        <div>
          <h2 id="references-title" class="font-display text-xl font-medium text-ink">资料目录</h2>
          <p class="mt-1 text-xs leading-5 text-ink-faint">AI 检索使用资料正文，PDF 仅作预览原件。正文修改后须重建索引。</p>
        </div>
        <button type="button" class="btn-brand min-h-11" @click="openEditor()"><Plus class="h-4 w-4" aria-hidden="true" />新建资料</button>
      </div>

      <form class="space-y-3 border-y border-line bg-paper px-4 py-4 md:px-5" @submit.prevent="applyFilters">
        <div class="grid min-w-0 grid-cols-2 gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
          <label class="col-span-2 min-w-0 lg:col-span-1"><span class="label">搜索</span><input v-model="draft.q" class="input" type="search" maxlength="200" placeholder="搜索标题、正文或资料源键" /></label>
          <label class="min-w-0"><span class="label">学科</span><select v-model="draft.subject" class="input"><option value="">全部学科</option><option v-for="(name, key) in subjects" :key="key" :value="key">{{ name }}</option></select></label>
          <label class="min-w-0"><span class="label">每页条数</span><select v-model.number="draft.limit" class="input"><option :value="10">10 条</option><option :value="20">20 条</option><option :value="50">50 条</option><option :value="100">100 条</option></select></label>
        </div>
        <div class="flex flex-wrap gap-2"><button type="submit" class="btn-ink min-h-11">应用筛选</button><button type="button" class="btn-ghost min-h-11" @click="clearFilters">清除筛选</button></div>
      </form>

      <p v-if="fileError && !previewItem" class="px-4 pt-4 text-sm text-danger md:px-5" role="alert">{{ fileError }}</p>
      <Transition name="study-load" mode="out-in">
      <div v-if="loading" class="px-4 py-6 md:px-5"><Skeleton :lines="5" role="status" aria-label="正在加载共享资料" /></div>
      <ErrorState v-else-if="error" title="无法加载共享资料" :desc="message(error, '资料列表加载失败，请重试。')" @retry="reload" />
      <EmptyState v-else-if="!rows.length" title="没有找到资料" :desc="hasFilters ? '请调整或清除筛选条件后重试。' : '可新建文本资料，再附上 PDF 原文。'" />
      <FilterResults tag="ul" v-else class="divide-y divide-line" aria-label="共享资料列表">
        <li v-for="item in rows" :key="item.id" class="px-4 py-5 md:px-5">
          <div class="flex min-w-0 flex-col gap-4 sm:flex-row sm:justify-between">
            <div class="min-w-0 flex-1">
              <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
                <span class="text-ink-soft">{{ labelOf(subjects, item.subject) }}</span>
                <span class="text-ink-faint">#{{ item.id }} · v{{ item.version }}</span>
                <StatusChip v-bind="reviewState(item)" dot />
                <StatusChip v-bind="indexState(item)" />
              </div>
              <h3 class="font-display text-lg font-medium leading-7 text-ink"><button type="button" class="break-words text-left underline-offset-4 hover:text-brand hover:underline" :aria-label="`查看并编辑资料：${item.title}`" @click="openEditor(item.id)">{{ item.title }}</button></h3>
              <p class="mt-2 line-clamp-2 whitespace-pre-wrap break-words text-sm leading-6 text-ink-soft">{{ item.contentPreview || '暂无正文预览' }}</p>
              <p v-if="item.hasFile" class="mt-3 flex min-w-0 items-start gap-1.5 text-xs text-ink-soft"><FileText class="h-4 w-4 shrink-0" aria-hidden="true" /><span class="break-all">{{ item.fileName || 'PDF 附件' }}<span class="ml-2 text-ink-faint">{{ bytes(item.fileSize) }}</span></span></p>
              <p class="mt-2 text-xs leading-5 text-ink-faint">更新于 {{ formatDateTime(item.updatedAt) }}</p>
            </div>
            <div class="flex shrink-0 flex-wrap items-start gap-2 sm:max-w-52 sm:justify-end">
              <button type="button" class="btn-ghost min-h-11" @click="openEditor(item.id)">编辑与复核</button>
              <template v-if="item.hasFile">
                <button type="button" class="btn-ghost min-h-11" :aria-label="`预览 PDF：${item.title}`" @click="preview(item)">预览 PDF</button>
                <button type="button" class="btn-ghost min-h-11" :disabled="downloadingId !== null" :aria-label="`下载 PDF：${item.title}`" @click="download(item)"><Download class="h-4 w-4" aria-hidden="true" />{{ downloadingId === item.id ? '下载中…' : '下载' }}</button>
              </template>
            </div>
          </div>
        </li>
      </FilterResults>
      </Transition>
      <AdminResourcePager :page="page" :count="rows.length" :has-next="nextCursor !== null" :loading="loading" :failed="Boolean(error)" @previous="previous" @next="next" />
    </section>

    <AdminDrawer :open="editorOpen" :title="editorId === null ? '新建资料' : '编辑与复核'" :desc="detail ? `资料 #${detail.id} · v${detail.version}` : '先保存文本资料，再上传 PDF 原文'" @close="closeEditor">
      <Skeleton v-if="detailLoading" :lines="6" aria-label="正在加载资料详情" />
      <ErrorState v-else-if="detailError" :desc="detailError" @retry="openEditor(editorId)" />
      <div v-else class="min-w-0 space-y-6" :aria-busy="busy">
        <div v-if="detail" class="flex flex-wrap gap-2"><StatusChip v-bind="reviewState(detail)" dot /><StatusChip v-bind="indexState(detail)" /></div>
        <form class="space-y-4" @submit.prevent="save">
          <fieldset class="min-w-0 space-y-4" :disabled="busy || conflicted">
            <legend class="sr-only">资料文本</legend>
            <label class="block"><span class="label">标题</span><input v-model="form.title" class="input" maxlength="255" required /></label>
            <label class="block"><span class="label">学科</span><select v-model="form.subject" class="input" required><option v-for="(name, key) in subjects" :key="key" :value="key">{{ name }}</option></select></label>
            <label class="block"><span class="label">来源链接（可选）</span><input v-model="form.sourceUrl" class="input" type="url" maxlength="4096" placeholder="https://" /></label>
            <a v-if="sourceHref(form.sourceUrl)" :href="sourceHref(form.sourceUrl)" target="_blank" rel="noopener noreferrer" class="inline-flex min-h-11 items-center gap-1.5 text-sm text-brand underline underline-offset-4">打开来源<ExternalLink class="h-3.5 w-3.5" aria-hidden="true" /></a>
            <label class="block"><span class="label">资料正文</span><textarea v-model="form.content" class="input min-h-48 leading-7" rows="9" maxlength="1000000" required placeholder="输入可检索的参考文本；PDF 附件不会自动代替正文。" /></label>
            <OcrInput :target-key="`${editorId}:${detailSequence}:${editorOpen}`" :disabled="busy || conflicted || detailLoading || !editorOpen" :current-text="form.content" :max-length="1000000" @recognized="form.content = appendOcrText(form.content, $event)" />
            <p class="text-xs leading-5 text-ink-faint">更改正文后会重新进入待复核状态，并须重建检索索引。已移除资料须点击「保留」后才允许检索。</p>
            <button type="submit" class="btn-brand min-h-11 w-full" :disabled="detail !== null && !changed">{{ saving ? '保存中…' : detail ? '保存文本修改' : '创建资料' }}</button>
          </fieldset>
        </form>

        <div v-if="actionError" class="rounded-xl border border-danger/20 bg-danger/[0.04] p-3" role="alert">
          <p class="break-words text-sm leading-6 text-danger">{{ actionError }}</p>
          <button v-if="conflicted" type="button" class="btn-ghost mt-2 min-h-11" @click="openEditor(editorId)">加载最新版本</button>
        </div>

        <template v-if="detail">
          <section class="space-y-3 border-t border-line pt-5" aria-labelledby="reference-index-title">
            <h3 id="reference-index-title" class="font-display text-lg font-medium text-ink">检索索引</h3>
            <p class="text-xs leading-6 text-ink-soft">AI 检索使用上方正文，PDF 仅作预览原件。资料允许使用且索引就绪后，才可参与检索。</p>
            <p v-if="detail.indexStatus === 'unindexed' || !detail.indexStatus" class="text-xs leading-5 text-warn">正文尚未建立索引或已有修改，请重建后使用。</p>
            <p v-if="indexing" class="text-sm text-ink-soft" role="status">正在重建检索索引，请稍候…</p>
            <p v-if="indexActionError || detail.indexError" class="break-words text-sm leading-6 text-danger" role="alert">{{ indexActionError || detail.indexError }}</p>
            <p v-if="changed" class="text-xs leading-5 text-warn">请先保存文本修改，再重建索引。</p>
            <button type="button" class="btn-ink min-h-11" :disabled="busy || changed || conflicted" @click="rebuildIndex">{{ indexing ? '重建中…' : detail.indexStatus === 'failed' || indexActionError ? '重试重建检索索引' : '重建检索索引' }}</button>
            <button v-if="conflicted && indexActionError" type="button" class="btn-ghost min-h-11" @click="openEditor(editorId)">加载最新版本</button>
            <p v-if="indexing" class="text-xs leading-5 text-ink-faint">关闭详情或离开页面会停止等待，后台任务仍会继续；稍后可重新打开查看状态。</p>
          </section>
          <section class="space-y-3 border-t border-line pt-5" aria-labelledby="reference-file-title">
            <h3 id="reference-file-title" class="font-display text-lg font-medium text-ink">PDF 原文</h3>
            <div v-if="detail.hasFile" class="min-w-0 rounded-xl border border-line bg-paper p-3">
              <p class="break-all text-sm leading-6 text-ink">{{ detail.fileName }}<span class="ml-2 text-xs text-ink-faint">{{ bytes(detail.fileSize) }}</span></p>
              <div class="mt-2 flex flex-wrap gap-2"><button type="button" class="btn-ghost min-h-11" @click="preview(detail)">预览 PDF</button><button type="button" class="btn-ghost min-h-11" :disabled="downloadingId !== null" @click="download(detail)"><Download class="h-4 w-4" aria-hidden="true" />{{ downloadingId === detail.id ? '下载中…' : '下载 PDF' }}</button></div>
            </div>
            <label class="block"><span class="label">{{ detail.hasFile ? '替换 PDF 附件' : '上传 PDF 附件' }}</span><input ref="uploadInput" type="file" accept="application/pdf,.pdf" class="block w-full min-w-0 rounded-lg border border-line bg-paper p-2 text-xs text-ink-soft file:mr-2 file:rounded-md file:border-0 file:bg-surface file:px-2 file:py-2 file:text-ink" :disabled="busy || conflicted || changed" @change="chooseFile" /></label>
            <p class="text-xs leading-5 text-ink-faint">仅支持 PDF，最大 20 MB。上传后须重新复核；原附件会被替换。</p>
            <p v-if="selectedFile" class="break-all text-xs text-ink-soft">已选择 {{ selectedFile.name }} · {{ bytes(selectedFile.size) }}</p>
            <button type="button" class="btn-ink min-h-11" :disabled="!selectedFile || busy || conflicted || changed" @click="upload"><Upload class="h-4 w-4" aria-hidden="true" />{{ uploading ? '上传中…' : detail.hasFile ? '确认替换 PDF' : '上传 PDF' }}</button>
            <p v-if="fileError && !previewItem" class="text-sm text-danger" role="alert">{{ fileError }}</p>
          </section>

          <section class="space-y-3 border-t border-line pt-5" aria-labelledby="reference-review-title">
            <h3 id="reference-review-title" class="font-display text-lg font-medium text-ink">资料复核</h3>
            <label class="block"><span class="label">复核备注（可选）</span><textarea v-model="reviewNote" class="input" rows="3" maxlength="4000" :disabled="busy || conflicted" placeholder="移除时建议说明原因，便于后续追溯。" /></label>
            <p v-if="changed" class="text-xs leading-5 text-warn">有未保存的文本修改，请先保存后再上传附件或复核。</p>
            <div class="flex flex-wrap gap-2"><button type="button" class="btn-brand min-h-11 flex-1" :disabled="busy || conflicted || changed" @click="review('retain')">{{ reviewing === 'retain' ? '处理中…' : '保留' }}</button><button type="button" class="btn-ghost min-h-11 flex-1 text-danger" :disabled="busy || conflicted || changed" @click="review('remove')">{{ reviewing === 'remove' ? '处理中…' : '移除' }}</button></div>
            <p class="text-xs leading-5 text-ink-faint">移除后不再用于学生检索。资料记录与附件仍保留，不会物理删除；可再次保留以恢复。</p>
          </section>
          <dl class="grid grid-cols-1 gap-3 border-t border-line pt-5 text-xs text-ink-faint"><div><dt>创建时间</dt><dd class="mt-1 text-ink-soft">{{ formatDateTime(detail.createdAt) }}</dd></div><div><dt>更新时间</dt><dd class="mt-1 text-ink-soft">{{ formatDateTime(detail.updatedAt) }}</dd></div></dl>
        </template>
      </div>
    </AdminDrawer>

    <dialog ref="previewDialog" class="m-auto h-[90dvh] max-h-[90dvh] w-[calc(100%_-_1rem)] max-w-5xl rounded-2xl border border-line bg-surface p-0 text-ink shadow-pop backdrop:bg-ink/35" aria-labelledby="pdf-preview-title" @cancel.prevent="closePreview" @close="!previewDialog?.open && clearPreview()" @keydown.stop>
      <div v-if="previewItem" class="flex h-full min-h-0 min-w-0 flex-col">
        <header class="flex shrink-0 items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div class="min-w-0"><h2 id="pdf-preview-title" class="font-display text-lg font-medium">PDF 预览</h2><p class="mt-1 break-all text-xs text-ink-soft">{{ previewItem.fileName || previewItem.title }}</p></div>
          <button type="button" class="btn-ghost h-11 w-11 shrink-0 !px-0" aria-label="关闭 PDF 预览" @click="closePreview"><X class="h-4 w-4" aria-hidden="true" /></button>
        </header>
        <div class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line bg-paper px-4 py-3"><p class="text-xs leading-5 text-ink-soft">手机或浏览器无法显示时，可下载后查看。</p><button type="button" class="btn-ink min-h-11" :disabled="downloadingId !== null" @click="download(previewItem)"><Download class="h-4 w-4" aria-hidden="true" />{{ downloadingId === previewItem.id ? '下载中…' : '下载 PDF' }}</button></div>
        <p v-if="fileError" class="shrink-0 px-4 pt-3 text-sm text-danger" role="alert">{{ fileError }}</p>
        <div v-if="previewLoading" class="p-5"><Skeleton :lines="5" role="status" aria-label="正在加载 PDF" /></div>
        <div v-else-if="previewError" class="p-5"><p class="text-sm leading-6 text-danger" role="alert">{{ previewError }}</p><button type="button" class="btn-ghost mt-3 min-h-11" @click="preview(previewItem)">重新加载预览</button></div>
        <iframe v-else-if="previewUrl" :src="previewUrl" :title="`PDF 原文：${previewItem.title}`" class="min-h-0 w-full flex-1 border-0 bg-paper" />
      </div>
    </dialog>
  </div>
</template>
