<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { AdminContentItem, AdminVariantItem } from '@/types/admin'
import { fetchPendingContent, verifyAdminContent } from '@/api/admin'
import { ApiError } from '@/api/client'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import AdminDataTable from '@/components/admin/AdminDataTable.vue'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import type { AdminTableColumn } from '@/components/admin/table'
import { formatDateTime } from '@/components/admin/format'
import { pushToast } from '@/components/admin/toast'
import { useCursorList } from '@/components/admin/useCursorList'

type SubjectFilter = '' | 'math' | 'chinese'
type KindFilter = '' | 'variant' | 'material'

const columns: AdminTableColumn[] = [
  { key: 'title', label: '内容' },
  { key: 'kind', label: '类型', class: 'w-32' },
  { key: 'createdAt', label: '提交于', class: 'w-40' },
  { key: 'actions', label: '操作', class: 'w-24' },
]

const subjectSel = ref<SubjectFilter>('')
const kindSel = ref<KindFilter>('')

const kindOptions = computed(() => {
  const options = [
    { value: '', label: '全部类型' },
    { value: 'variant', label: '数学变式' },
    { value: 'material', label: '语文素材' },
  ]
  if (subjectSel.value === 'math') return [options[0], options[1]]
  if (subjectSel.value === 'chinese') return [options[0], options[2]]
  return options
})

watch(subjectSel, () => {
  if (!kindOptions.value.some((o) => o.value === kindSel.value)) kindSel.value = ''
})

const variantList = useCursorList<AdminContentItem>((p) =>
  fetchPendingContent({
    itemType: 'variant',
    subject: subjectSel.value || undefined,
    cursor: p.cursor,
    limit: p.limit,
  }),
)
const materialList = useCursorList<AdminContentItem>((p) =>
  fetchPendingContent({ itemType: 'material', cursor: p.cursor, limit: p.limit }),
)

const activeLists = computed(() => {
  if (kindSel.value === 'material') return [materialList]
  if (kindSel.value === 'variant' || subjectSel.value !== '') return [variantList]
  return [variantList, materialList]
})

const rows = computed(() => {
  const v = variantList.rows.value
  const m = materialList.rows.value
  if (kindSel.value === 'variant') return v
  if (kindSel.value === 'material') return m
  const merged: AdminContentItem[] = []
  const max = Math.max(v.length, m.length)
  for (let i = 0; i < max; i += 1) {
    if (i < m.length) merged.push(m[i])
    if (i < v.length) merged.push(v[i])
  }
  return merged
})
const loading = computed(() => activeLists.value.some((l) => l.loading.value))
const loadingMore = computed(() => activeLists.value.some((l) => l.loadingMore.value))
const loadError = computed(() => activeLists.value.length > 0 && activeLists.value.every((l) => l.loadError.value))
const moreError = computed(() => activeLists.value.some((l) => l.moreError.value))
const hasMore = computed(() => activeLists.value.some((l) => l.hasMore.value))

function reload() {
  for (const list of activeLists.value) void list.reload()
}

function loadMore() {
  for (const list of activeLists.value) {
    if (list.hasMore.value) void list.loadMore()
  }
}

watch([subjectSel, kindSel], () => {
  reload()
})

onMounted(() => {
  reload()
})

const rowKey = (r: AdminContentItem) => `${r.itemType}-${r.id}`

const subjectNames: Record<string, string> = { math: '数学', chinese: '语文' }

const kindNames: Record<string, string> = {
  variant: '变式题',
  material: '素材',
  exercise: '变式题',
  essay: '素材',
}

function subjectCls(s: string) {
  return s === 'math' ? 'text-math bg-math/[0.06]' : 'text-chinese bg-chinese/[0.06]'
}

function fieldText(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function variantText(item: AdminVariantItem, field: 'stem' | 'answer' | 'explanation'): string {
  return fieldText(item[field]?.text)
}

function itemTitle(item: AdminContentItem): string {
  if (item.itemType === 'material') return item.title
  const text = variantText(item, 'stem')
  return text !== '' ? text : `变式 #${item.id}`
}

function itemPreview(item: AdminContentItem): string {
  if (item.itemType === 'material') return item.content
  const text = variantText(item, 'stem')
  return text !== '' ? text : JSON.stringify(item.stem, null, 2)
}

function itemCreatedAt(item: AdminContentItem): string | null {
  return item.itemType === 'material' ? (item.createdAt ?? null) : null
}

function itemDesc(item: AdminContentItem): string {
  if (item.itemType === 'material') return `语文素材 · ${kindNames[item.kind] ?? item.kind}`
  return `${subjectNames[item.subject] ?? item.subject} · ${kindNames[item.kind] ?? item.kind}`
}

function failToast(e: unknown) {
  const code = e instanceof ApiError ? `（${e.code}）` : ''
  pushToast(`操作未能完成，请稍后重试${code}`, 'error')
}

const reviewOpen = ref(false)
const reviewItem = ref<AdminContentItem | null>(null)
const note = ref('')
const verifying = ref(false)
const rejecting = ref(false)

function openReview(item: AdminContentItem) {
  reviewItem.value = item
  note.value = ''
  reviewOpen.value = true
}

async function verify(status: 'verified' | 'failed') {
  const item = reviewItem.value
  if (!item || verifying.value || rejecting.value) return
  const flag = status === 'verified' ? verifying : rejecting
  flag.value = true
  try {
    await verifyAdminContent(
      item.itemType,
      item.id,
      status,
      item.itemType === 'material' && note.value.trim() !== '' ? note.value.trim() : undefined,
    )
    const list = item.itemType === 'material' ? materialList : variantList
    list.rows.value = list.rows.value.filter((r) => r.id !== item.id)
    reviewOpen.value = false
    reviewItem.value = null
    pushToast(status === 'verified' ? '已通过，内容对学生可见' : '已驳回，不再进入学生队列')
  } catch (e) {
    failToast(e)
  } finally {
    flag.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="运营台"
      title="内容审核"
      desc="AI 生成的数学变式与语文素材在进入学生队列前逐条人工核验；素材驳回时可附备注说明理由。"
    />

    <div class="card p-4 md:p-5">
      <div class="flex flex-col gap-3 sm:flex-row">
        <div class="sm:w-44">
          <label class="label" for="review-subject">学科</label>
          <select id="review-subject" v-model="subjectSel" class="input">
            <option value="">全部学科</option>
            <option value="math">数学</option>
            <option value="chinese">语文</option>
          </select>
        </div>
        <div class="sm:w-44">
          <label class="label" for="review-kind">类型</label>
          <select id="review-kind" v-model="kindSel" class="input">
            <option v-for="o in kindOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
          </select>
        </div>
      </div>

      <div class="mt-4">
        <Skeleton v-if="loading" :lines="4" />
        <ErrorState v-else-if="loadError" desc="待审队列暂时拉取失败。" @retry="reload" />
        <EmptyState
          v-else-if="rows.length === 0"
          title="队列为空"
          desc="当前筛选下没有待核验的内容，新 AI 内容生成后会进入这里。"
        />
        <AdminDataTable
          v-else
          :columns="columns"
          :rows="rows"
          :row-key="rowKey"
          label="待审核内容列表"
          :has-more="hasMore"
          :loading-more="loadingMore"
          @load-more="loadMore"
        >
          <template #cell-title="{ row }">
            <div class="flex min-w-0 items-center gap-2">
              <span
                v-if="row.itemType === 'variant'"
                class="shrink-0 rounded-full px-2 py-0.5 text-2xs font-medium"
                :class="subjectCls(row.subject)"
              >
                {{ subjectNames[row.subject] ?? row.subject }}
              </span>
              <span class="truncate text-sm text-ink">{{ itemTitle(row) }}</span>
            </div>
          </template>
          <template #cell-kind="{ row }">
            <StatusChip tone="warn" :label="kindNames[row.kind] ?? row.kind" />
          </template>
          <template #cell-createdAt="{ row }">
            <span class="tabular-nums text-ink-soft">{{ formatDateTime(itemCreatedAt(row)) }}</span>
          </template>
          <template #cell-actions="{ row }">
            <button class="btn-ghost min-h-11 w-full md:w-auto" @click="openReview(row)">查看</button>
          </template>
        </AdminDataTable>
        <p v-if="moreError" class="mt-3 text-center text-xs text-danger">加载下一页失败，可再点一次「加载更多」</p>
      </div>
    </div>

    <AdminDrawer
      :open="reviewOpen"
      :title="reviewItem ? itemTitle(reviewItem) : '内容详情'"
      :desc="reviewItem ? itemDesc(reviewItem) : undefined"
      @close="reviewOpen = false"
    >
      <div v-if="reviewItem" class="space-y-5">
        <div class="flex flex-wrap items-center gap-2 text-2xs text-ink-faint">
          <StatusChip tone="warn" :label="kindNames[reviewItem.kind] ?? reviewItem.kind" dot />
          <span v-if="itemCreatedAt(reviewItem)">提交于 {{ formatDateTime(itemCreatedAt(reviewItem)) }}</span>
        </div>

        <section>
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">原文内容</h3>
          <p class="mt-2 whitespace-pre-wrap rounded-xl border border-line bg-paper p-4 text-sm leading-7 text-ink">
            {{ itemPreview(reviewItem) }}
          </p>
        </section>

        <section v-if="reviewItem.itemType === 'variant' && variantText(reviewItem, 'answer')">
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">参考答案</h3>
          <p class="mt-2 whitespace-pre-wrap rounded-xl border border-line bg-paper p-4 text-sm leading-7 text-ink-soft">
            {{ variantText(reviewItem, 'answer') }}
          </p>
        </section>

        <section v-if="reviewItem.itemType === 'variant' && variantText(reviewItem, 'explanation')">
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">解析</h3>
          <p class="mt-2 whitespace-pre-wrap rounded-xl border border-line bg-paper p-4 text-sm leading-7 text-ink-soft">
            {{ variantText(reviewItem, 'explanation') }}
          </p>
        </section>

        <section v-if="reviewItem.itemType === 'material'">
          <label class="label" :for="`review-note-${reviewItem.id}`">审核备注（可选，驳回时建议写明理由）</label>
          <textarea
            :id="`review-note-${reviewItem.id}`"
            v-model="note"
            class="input"
            rows="3"
            maxlength="300"
            placeholder="如：出处有误 / 与原题考点不符"
          />
        </section>

        <div class="flex flex-col gap-3 sm:flex-row-reverse">
          <button
            class="btn-brand min-h-11 flex-1"
            :disabled="verifying || rejecting"
            @click="verify('verified')"
          >
            {{ verifying ? '处理中…' : '通过，对学生可见' }}
          </button>
          <button
            class="btn-ghost min-h-11 flex-1"
            :disabled="verifying || rejecting"
            @click="verify('failed')"
          >
            {{ rejecting ? '处理中…' : '驳回' }}
          </button>
        </div>
      </div>
    </AdminDrawer>
  </div>
</template>
