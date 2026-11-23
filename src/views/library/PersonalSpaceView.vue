<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { BookOpenText, Bot, Brain, Calculator, Download, File, FileText, FolderOpen, LineChart, NotebookPen, Pencil, Plus, Search, Trash2 } from 'lucide-vue-next'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import { fetchStorage } from '@/api/account'
import {
  deleteLibraryItem,
  downloadLibraryItem,
  fetchLibrary,
  fetchLibraryItem,
  renameLibraryItem,
  type LibraryItem,
  type LibraryKind,
  type LibraryStorage,
} from '@/api/library'
import { useMock } from '@/lib/mode'

type ViewResource = LibraryItem & {
  localOnly?: boolean
  payload?: Record<string, unknown> | null
  pages?: Array<{ number: number; title: string; text: string }>
  material?: Record<string, unknown>
  work?: Record<string, unknown>
  note?: Record<string, unknown>
  memory?: Record<string, unknown>
  session?: Record<string, unknown>
  asset?: { mime: string }
}

const kindMeta: Record<LibraryKind, { label: string; group: string; icon: typeof File }> = {
  courseware: { label: '课件', group: '学习资料', icon: BookOpenText },
  function_plot: { label: '函数图像', group: '数学探究', icon: LineChart },
  calculation: { label: '计算记录', group: '数学探究', icon: Calculator },
  writing_material: { label: '写作素材', group: '学习内容', icon: NotebookPen },
  writing_work: { label: '习作', group: '学习内容', icon: FileText },
  math_note: { label: '数学笔记', group: '学习内容', icon: NotebookPen },
  memory: { label: '记忆条目', group: '学习内容', icon: Brain },
  asset: { label: '上传文件', group: '学习资料', icon: File },
  coach_session: { label: 'AI 会话', group: '学习内容', icon: Bot },
}
const resources = ref<ViewResource[]>([])
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref('')
const nextCursor = ref<string | null>(null)
const query = ref('')
const group = ref('all')
const selected = ref<ViewResource | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const renameTitle = ref('')
const actionError = ref('')
const actionBusy = ref(false)
const notice = ref('')
const deleteArmed = ref(false)
const storage = ref<LibraryStorage | null>(null)
const groups = ['all', '学习资料', '数学探究', '学习内容']
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return resources.value.filter((resource) => (group.value === 'all' || kindMeta[resource.kind].group === group.value)
    && (!q || `${resource.title} ${resource.summary}`.toLowerCase().includes(q)))
})
const counts = computed(() => ({
  all: resources.value.length,
  courseware: resources.value.filter((item) => item.kind === 'courseware').length,
  math: resources.value.filter((item) => ['function_plot', 'calculation'].includes(item.kind)).length,
}))
const storageView = computed(() => {
  if (!storage.value) return null
  const { usedBytes, limitBytes } = storage.value
  return { used: formatBytes(usedBytes), limit: limitBytes > 0 ? formatBytes(limitBytes) : '不限', percent: limitBytes > 0 ? Math.min(100, Math.round(usedBytes / limitBytes * 100)) : 0 }
})
const selectedPayloadText = computed(() => {
  const item = selected.value
  if (!item) return ''
  const record = item.material ?? item.note ?? item.memory ?? item.session
  const content = record?.content ?? record?.text ?? record?.title
  if (typeof content === 'string') return content
  if (item.kind === 'calculation' && item.payload) return `${String(item.payload.expression ?? '')} = ${String(item.payload.result ?? '')}`
  if (item.kind === 'function_plot' && item.payload && Array.isArray(item.payload.functions)) return item.payload.functions.map(String).join('\n')
  return ''
})

function formatBytes(value: number) {
  if (!Number.isFinite(value) || value <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log(value) / Math.log(1024)))
  return `${Number((value / 1024 ** index).toFixed(index > 1 ? 1 : 0))} ${units[index]}`
}

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '时间未知' : new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' }).format(date)
}

function localMathResources(): ViewResource[] {
  try {
    const raw = localStorage.getItem('stairs-math-lab-resources')
    const parsed = raw ? JSON.parse(raw) : []
    if (!Array.isArray(parsed)) return []
    return parsed.map((item): ViewResource => ({
      id: String(item.id), kind: item.kind === 'function_plot' ? 'function_plot' : 'calculation', title: String(item.title ?? '未命名探究'),
      summary: item.kind === 'function_plot' ? `${item.payload?.state?.functions?.length ?? 0} 个函数 · 可继续编辑` : String(item.payload?.state?.expression ?? '计算记录'),
      status: 'ready', sizeBytes: item.payload?.svg?.length ?? 0, createdAt: item.createdAt, updatedAt: item.updatedAt,
      href: `/math/lab?mode=${item.kind === 'function_plot' ? 'plot' : 'calculator'}&resource=${encodeURIComponent(item.id)}`,
      deletable: true, downloadable: item.kind === 'function_plot', downloadUrl: null, localOnly: true, payload: item.payload,
    }))
  } catch { return [] }
}

function demoResources(): ViewResource[] {
  const now = new Date().toISOString()
  return [
    { id: 'demo-course', kind: 'courseware', title: '函数与变化率 · 演示课件', summary: '3 页 HTML 课件 · 支持选文提问与课堂黑板', status: 'ready', sizeBytes: 0, createdAt: now, updatedAt: now, href: '/courseware/demo-course', deletable: false, downloadable: false, downloadUrl: null },
    { id: 'demo-material', kind: 'writing_material', title: '演示素材 · 循序渐进', summary: '演示写作素材，正式数据由资源聚合接口读取。', status: 'ready', sizeBytes: 0, createdAt: now, updatedAt: now, href: '/chinese/materials', deletable: false, downloadable: false, downloadUrl: null },
    { id: 'demo-session', kind: 'coach_session', title: '演示学习会话', summary: '回到 AI 学习教练查看已有对话。', status: 'ready', sizeBytes: 0, createdAt: now, updatedAt: now, href: '/coach', deletable: false, downloadable: false, downloadUrl: null },
  ]
}

async function load(more = false) {
  if (loadingMore.value) return
  if (more) loadingMore.value = true
  else loading.value = true
  loadError.value = ''
  try {
    if (useMock) {
      resources.value = [...demoResources(), ...localMathResources()]
      nextCursor.value = null
      storage.value = await fetchStorage()
      return
    }
    const page = await fetchLibrary({ cursor: more ? nextCursor.value : null, limit: 50 })
    resources.value = more ? [...resources.value, ...page.items] : page.items
    nextCursor.value = page.nextCursor
    storage.value = page.storage
  } catch (cause) {
    loadError.value = cause instanceof Error ? cause.message : '资源列表暂时无法读取。'
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

async function openResource(resource: ViewResource) {
  selected.value = resource
  renameTitle.value = resource.title
  detailError.value = ''
  actionError.value = ''
  deleteArmed.value = false
  if (useMock || resource.localOnly) return
  detailLoading.value = true
  try {
    selected.value = await fetchLibraryItem(resource.id)
  } catch (cause) {
    detailError.value = cause instanceof Error ? cause.message : '资源详情读取失败。'
  } finally {
    detailLoading.value = false
  }
}

async function saveRename() {
  const resource = selected.value
  const title = renameTitle.value.trim()
  if (!resource || !title || !resource.deletable || actionBusy.value) return
  actionBusy.value = true
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const raw = localStorage.getItem('stairs-math-lab-resources')
      const items = raw ? JSON.parse(raw) : []
      const target = Array.isArray(items) ? items.find((item) => item.id === resource.id) : null
      if (!target) throw new Error('演示资源不存在或已删除。')
      target.title = title
      target.updatedAt = new Date().toISOString()
      localStorage.setItem('stairs-math-lab-resources', JSON.stringify(items))
      Object.assign(resource, { title, updatedAt: target.updatedAt })
    } else {
      const updated = await renameLibraryItem(resource.id, title)
      Object.assign(resource, updated)
    }
    const row = resources.value.find((item) => item.id === resource.id)
    if (row) Object.assign(row, { title: resource.title, updatedAt: resource.updatedAt })
    notice.value = resource.localOnly ? '演示资源已重命名' : '资源已重命名'
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '重命名失败，请重试。'
  } finally { actionBusy.value = false }
}

async function removeSelected() {
  const resource = selected.value
  if (!resource?.deletable || actionBusy.value) return
  if (!deleteArmed.value) { deleteArmed.value = true; return }
  actionBusy.value = true
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const raw = localStorage.getItem('stairs-math-lab-resources')
      const items = raw ? JSON.parse(raw) : []
      localStorage.setItem('stairs-math-lab-resources', JSON.stringify(Array.isArray(items) ? items.filter((item) => item.id !== resource.id) : []))
    } else await deleteLibraryItem(resource.id)
    resources.value = resources.value.filter((item) => item.id !== resource.id)
    selected.value = null
    notice.value = resource.localOnly ? '演示资源已删除' : '资源已删除'
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '删除失败，请重试。'
    deleteArmed.value = false
  } finally { actionBusy.value = false }
}

function downloadBlob(blob: Blob, title: string, extension: string) {
  const url = URL.createObjectURL(blob)
  const anchor = window.document.createElement('a')
  anchor.href = url
  anchor.download = `${title.replace(/[\\/:*?"<>|]/g, '-')}.${extension}`
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function downloadSelected() {
  const resource = selected.value
  if (!resource?.downloadable) return
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const svg = typeof resource.payload?.svg === 'string' ? resource.payload.svg : ''
      if (svg) downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), resource.title, 'svg')
      return
    }
    const blob = await downloadLibraryItem(resource.id, resource.downloadUrl)
    const mime = resource.asset?.mime ?? blob.type
    const extension = resource.kind === 'function_plot' ? 'svg' : ({ 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' } as Record<string, string>)[mime] ?? 'bin'
    downloadBlob(blob, resource.title, extension)
  } catch (cause) { actionError.value = cause instanceof Error ? cause.message : '下载失败。' }
}

onMounted(() => void load())
</script>

<template>
  <div class="mx-auto max-w-[88rem]" data-od-id="personal-space">
    <PageHeader eyebrow="我的 · 个人空间" title="所有积累，都有处可寻" desc="集中管理课件、函数图像、计算记录，以及已有素材、习作、笔记、文件和 AI 会话。" compact />
    <div class="mb-4 flex flex-wrap gap-2"><RouterLink to="/courseware" class="btn-brand min-h-10"><Plus class="size-4" />导入课件</RouterLink><RouterLink to="/math/lab" class="btn-ghost min-h-10"><LineChart class="size-4" />开始数学探究</RouterLink></div>

    <section class="card mb-4 grid gap-4 p-4 sm:grid-cols-3 sm:p-5" aria-label="个人空间概览">
      <div><p class="text-xs text-ink-faint">已加载资源</p><p class="mt-1 font-display text-3xl font-medium tabular-nums text-ink">{{ counts.all }}</p></div>
      <div><p class="text-xs text-ink-faint">内容统计</p><p class="mt-1 text-sm tabular-nums text-ink">课件 {{ counts.courseware }} 项 · 数学探究 {{ counts.math }} 项</p></div>
      <div><div class="flex items-baseline justify-between gap-2"><p class="text-xs text-ink-faint">账户存储</p><RouterLink to="/account/plans" class="text-xs text-ink-soft underline underline-offset-4">存储详情</RouterLink></div><p v-if="storageView" class="mt-2 text-sm tabular-nums text-ink">{{ storageView.used }} <span class="text-ink-faint">/ {{ storageView.limit }}</span></p><div v-if="storageView && storage?.limitBytes" class="mt-2 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]"><div class="h-full rounded-full bg-brand" :style="{ width: `${storageView.percent}%` }" /></div></div>
    </section>

    <section class="card min-w-0 p-4 sm:p-5" aria-labelledby="resource-list-title">
      <div class="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4"><div><h2 id="resource-list-title" class="font-display text-xl font-medium text-ink">资源管理</h2><p class="mt-1 text-xs text-ink-faint">{{ useMock ? '演示资源与本机保存会明确标记' : '资源按当前账户隔离' }}</p></div><div class="flex min-w-0 flex-1 flex-wrap justify-end gap-2"><label class="min-w-40 flex-1 sm:max-w-64"><span class="sr-only">搜索个人资源</span><span class="relative block"><Search class="pointer-events-none absolute left-3 top-3 size-4 text-ink-faint" /><input v-model="query" class="input pl-9" type="search" placeholder="搜索标题或内容" /></span></label><label><span class="sr-only">资源分类</span><select v-model="group" class="input min-w-32"><option v-for="item in groups" :key="item" :value="item">{{ item === 'all' ? '全部分类' : item }}</option></select></label></div></div>
      <p v-if="notice" class="mt-3 text-xs text-success" role="status">{{ notice }}</p>
      <Skeleton v-if="loading" class="mt-4" :lines="5" /><ErrorState v-else-if="loadError" class="mt-4" :desc="loadError" @retry="load()" />
      <EmptyState v-else-if="!filtered.length" class="mt-4" :icon="FolderOpen" :title="resources.length ? '没有匹配的资源' : '个人空间还是空的'" :desc="resources.length ? '试试清空搜索或切换分类。' : '导入课件或保存一份数学探究后，会在这里统一出现。'" />
      <ul v-else class="divide-y divide-line"><li v-for="resource in filtered" :key="resource.id" class="flex min-w-0 items-center gap-3 py-4"><span class="grid size-11 shrink-0 place-items-center rounded-xl bg-ink/[0.05] text-ink-soft"><component :is="kindMeta[resource.kind].icon" class="size-5" /></span><button type="button" class="min-w-0 flex-1 text-left" @click="openResource(resource)"><span class="flex flex-wrap items-center gap-2"><span class="break-words text-sm font-medium text-ink">{{ resource.title }}</span><StatusChip v-if="resource.localOnly" label="本机演示" tone="neutral" /><StatusChip v-else-if="resource.id.startsWith('demo-')" label="演示" tone="neutral" /></span><span class="mt-1 line-clamp-2 text-xs leading-5 text-ink-soft">{{ resource.summary }}</span><span class="mt-1 block text-2xs text-ink-faint">{{ kindMeta[resource.kind].label }} · 更新于 {{ formatDate(resource.updatedAt) }}<template v-if="resource.sizeBytes"> · {{ formatBytes(resource.sizeBytes) }}</template></span></button><button type="button" class="btn-ghost min-h-10 shrink-0 px-3" @click="openResource(resource)">管理</button></li></ul>
      <div v-if="nextCursor" class="mt-4 text-center"><button type="button" class="btn-ghost min-h-11" :disabled="loadingMore" @click="load(true)">{{ loadingMore ? '加载中…' : '加载更多' }}</button></div>
    </section>

    <AdminDrawer :open="selected !== null" :title="selected?.title ?? '资源详情'" :desc="selected ? kindMeta[selected.kind].label : undefined" @close="selected = null">
      <div v-if="selected" class="space-y-5">
        <Skeleton v-if="detailLoading" :lines="4" /><p v-else-if="detailError" class="text-xs leading-6 text-danger" role="alert">{{ detailError }} <button class="underline" @click="openResource(selected)">重试</button></p>
        <div><p class="text-xs text-ink-faint">内容摘要</p><p class="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ selected.summary }}</p></div>
        <div v-if="selected.pages?.length"><p class="text-xs font-medium text-ink">课件页目</p><ol class="mt-2 max-h-56 space-y-1 overflow-y-auto rounded-xl bg-paper p-3"><li v-for="page in selected.pages" :key="page.number" class="text-xs leading-6 text-ink-soft">{{ page.number }}. {{ page.title }}</li></ol></div>
        <pre v-if="selectedPayloadText" class="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-paper p-3 font-body text-xs leading-6 text-ink-soft">{{ selectedPayloadText }}</pre>
        <dl class="grid grid-cols-2 gap-3 border-y border-line py-4 text-xs"><div><dt class="text-ink-faint">创建时间</dt><dd class="mt-1 text-ink">{{ formatDate(selected.createdAt) }}</dd></div><div><dt class="text-ink-faint">资源类型</dt><dd class="mt-1 text-ink">{{ kindMeta[selected.kind].label }}</dd></div></dl>
        <RouterLink :to="selected.href" class="btn-brand flex min-h-11 w-full">打开并继续</RouterLink>
        <button v-if="selected.downloadable" type="button" class="btn-ghost min-h-11 w-full" @click="downloadSelected"><Download class="size-4" />下载{{ selected.kind === 'function_plot' ? ' SVG' : '文件' }}</button>
        <form v-if="selected.deletable" class="border-t border-line pt-4" @submit.prevent="saveRename"><label for="resource-rename" class="label">重命名</label><div class="flex gap-2"><input id="resource-rename" v-model="renameTitle" class="input min-w-0" maxlength="80" required /><button type="submit" class="btn-soft shrink-0" :disabled="actionBusy || !renameTitle.trim()"><Pencil class="size-4" />保存</button></div></form>
        <p v-if="actionError" class="text-xs leading-6 text-danger" role="alert">{{ actionError }}</p>
        <button v-if="selected.deletable" type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="actionBusy" @click="removeSelected"><Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : '删除资源' }}</button>
        <p class="text-xs leading-6 text-ink-faint">不可信 HTML 与 SVG 不会在此管理页直接渲染；课件请进入隔离阅读器查看。</p>
      </div>
    </AdminDrawer>
  </div>
</template>
