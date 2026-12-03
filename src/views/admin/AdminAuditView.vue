<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onMounted, ref, shallowRef } from 'vue'
import { EmptyState, ErrorState, PageHeader, Skeleton } from 'xiaobo-ui'
import { fetchAdminAuditLogs } from '@/api/adminResources'
import AdminAuditSnapshot from '@/components/admin/AdminAuditSnapshot.vue'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import AdminResourcePager from '@/components/admin/AdminResourcePager.vue'
import { adminResourceError, useAdminResourcePages } from '@/components/admin/adminResourceSupport'
import type { AuditFilters, AuditLog } from '@/types/adminResources'

const actions = [
  'library.patch', 'library.import', 'library.export', 'word.patch', 'word.import', 'word.export',
  'knowledge_point.patch', 'knowledge_point.import', 'knowledge_point.export', 'quota.limit', 'quota.reset',
  'plan.set', 'redeem_code.create', 'redeem_code.patch', 'content.verify', 'content.review',
  'reference.create', 'reference.patch', 'reference.review', 'reference.file.upload', 'storage.gc',
]

const defaultFilters = () => ({ actorId: '' as number | '', action: '', targetType: '', targetId: '', from: '', to: '', limit: 20 })
const draft = ref(defaultFilters())
const filterError = ref('')
const selected = shallowRef<AuditLog | null>(null)
type Query = AuditFilters & { limit: number }

const { rows, query, loading, error, nextCursor, page, apply, reload, next, previous } = useAdminResourcePages(
  (params: Query & { cursor?: string }) => fetchAdminAuditLogs(params), { limit: 20 } as Query,
)
const hasFilters = computed(() => Object.entries(query.value).some(([key, value]) => key !== 'limit' && value !== undefined))
const errorMessage = computed(() => adminResourceError(error.value, '审计日志加载失败，请检查网络后重试。'))

const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

function localTime(iso: string) {
  const time = new Date(iso)
  return Number.isNaN(time.getTime()) ? '—' : timeFormat.format(time)
}

function applyFilters() {
  filterError.value = ''
  const form = draft.value
  const from = form.from ? new Date(form.from) : null
  const to = form.to ? new Date(form.to) : null
  if ((from && Number.isNaN(from.getTime())) || (to && Number.isNaN(to.getTime()))) {
    filterError.value = '请输入有效的起止时间。'
    return
  }
  if (from && to && from > to) {
    filterError.value = '结束时间不能早于开始时间。'
    return
  }
  void apply({
    actorId: form.actorId === '' ? undefined : form.actorId,
    action: form.action.trim() || undefined, targetType: form.targetType.trim() || undefined,
    targetId: form.targetId.trim() || undefined, from: from?.toISOString(), to: to?.toISOString(), limit: form.limit,
  })
}

function clearFilters() {
  draft.value = { ...defaultFilters(), limit: query.value.limit }
  applyFilters()
}

onMounted(applyFilters)
</script>

<template>
  <div class="min-w-0">
    <PageHeader eyebrow="运营台" title="审计日志" desc="查看管理员操作记录及变更前后的数据。同一批导入共享请求 ID。" compact />

    <section class="card min-w-0" aria-labelledby="audit-title">
      <div class="flex flex-wrap items-baseline justify-between gap-2 px-4 pb-4 pt-5 md:px-5">
        <h2 id="audit-title" class="font-display text-xl text-ink">操作记录</h2>
        <p class="text-xs text-ink-faint">时间显示为本地时间</p>
      </div>
      <form class="space-y-3 border-y border-line bg-paper px-4 py-4 md:px-5" @submit.prevent="applyFilters">
        <div class="grid min-w-0 grid-cols-2 gap-3 lg:grid-cols-4">
          <label class="min-w-0">
            <span class="label">操作者 ID</span>
            <input v-model.number="draft.actorId" type="number" min="1" max="2147483647" step="1" class="input" placeholder="不限" />
          </label>
          <label class="min-w-0">
            <span class="label">动作</span>
            <input v-model="draft.action" list="audit-actions" maxlength="64" class="input" placeholder="不限" />
            <datalist id="audit-actions"><option v-for="action in actions" :key="action" :value="action" /></datalist>
          </label>
          <label class="min-w-0">
            <span class="label">对象类型</span>
            <input v-model="draft.targetType" maxlength="32" class="input" placeholder="不限" />
          </label>
          <label class="min-w-0">
            <span class="label">对象 ID</span>
            <input v-model="draft.targetId" maxlength="64" class="input" placeholder="不限" />
          </label>
          <label class="col-span-2 min-w-0 sm:col-span-1">
            <span class="label">开始时间（含）</span>
            <input v-model="draft.from" type="datetime-local" step="1" class="input min-w-0" />
          </label>
          <label class="col-span-2 min-w-0 sm:col-span-1">
            <span class="label">结束时间（含）</span>
            <input v-model="draft.to" type="datetime-local" step="1" class="input min-w-0" />
          </label>
          <label class="min-w-0">
            <span class="label">每页条数</span>
            <input v-model.number="draft.limit" type="number" min="1" max="100" step="1" required class="input" />
          </label>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button type="submit" class="btn-ink">应用筛选</button>
          <button type="button" class="btn-ghost" @click="clearFilters">清除筛选</button>
        </div>
        <p v-if="filterError" class="text-sm text-danger" role="alert">{{ filterError }}</p>
      </form>

      <Transition name="study-load" mode="out-in">
      <div v-if="loading" class="px-4 py-6 md:px-5"><Skeleton :lines="5" role="status" aria-label="正在加载审计日志" /></div>
      <ErrorState v-else-if="error" title="无法加载审计日志" :desc="errorMessage" @retry="reload" />
      <EmptyState v-else-if="!rows.length" title="没有找到操作记录" :desc="hasFilters ? '请调整或清除筛选条件后重试。' : '该页暂无日志。'" />
      <div v-else>
        <p class="border-b border-line px-4 py-2 text-xs text-ink-faint md:px-5 xl:hidden">左右滑动查看其余列</p>
        <div tabindex="0" aria-label="审计日志表，可横向滚动" class="min-w-0 overflow-x-auto">
          <table class="w-full min-w-[49rem] border-collapse text-left text-sm" aria-label="审计日志">
            <thead class="border-b border-line text-xs text-ink-faint">
              <tr>
                <th scope="col" class="px-4 py-3 font-medium md:px-5">时间</th>
                <th scope="col" class="px-3 py-3 font-medium">操作者</th>
                <th scope="col" class="px-3 py-3 font-medium">动作</th>
                <th scope="col" class="px-3 py-3 font-medium">对象</th>
                <th scope="col" class="px-3 py-3 font-medium">请求 ID</th>
                <th scope="col" class="hidden px-4 py-3 text-right font-medium md:px-5 xl:table-cell">操作</th>
              </tr>
            </thead>
            <FilterResults tag="tbody">
              <tr v-for="row in rows" :key="row.id" class="border-b border-line last:border-b-0 hover:bg-ink/[0.02]">
                <td class="whitespace-nowrap px-4 py-3 tabular-nums text-ink-soft md:px-5">
                  <button type="button" class="rounded-xs text-brand underline decoration-brand/40 underline-offset-2 xl:hidden" :aria-label="`查看日志 ${row.id} 的变更`" @click="selected = row">
                    <time :datetime="row.createdAt">{{ localTime(row.createdAt) }}</time>
                  </button>
                  <time :datetime="row.createdAt" class="hidden xl:inline">{{ localTime(row.createdAt) }}</time>
                </td>
                <td class="max-w-40 break-words px-3 py-3">
                  <span class="font-medium">{{ row.actorUsername || '—' }}</span>
                  <span class="block text-xs text-ink-faint">{{ row.actorUserId == null ? '—' : `#${row.actorUserId}` }}<template v-if="row.actorRole"> · {{ row.actorRole }}</template></span>
                </td>
                <td class="max-w-44 break-all px-3 py-3"><code class="font-mono text-xs text-ink">{{ row.action || '—' }}</code></td>
                <td class="max-w-36 break-all px-3 py-3 text-ink-soft">
                  {{ row.targetType || '—' }}<code class="block text-xs text-ink-faint">{{ row.targetId || '—' }}</code>
                </td>
                <td class="max-w-48 break-all px-3 py-3"><code class="font-mono text-xs text-ink-soft">{{ row.requestId || '—' }}</code></td>
                <td class="hidden whitespace-nowrap px-4 py-3 text-right md:px-5 xl:table-cell">
                  <button type="button" class="btn-ghost" :aria-label="`查看日志 ${row.id} 的变更`" @click="selected = row">查看变更</button>
                </td>
              </tr>
            </FilterResults>
          </table>
        </div>
      </div>
      </Transition>
      <AdminResourcePager :page="page" :count="rows.length" :has-next="nextCursor !== null" :loading="loading" :failed="Boolean(error)" @previous="previous" @next="next" />
    </section>

    <AdminDrawer :open="selected !== null" title="变更详情" :desc="selected ? `日志 ID ${selected.id}` : undefined" @close="selected = null">
      <div v-if="selected" :key="selected.id" class="min-w-0 space-y-5">
        <dl class="grid grid-cols-2 gap-3 rounded-xl border border-line bg-paper p-4 text-xs">
          <div class="min-w-0"><dt class="text-ink-faint">动作</dt><dd class="break-all font-mono text-ink-soft">{{ selected.action || '—' }}</dd></div>
          <div class="min-w-0"><dt class="text-ink-faint">时间</dt><dd class="text-ink-soft">{{ localTime(selected.createdAt) }}</dd></div>
          <div class="col-span-2 min-w-0"><dt class="text-ink-faint">请求 ID</dt><dd class="break-all font-mono text-ink-soft">{{ selected.requestId || '—' }}</dd></div>
        </dl>
        <AdminAuditSnapshot label="变更前" :value="selected.before" />
        <AdminAuditSnapshot label="变更后" :value="selected.after" />
      </div>
    </AdminDrawer>
  </div>
</template>
