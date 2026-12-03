<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { BookOpen, Download, Layers3, LibraryBig, Upload } from '@lucide/vue'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import { exportAdminResources, fetchAdminResources } from '@/api/adminResources'
import type { AdminResource, LibraryRow, ResourceRows, VerificationStatus } from '@/types/adminResources'
import AdminResourceEdit from '@/components/admin/AdminResourceEdit.vue'
import AdminResourceImport from '@/components/admin/AdminResourceImport.vue'
import AdminResourcePager from '@/components/admin/AdminResourcePager.vue'
import { adminResourceError, kinds, labelOf, subjects, useAdminResourcePages, verification } from '@/components/admin/adminResourceSupport'
import { formatDateTime } from '@/components/admin/format'

const tabs = [
  { key: 'library', label: '内容条目', icon: LibraryBig, shortDesc: '各学科的公共题目与学习内容', search: '搜索源键、题干、答案或解析' },
  { key: 'words', label: '词汇', icon: BookOpen, shortDesc: '公共英语词库', search: '搜索词头或音标' },
  { key: 'knowledge-points', label: '知识点', icon: Layers3, shortDesc: '公共知识点与父子层级', search: '搜索编码、名称或描述' },
] as const

const tab = ref<AdminResource>('library')
const activeTab = computed(() => tabs.find(({ key }) => key === tab.value)!)
const defaultFilters = () => ({ q: '', subject: '', kind: '', verification: '' as VerificationStatus | '', level: '', limit: 20 })
const draft = ref(defaultFilters())
const detailId = ref<number | null>(null)
const importing = ref(false)
const exporting = ref(false)
const exportError = ref('')
const exportDone = ref('')

function filtersOf(form: ReturnType<typeof defaultFilters>, resource: AdminResource) {
  const q = form.q.trim() || undefined
  const subject = form.subject.trim() || undefined
  if (resource === 'library') return { q, subject, kind: form.kind.trim() || undefined, verification: form.verification || undefined }
  if (resource === 'words') return { q, level: form.level.trim() || undefined }
  return { q, subject }
}

type Query = ReturnType<typeof filtersOf> & { limit: number }
const { rows, query, loading, error, nextCursor, page, apply, reload, next, previous } = useAdminResourcePages(
  (params: Query & { cursor?: string }) => fetchAdminResources(tab.value, params),
  { limit: 20 } as Query,
)

const hasFilters = computed(() => Object.entries(query.value).some(([name, value]) => name !== 'limit' && value !== undefined))
const errorMessage = computed(() => adminResourceError(error.value, '资源加载失败，请检查网络后重试。'))

function applyFilters() {
  void apply({ ...filtersOf(draft.value, tab.value), limit: draft.value.limit })
}

function clearFilters() {
  draft.value = { ...defaultFilters(), limit: query.value.limit }
  applyFilters()
}

function selectTab(resource: AdminResource) {
  if (tab.value === resource) return
  tab.value = resource
  draft.value = defaultFilters()
  detailId.value = null
  exportError.value = ''
  exportDone.value = ''
  applyFilters()
}

function moveTab(event: KeyboardEvent) {
  const current = tabs.findIndex(({ key }) => key === tab.value)
  const offsets = { ArrowLeft: -1, ArrowRight: 1 }
  let destination: number
  if (event.key === 'Home') destination = 0
  else if (event.key === 'End') destination = tabs.length - 1
  else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') destination = (current + offsets[event.key] + tabs.length) % tabs.length
  else return
  event.preventDefault()
  const { key } = tabs[destination]
  selectTab(key)
  void nextTick(() => document.getElementById(`resource-tab-${key}`)?.focus())
}

function contentTitle(row: LibraryRow) {
  for (const key of ['title', 'text', 'question', 'question_id']) {
    const value = row.stem?.[key]
    if (typeof value === 'string' && value.trim()) return value
  }
  return row.sourceKey || '—'
}

function rowTitle(row: ResourceRows[AdminResource]) {
  if ('stem' in row) return contentTitle(row)
  if ('headword' in row) return row.headword
  return row.name
}

function showText(value: string | null) {
  return value || '—'
}

async function download(all = false) {
  if (exporting.value) return
  const resource = tab.value
  if (all) clearFilters()
  const { limit: _limit, ...filters } = query.value
  exporting.value = true
  exportError.value = ''
  exportDone.value = ''
  try {
    const blob = await exportAdminResources(resource, filters)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `${resource}-${new Date().toISOString().slice(0, 10)}.json`
    document.body.append(anchor)
    try {
      anchor.click()
    } finally {
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
    if (resource === tab.value) exportDone.value = '已生成下载文件。'
  } catch (cause) {
    if (resource === tab.value) exportError.value = adminResourceError(cause, '导出失败，请检查网络后重试。')
  } finally {
    exporting.value = false
  }
}

function afterImport() {
  void apply({ ...query.value })
}

onMounted(applyFilters)
</script>

<template>
  <div class="min-w-0">
    <PageHeader eyebrow="运营台" title="公共资源库" desc="管理供学生使用的公共内容、词汇与知识点。" compact />

    <section class="card min-w-0" :aria-labelledby="`resource-tab-${tab}`">
      <div role="tablist" aria-label="资源类型" class="flex flex-wrap gap-x-2 border-b border-line px-3 sm:gap-x-5 sm:px-5" @keydown="moveTab">
        <button
          v-for="option in tabs"
          :id="`resource-tab-${option.key}`"
          :key="option.key"
          type="button"
          role="tab"
          :aria-selected="tab === option.key"
          :aria-controls="`resource-panel-${option.key}`"
          :tabindex="tab === option.key ? 0 : -1"
          class="flex min-h-11 items-center gap-1.5 border-b-2 px-2 text-sm font-medium transition-colors sm:gap-2 sm:px-3"
          :class="tab === option.key ? 'border-brand text-brand' : 'border-transparent text-ink-soft hover:text-ink'"
          @click="selectTab(option.key)"
        >
          <component :is="option.icon" class="hidden h-4 w-4 sm:block" aria-hidden="true" />
          {{ option.label }}
        </button>
      </div>
      <div v-for="option in tabs.filter(({ key }) => key !== tab)" :id="`resource-panel-${option.key}`" :key="option.key" role="tabpanel" :aria-labelledby="`resource-tab-${option.key}`" hidden />

      <div :id="`resource-panel-${tab}`" role="tabpanel" :aria-labelledby="`resource-tab-${tab}`" class="min-w-0">
        <div class="flex flex-wrap items-center justify-between gap-3 px-4 pb-4 pt-5 md:px-5">
          <div>
            <h2 class="font-display text-xl text-ink">{{ activeTab.label }}</h2>
            <p class="mt-1 text-xs text-ink-faint">{{ activeTab.shortDesc }}</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <button type="button" class="btn-ghost" :disabled="exporting" @click="download()">
              <Download class="h-4 w-4" aria-hidden="true" />
              {{ exporting ? '导出中…' : hasFilters ? '导出筛选结果' : '导出全部' }}
            </button>
            <button type="button" class="btn-brand" @click="importing = true">
              <Upload class="h-4 w-4" aria-hidden="true" />导入 JSON
            </button>
          </div>
        </div>

        <form class="space-y-3 border-y border-line bg-paper px-4 py-4 md:px-5" @submit.prevent="applyFilters">
          <div class="grid min-w-0 grid-cols-2 gap-x-3 gap-y-3 lg:grid-cols-[minmax(12rem,1.8fr)_repeat(4,minmax(0,1fr))]">
            <label class="col-span-2 min-w-0 lg:col-span-1">
              <span class="label">搜索</span>
              <input v-model="draft.q" type="search" maxlength="200" class="input" :placeholder="activeTab.search" />
            </label>
            <label v-if="tab !== 'words'" class="min-w-0">
              <span class="label">学科</span>
              <input v-model="draft.subject" list="resource-subjects" maxlength="32" class="input" placeholder="不限" />
              <datalist id="resource-subjects"><option v-for="(name, key) in subjects" :key="key" :value="key">{{ name }}</option></datalist>
            </label>
            <template v-if="tab === 'library'">
              <label class="min-w-0">
                <span class="label">类型</span>
                <input v-model="draft.kind" list="resource-kinds" maxlength="32" class="input" placeholder="不限" />
                <datalist id="resource-kinds"><option v-for="(name, key) in kinds" :key="key" :value="key">{{ name }}</option></datalist>
              </label>
              <label class="min-w-0">
                <span class="label">核验状态</span>
                <select v-model="draft.verification" class="input">
                  <option value="">不限</option>
                  <option v-for="(status, key) in verification" :key="key" :value="key">{{ status.label }}</option>
                </select>
              </label>
            </template>
            <label v-if="tab === 'words'" class="min-w-0">
              <span class="label">等级</span>
              <input v-model="draft.level" maxlength="32" class="input" placeholder="不限" />
            </label>
            <label class="min-w-0">
              <span class="label">每页条数</span>
              <input v-model.number="draft.limit" type="number" min="1" max="100" step="1" required class="input" />
            </label>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="submit" class="btn-ink">应用筛选</button>
            <button type="button" class="btn-ghost" @click="clearFilters">清除筛选</button>
            <button v-if="hasFilters" type="button" class="btn-ghost" :disabled="exporting" @click="download(true)">清除筛选并导出全部</button>
          </div>
          <p v-if="exportError" role="alert" class="break-words text-sm text-danger">{{ exportError }}</p>
          <p v-else-if="exportDone" role="status" class="text-sm text-success">{{ exportDone }}</p>
        </form>

        <Transition name="study-load" mode="out-in">
        <div v-if="loading" class="px-4 py-6 md:px-5"><Skeleton :lines="5" role="status" aria-label="正在加载资源" /></div>
        <ErrorState v-else-if="error" title="无法加载资源" :desc="errorMessage" @retry="reload" />
        <EmptyState v-else-if="!rows.length" title="没有找到资源" :desc="hasFilters ? '请调整或清除筛选条件后重试。' : '该页暂无条目。'" />
        <div v-else>
          <p class="border-b border-line px-4 py-2 text-xs text-ink-faint md:px-5 lg:hidden">左右滑动查看其余列</p>
          <div tabindex="0" :aria-label="`${activeTab.label}列表，可横向滚动`" class="min-w-0 overflow-x-auto">
            <table class="w-full min-w-[36rem] border-collapse text-left text-sm" :aria-label="`${activeTab.label}列表`">
              <thead class="border-b border-line text-xs text-ink-faint">
                <tr>
                  <th scope="col" class="px-4 py-3 font-medium md:px-5">{{ tab === 'words' ? '词头' : tab === 'library' ? '内容' : '名称' }}</th>
                  <th scope="col" class="whitespace-nowrap px-3 py-3 font-medium">{{ tab === 'words' ? '音标' : '学科' }}</th>
                  <th scope="col" class="whitespace-nowrap px-3 py-3 font-medium">{{ tab === 'library' ? '核验状态' : tab === 'words' ? '等级' : '父级编码' }}</th>
                  <th scope="col" class="whitespace-nowrap px-3 py-3 font-medium">{{ tab === 'library' ? '最近修改' : '资源 ID' }}</th>
                  <th scope="col" class="hidden whitespace-nowrap px-4 py-3 text-right font-medium md:px-5 lg:table-cell">操作</th>
                </tr>
              </thead>
              <FilterResults tag="tbody">
                <tr v-for="row in rows" :key="row.id" class="border-b border-line last:border-b-0 hover:bg-ink/[0.02]">
                  <th scope="row" class="max-w-[18rem] px-4 py-3 align-middle font-medium md:px-5">
                    <button type="button" class="rounded-xs text-left text-brand underline decoration-brand/40 underline-offset-2 lg:hidden" :aria-label="`查看资源 ${row.id} 详情`" @click="detailId = row.id">
                      <span class="line-clamp-2 break-words">{{ rowTitle(row) }}</span>
                    </button>
                    <span class="hidden break-words lg:line-clamp-2">{{ rowTitle(row) }}</span>
                    <span v-if="'stem' in row" class="mt-0.5 block break-words text-xs font-normal text-ink-faint">{{ labelOf(kinds, row.kind) }} · #{{ row.id }} · v{{ row.version }}</span>
                    <code v-else-if="'code' in row" class="mt-0.5 block break-all text-xs font-normal text-ink-faint">{{ row.code }}</code>
                  </th>
                  <td class="max-w-36 break-words px-3 py-3 text-ink-soft">{{ 'subject' in row ? labelOf(subjects, row.subject) : showText(row.phonetic) }}</td>
                  <td class="max-w-36 break-words px-3 py-3 text-ink-soft">
                    <StatusChip v-if="'verificationStatus' in row" v-bind="verification[row.verificationStatus]" class="whitespace-nowrap" dot />
                    <span v-else>{{ 'level' in row ? showText(row.level) : showText(row.parentCode) }}</span>
                  </td>
                  <td class="whitespace-nowrap px-3 py-3 tabular-nums text-ink-soft">{{ 'updatedAt' in row ? formatDateTime(row.updatedAt) : row.id }}</td>
                  <td class="hidden whitespace-nowrap px-4 py-3 text-right md:px-5 lg:table-cell">
                    <button type="button" class="btn-ghost" :aria-label="`查看资源 ${row.id} 详情`" @click="detailId = row.id">查看详情</button>
                  </td>
                </tr>
              </FilterResults>
            </table>
          </div>
        </div>
        </Transition>
        <AdminResourcePager :page="page" :count="rows.length" :has-next="nextCursor !== null" :loading="loading" :failed="Boolean(error)" @previous="previous" @next="next" />
      </div>
    </section>

    <AdminResourceEdit :id="detailId" :resource="tab" :label="activeTab.label" @close="detailId = null" @saved="reload" />
    <AdminResourceImport :open="importing" :resource="tab" :label="activeTab.label" @close="importing = false" @imported="afterImport" />
  </div>
</template>
