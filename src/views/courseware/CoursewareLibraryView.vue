<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { BookOpen, ChevronRight, Clock3, FileCode2, FolderOpen, Presentation, Trash2 } from '@lucide/vue'
import { EmptyState, PageHeader, StatusChip } from 'xiaobo-ui'
import CoursewareUpload, { type CoursewareLocalPreview } from '@/components/courseware/CoursewareUpload.vue'
import { useMock } from '@/lib/mode'
import { fetchLibrary } from '@/api/library'
import type { CoursewareMeta } from '@/api/courseware'

interface CoursewareRow { id: string; title: string; sourceType: 'html' | 'ppt' | 'pptx'; status: 'ready' | 'converting' | 'failed'; pageCount: number; updatedAt: string; localOnly?: boolean }

const rows = ref<CoursewareRow[]>([])
const notice = ref('')
const error = ref('')
const query = ref('')
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? rows.value.filter((row) => row.title.toLowerCase().includes(q)) : rows.value
})

function readIndex(): CoursewareRow[] {
  try {
    const raw = sessionStorage.getItem('stairs-courseware-local-index')
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed as CoursewareRow[] : []
  } catch {
    return []
  }
}

function addPreview(document: CoursewareLocalPreview) {
  try {
    sessionStorage.setItem(`stairs-courseware-${document.id}`, JSON.stringify(document))
    const row: CoursewareRow = { id: document.id, title: document.title, sourceType: 'html', status: 'ready', pageCount: document.pages.length, updatedAt: document.createdAt, localOnly: true }
    const next = [row, ...readIndex().filter((item) => item.id !== row.id)].slice(0, 12)
    sessionStorage.setItem('stairs-courseware-local-index', JSON.stringify(next))
    rows.value = [row, ...rows.value.filter((item) => item.id !== row.id)]
    error.value = ''
  } catch {
    error.value = '浏览器无法保存这份本机预览，请尝试较小的 HTML 文件。'
  }
}

function addUploaded(courseware: CoursewareMeta) {
  const row: CoursewareRow = {
    id: courseware.id,
    title: courseware.title,
    sourceType: ['ppt', 'pptx'].includes(courseware.sourceType) ? courseware.sourceType as 'ppt' | 'pptx' : 'html',
    status: courseware.status === 'ready' ? 'ready' : courseware.status === 'failed' ? 'failed' : 'converting',
    pageCount: courseware.pageCount,
    updatedAt: courseware.updatedAt,
  }
  rows.value = [row, ...rows.value.filter((item) => item.id !== row.id)]
}

function removeLocal(row: CoursewareRow) {
  if (!row.localOnly || !window.confirm(`移除本机预览「${row.title}」？`)) return
  sessionStorage.removeItem(`stairs-courseware-${row.id}`)
  const next = readIndex().filter((item) => item.id !== row.id)
  sessionStorage.setItem('stairs-courseware-local-index', JSON.stringify(next))
  rows.value = rows.value.filter((item) => item.id !== row.id)
  notice.value = '已移除本机预览'
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}

onMounted(async () => {
  const local = readIndex()
  rows.value = useMock
    ? [{ id: 'demo-course', title: '函数与变化率 · 演示课件', sourceType: 'html', status: 'ready', pageCount: 3, updatedAt: new Date().toISOString() }, ...local]
    : local
  if (useMock) return
  try {
    const library = await fetchLibrary({ kind: 'courseware', limit: 50 })
    rows.value = library.items.map((item) => ({
      id: item.id,
      title: item.title,
      sourceType: item.summary.toLowerCase().includes('pptx') ? 'pptx' : item.summary.toLowerCase().includes('ppt') ? 'ppt' : 'html',
      status: item.status === 'ready' ? 'ready' : item.status === 'failed' ? 'failed' : 'converting',
      pageCount: Number(/(\d+)\s*页/.exec(item.summary)?.[1] ?? 0),
      updatedAt: item.updatedAt,
    }))
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '课件列表读取失败。'
  }
})
</script>

<template>
  <div class="mx-auto max-w-[82rem]" data-od-id="courseware-library">
    <PageHeader eyebrow="学习工具 · 课件" title="把课堂带到手边" desc="解析 HTML，或把 PPT 转成便于阅读和提问的 HTML。正式课件都存进个人空间。" compact>
    </PageHeader>
    <div class="mb-4 flex flex-wrap gap-2">
      <RouterLink to="/library" class="btn-ghost min-h-10"><FolderOpen class="size-4" aria-hidden="true" />管理个人空间</RouterLink>
    </div>

    <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
      <CoursewareUpload @preview="addPreview" @uploaded="addUploaded" @notice="notice = $event" />

      <section class="card min-w-0 p-4 sm:p-5" aria-labelledby="courseware-list-title">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div><h2 id="courseware-list-title" class="font-display text-xl font-medium text-ink">最近课件</h2><p class="mt-1 text-xs text-ink-faint">{{ useMock ? '含明确标记的演示内容与本机预览' : '本机预览只在当前标签页可用' }}</p></div>
          <label class="min-w-0 basis-48"><span class="sr-only">搜索课件</span><input v-model="query" class="input" type="search" placeholder="搜索标题" /></label>
        </div>
        <p v-if="notice" class="mt-3 rounded-xl bg-success/[0.06] px-3 py-2 text-xs leading-6 text-success" role="status">{{ notice }}</p>
        <p v-if="error" class="mt-3 text-xs leading-6 text-danger" role="alert">{{ error }}</p>
        <EmptyState v-if="!filtered.length" class="mt-4" :icon="BookOpen" title="还没有可查看的课件" :desc="query ? '没有匹配标题，请清空搜索。' : '从左侧导入一份 HTML；PPT 转码接入后也能直接导入。'" />
        <FilterResults tag="ul" v-else class="mt-4 divide-y divide-line">
          <li v-for="row in filtered" :key="row.id" class="group flex min-w-0 items-center gap-3 py-4 first:pt-1">
            <span class="grid size-11 shrink-0 place-items-center rounded-xl bg-ink/[0.05] text-ink-soft"><Presentation v-if="row.sourceType !== 'html'" class="size-5" aria-hidden="true" /><FileCode2 v-else class="size-5" aria-hidden="true" /></span>
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2"><h3 class="break-words text-sm font-medium text-ink">{{ row.title }}</h3><StatusChip v-if="row.id === 'demo-course'" label="演示" tone="neutral" /><StatusChip v-if="row.localOnly" label="仅本机" tone="neutral" /></div>
              <p class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-faint"><span>{{ row.pageCount }} 页 · {{ row.sourceType.toUpperCase() }}</span><span class="inline-flex items-center gap-1"><Clock3 class="size-3" aria-hidden="true" />{{ formatDate(row.updatedAt) }}</span></p>
            </div>
            <button v-if="row.localOnly" type="button" class="btn-ghost size-11 shrink-0 p-0" :aria-label="`移除本机预览 ${row.title}`" @click="removeLocal(row)"><Trash2 class="size-4" aria-hidden="true" /></button>
            <RouterLink :to="`/courseware/${row.id}`" class="btn-ghost size-11 shrink-0 p-0" :aria-label="`打开课件 ${row.title}`"><ChevronRight class="size-5" aria-hidden="true" /></RouterLink>
          </li>
        </FilterResults>
      </section>
    </div>
  </div>
</template>
