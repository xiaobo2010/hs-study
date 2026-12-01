<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { Brain, Plus, RefreshCw, Save, Trash2, X } from '@lucide/vue'
import {
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  StatusChip,
  subjectBg,
  subjectNames,
  type StatusTone,
  type SubjectKey,
} from 'xiaobo-ui'
import { ApiError } from '@/api/client'
import {
  createMemory,
  deleteMemory,
  fetchMemories,
  fetchMemory,
  fetchMemoryGraph,
  fetchMemoryQuota,
  retryMemory,
  updateMemory,
  type MemoryDetail,
  type MemoryGraph,
  type MemoryGraphNode,
  type MemoryKind,
  type MemoryItem,
  type MemoryQuota,
  type MemoryStatus,
  type MemorySubject,
} from '@/api/memory'
import { useAuthStore } from '@/stores/auth'
import MemoryGraphCanvas from './MemoryGraphCanvas.vue'
import { sameSession, sessionKey } from './sessionIdentity'
import { formatClock } from './writingSpaces'

type FilterKind = MemoryKind | ''
type FilterSubject = MemorySubject | ''

const kindOptions: Array<{ key: FilterKind; label: string }> = [
  { key: '', label: '全部' },
  { key: 'personal', label: '个人记忆' },
  { key: 'writing_material', label: '写作素材' },
  { key: 'math_note', label: '数学笔记' },
]

const subjectOptions: Array<{ key: FilterSubject; label: string }> = [
  { key: '', label: '全部' },
  { key: 'chinese', label: '语文' },
  { key: 'math', label: '数学' },
  { key: 'english', label: '英语' },
]

const kindLabels: Record<MemoryKind, string> = {
  personal: '个人记忆',
  writing_material: '写作素材',
  math_note: '数学笔记',
}

const statusMeta: Record<MemoryStatus, { label: string; tone: StatusTone }> = {
  pending: { label: '索引排队中', tone: 'warn' },
  active: { label: '已索引', tone: 'success' },
  failed: { label: '索引失败', tone: 'danger' },
}

const planLabels: Record<string, string> = {
  free: 'Basic',
  premium: 'Plus',
  ultra: 'Pro',
  owner: '管理账号',
}

const graph = ref<MemoryGraph | null>(null)
const loading = ref(true)
const loadError = ref('')
const loadNotice = ref('')
const quota = ref<MemoryQuota | null>(null)
const quotaError = ref('')

const listItems = ref<MemoryItem[]>([])
const listCursor = ref<string | null>(null)
const listLoading = ref(false)
const listLoadingMore = ref(false)
const listError = ref('')

const kindFilter = ref<FilterKind>('')
const subjectFilter = ref<FilterSubject>('')
const minSimilarity = ref(0.65)

const selectedId = ref<number | null>(null)
const detail = ref<MemoryDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const titleDraft = ref('')
const contentDraft = ref('')

const actionBusy = ref(false)
const actionError = ref('')
const savedAt = ref('')
const deleteArmed = ref(false)
const notice = ref('')

const createOpen = ref(false)
const createBusy = ref(false)
const createError = ref('')
const createTitle = ref('')
const createContent = ref('')
const createSubject = ref<FilterSubject>('')

const selectedNode = computed(() =>
  selectedId.value === null ? null : (graph.value?.nodes.find((node) => node.id === selectedId.value) ?? null),
)

const inGraph = computed(() => selectedNode.value !== null)

const detailIndexed = computed(() => {
  const node = selectedNode.value
  if (node) return node.indexed
  const item = detail.value
  const model = graph.value?.embeddingModel ?? ''
  if (!item || !model) return false
  return item.activeRevision !== null && item.embeddingModel === model
})

const indexStateText = computed(() => {
  const item = detail.value
  if (!item) return ''
  const indexed = detailIndexed.value
  const currentModel = graph.value?.embeddingModel ?? ''
  const otherModel = item.embeddingModel !== null && item.embeddingModel !== currentModel
  const modelNote = otherModel
    ? `已有向量来自 ${item.embeddingModel}，当前模型${currentModel ? `（${currentModel}）` : ''}还没重建。`
    : ''
  if (item.status === 'failed') {
    return indexed
      ? '向量重建失败，但旧版向量还能查，连线暂时保留。可以重试索引。'
      : `向量索引失败${item.lastErrorCode ? `（${item.lastErrorCode}）` : ''}，当前模型还没有可用向量，不会出现在连线里。${modelNote}`
  }
  if (item.status === 'pending') {
    return indexed
      ? '内容有改动，向量正在重建；旧版向量仍可查。'
      : `正在排队建立向量，完成后才会出现在连线里。${modelNote}`
  }
  return otherModel
    ? `这条的${modelNote}当前模型待索引，暂时不进连线。`
    : '当前模型还没有有效向量，索引完成后才会出现在连线里。'
})

const neighborHint = computed(() => {
  if (!inGraph.value) return '这条不在当前图谱窗口里（图谱只显示最近 120 条），相似连线看不到。'
  if (!detailIndexed.value) return '这条暂时没有可用向量，没有相似连线。'
  return '当前阈值下没有够相似的邻居，调低阈值再看看。'
})

const neighborRows = computed(() => {
  const rows: Array<{ node: MemoryGraphNode; similarity: number }> = []
  if (selectedId.value === null || !graph.value) return rows
  const nodes = new Map(graph.value.nodes.map((node) => [node.id, node]))
  for (const edge of graph.value.edges) {
    if (edge.source !== selectedId.value && edge.target !== selectedId.value) continue
    const otherId = edge.source === selectedId.value ? edge.target : edge.source
    const node = nodes.get(otherId)
    if (node) rows.push({ node, similarity: edge.similarity })
  }
  return rows.sort((a, b) => b.similarity - a.similarity)
})

const neighborIds = computed(() => neighborRows.value.map((row) => row.node.id))

const graphNodeIds = computed(() => new Set(graph.value?.nodes.map((node) => node.id) ?? []))

const unindexedCount = computed(
  () => graph.value?.nodes.filter((node) => !node.indexed).length ?? 0,
)

const route = useRoute()
const router = useRouter()

function memoryQueryId(): number | null {
  const raw = route.query.memory
  const value = Array.isArray(raw) ? raw[0] : raw
  const id = typeof value === 'string' && value !== '' ? Number(value) : NaN
  return Number.isInteger(id) && id > 0 ? id : null
}

function syncMemoryQuery(id: number | null) {
  const current = memoryQueryId()
  if (current === id && (id !== null || route.query.memory === undefined)) return
  void router.replace({ query: id === null ? {} : { memory: String(id) } })
}

const quotaLimitText = computed(() => {
  const q = quota.value
  if (!q) return '—'
  return typeof q.limit === 'number' ? String(q.limit) : '不限'
})

const quotaPct = computed(() => {
  const q = quota.value
  if (!q || typeof q.limit !== 'number' || q.limit <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((q.used / q.limit) * 100)))
})

const dirty = computed(() => {
  const item = detail.value
  if (!item) return false
  return titleDraft.value.trim() !== item.title || contentDraft.value !== item.content
})

function subjectLabel(subject: MemorySubject | null): string {
  return subject ? subjectNames[subject as SubjectKey] : '综合'
}

function kindLabel(kind: MemoryKind): string {
  return kindLabels[kind] ?? '记忆'
}

function itemIndexed(item: MemoryItem): boolean {
  const node = graph.value?.nodes.find((entry) => entry.id === item.id)
  if (node) return node.indexed
  const model = graph.value?.embeddingModel ?? ''
  return item.activeRevision !== null && !!model && item.embeddingModel === model
}

let loadGen = 0
let listGen = 0
let detailGen = 0
let quotaGen = 0
let disposed = false

async function loadGraph() {
  const gen = ++loadGen
  const owner = sessionKey()
  if (!graph.value) loading.value = true
  try {
    const data = await fetchMemoryGraph({
      kind: kindFilter.value || null,
      subject: subjectFilter.value || null,
      minSimilarity: minSimilarity.value,
      limit: 120,
      neighbors: 3,
    })
    if (disposed || gen !== loadGen || !sameSession(owner)) return
    graph.value = data
    loadError.value = ''
    loadNotice.value = ''
  } catch (cause) {
    if (disposed || gen !== loadGen || !sameSession(owner)) return
    const message = cause instanceof Error ? cause.message : '图谱读取失败。'
    if (graph.value) loadNotice.value = `图谱刷新失败：${message}`
    else loadError.value = message
  } finally {
    if (!disposed && gen === loadGen) loading.value = false
  }
}

async function loadList(more = false) {
  if (more && (listLoading.value || listLoadingMore.value)) return
  const gen = ++listGen
  const owner = sessionKey()
  if (more) listLoadingMore.value = true
  else listLoading.value = true
  try {
    const page = await fetchMemories({
      kind: kindFilter.value || null,
      subject: subjectFilter.value || null,
      limit: 50,
      cursor: more ? listCursor.value : null,
    })
    if (disposed || gen !== listGen || !sameSession(owner)) return
    const seen = new Set<number>()
    const merged = more ? [...listItems.value, ...page.items] : page.items
    listItems.value = merged.filter((item) => (seen.has(item.id) ? false : (seen.add(item.id), true)))
    listCursor.value = page.nextCursor
    listError.value = ''
  } catch (cause) {
    if (disposed || gen !== listGen || !sameSession(owner)) return
    listError.value = cause instanceof Error ? cause.message : '记忆列表读取失败。'
  } finally {
    if (!disposed && gen === listGen) {
      listLoading.value = false
      listLoadingMore.value = false
    }
  }
}

async function refreshQuota() {
  const gen = ++quotaGen
  const owner = sessionKey()
  try {
    const data = await fetchMemoryQuota()
    if (disposed || gen !== quotaGen || !sameSession(owner)) return
    quota.value = data
    quotaError.value = ''
  } catch (cause) {
    if (disposed || gen !== quotaGen || !sameSession(owner)) return
    quotaError.value = cause instanceof Error ? cause.message : '记忆用量读取失败。'
  }
}

function afterMutate() {
  void loadGraph()
  void loadList()
  void refreshQuota()
}

function refreshAll() {
  void loadGraph()
  void loadList()
  void refreshQuota()
}

function applyFilters() {
  void loadGraph()
  void loadList()
}

function applyThreshold() {
  void loadGraph()
}

async function openDetail(id: number) {
  selectedId.value = id
  syncMemoryQuery(id)
  detail.value = null
  detailError.value = ''
  titleDraft.value = ''
  contentDraft.value = ''
  actionError.value = ''
  savedAt.value = ''
  deleteArmed.value = false
  const gen = ++detailGen
  const owner = sessionKey()
  detailLoading.value = true
  try {
    const item = await fetchMemory(id)
    if (disposed || gen !== detailGen || selectedId.value !== id || !sameSession(owner)) return
    detail.value = item
    titleDraft.value = item.title
    contentDraft.value = item.content
  } catch (cause) {
    if (disposed || gen !== detailGen || selectedId.value !== id || !sameSession(owner)) return
    detailError.value = cause instanceof Error ? cause.message : '记忆详情读取失败。'
  } finally {
    if (!disposed && gen === detailGen) detailLoading.value = false
  }
}

async function reloadDetail(id: number) {
  const gen = ++detailGen
  const owner = sessionKey()
  try {
    const fresh = await fetchMemory(id)
    if (disposed || gen !== detailGen || selectedId.value !== id || !sameSession(owner)) return
    detail.value = fresh
    if (!dirty.value) {
      titleDraft.value = fresh.title
      contentDraft.value = fresh.content
    }
  } catch {
  }
}

function clearSelection() {
  detailGen++
  selectedId.value = null
  syncMemoryQuery(null)
  detail.value = null
  detailError.value = ''
  titleDraft.value = ''
  contentDraft.value = ''
  actionError.value = ''
  savedAt.value = ''
  deleteArmed.value = false
}

function confirmDiscard(): boolean {
  return !dirty.value || window.confirm('这条记忆有未保存的修改，离开会丢弃。确定继续？')
}

function selectNode(id: number): boolean {
  if (id === selectedId.value) return true
  if (actionBusy.value || createBusy.value) return false
  if (!confirmDiscard()) return false
  void openDetail(id)
  return true
}

async function submitCreate() {
  const title = createTitle.value.trim()
  const content = createContent.value.trim()
  if (!title || !content || createBusy.value) return
  const gen = ++detailGen
  const owner = sessionKey()
  createBusy.value = true
  createError.value = ''
  try {
    const item = await createMemory({
      kind: 'personal',
      title,
      content,
      subject: createSubject.value || null,
    })
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    createTitle.value = ''
    createContent.value = ''
    createSubject.value = ''
    createOpen.value = false
    notice.value = '记忆已保存，向量索引稍后完成。'
    afterMutate()
    void openDetail(item.id)
  } catch (cause) {
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    if (cause instanceof ApiError && cause.code === 'MEMORY_LIMIT_EXCEEDED') {
      createError.value = '记忆条目已达上限，先删掉一些再记。'
    } else {
      createError.value = cause instanceof Error ? cause.message : '保存失败，请重试。'
    }
  } finally {
    if (!disposed) createBusy.value = false
  }
}

async function saveEdit() {
  const item = detail.value
  if (!item || actionBusy.value || !dirty.value) return
  const title = titleDraft.value.trim()
  const content = contentDraft.value
  if (!title) {
    actionError.value = '标题不能为空。'
    return
  }
  if (!content.trim()) {
    actionError.value = '内容不能为空。'
    return
  }
  const patch: { title?: string; content?: string } = {}
  if (title !== item.title) patch.title = title
  if (content !== item.content) patch.content = content
  const gen = ++detailGen
  const owner = sessionKey()
  const id = item.id
  actionBusy.value = true
  actionError.value = ''
  try {
    const updated = await updateMemory(id, patch)
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    detail.value = { ...updated, chunkCount: item.chunkCount }
    titleDraft.value = updated.title
    contentDraft.value = updated.content
    savedAt.value = updated.updatedAt
    notice.value = updated.status === 'pending' ? '已保存，内容有改动，向量索引排队重建。' : '已保存。'
    afterMutate()
    void reloadDetail(id)
  } catch (cause) {
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    actionError.value = cause instanceof Error ? cause.message : '保存失败，请重试。'
  } finally {
    if (!disposed) actionBusy.value = false
  }
}

async function removeMemory() {
  const item = detail.value
  if (!item || actionBusy.value) return
  if (!deleteArmed.value) {
    deleteArmed.value = true
    return
  }
  const gen = ++detailGen
  const owner = sessionKey()
  const id = item.id
  actionBusy.value = true
  actionError.value = ''
  try {
    await deleteMemory(id)
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    clearSelection()
    notice.value = '记忆已删除。'
    afterMutate()
  } catch (cause) {
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    actionError.value = cause instanceof Error ? cause.message : '删除失败，请重试。'
    deleteArmed.value = false
  } finally {
    if (!disposed) actionBusy.value = false
  }
}

async function retryIndex() {
  const item = detail.value
  if (!item || item.status !== 'failed' || actionBusy.value) return
  const gen = ++detailGen
  const owner = sessionKey()
  const id = item.id
  actionBusy.value = true
  actionError.value = ''
  try {
    await retryMemory(id)
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    notice.value = '已重新排队索引。'
    afterMutate()
    void reloadDetail(id)
  } catch (cause) {
    if (disposed || gen !== detailGen || !sameSession(owner)) return
    actionError.value = cause instanceof Error ? cause.message : '重新索引失败，请重试。'
  } finally {
    if (!disposed) actionBusy.value = false
  }
}

const auth = useAuthStore()
const identity = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
let knownIdentity: string | null = auth.loaded ? identity.value : null

function invalidateLocalState() {
  loadGen++
  listGen++
  detailGen++
  quotaGen++
  graph.value = null
  listItems.value = []
  listCursor.value = null
  listLoading.value = false
  listLoadingMore.value = false
  listError.value = ''
  quota.value = null
  quotaError.value = ''
  loadError.value = ''
  loadNotice.value = ''
  notice.value = ''
  loading.value = true
  clearSelection()
  createOpen.value = false
  createTitle.value = ''
  createContent.value = ''
  createSubject.value = ''
  createError.value = ''
  kindFilter.value = ''
  subjectFilter.value = ''
  minSimilarity.value = 0.65
}

watch(identity, (next) => {
  if (next === knownIdentity) return
  const initialResolution = knownIdentity === null
  knownIdentity = next
  if (initialResolution) return
  invalidateLocalState()
  void loadGraph()
  void loadList()
  void refreshQuota()
})

watch(
  () => route.query.memory,
  () => {
    const id = memoryQueryId()
    if (id === selectedId.value) return
    if (id === null) {
      if (!confirmDiscard()) {
        syncMemoryQuery(selectedId.value)
        return
      }
      clearSelection()
      return
    }
    if (!selectNode(id)) syncMemoryQuery(selectedId.value)
  },
)

onBeforeUnmount(() => {
  disposed = true
  loadGen++
  listGen++
  detailGen++
  quotaGen++
})

onMounted(() => {
  void loadGraph()
  void loadList()
  void refreshQuota()
  const initial = memoryQueryId()
  if (initial !== null) void openDetail(initial)
})
</script>

<template>
  <div class="mx-auto max-w-[88rem]" data-od-id="memory-graph">
    <PageHeader
      eyebrow="我的 · 记忆图谱"
      title="记忆之间，怎么连在一起"
      desc="按向量相似度把已保存的记忆连成图谱。连线只表示语义相近，不代表它们真的相关。"
      compact
    />

    <section class="card mb-4 p-4 sm:p-5" aria-label="记忆条目用量">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="min-w-0">
          <p class="text-xs text-ink-faint">
            记忆条目 · {{ quota ? planLabels[quota.plan] ?? quota.plan : '当前账户' }}
          </p>
          <p class="mt-1 font-display text-3xl font-medium tabular-nums text-ink">
            {{ quota?.used ?? '—' }}
            <span class="text-base text-ink-faint">/ {{ quotaLimitText }} 条</span>
          </p>
          <p class="mt-1 text-xs text-ink-faint">
            <template v-if="quota && quota.remaining !== null">还剩 {{ quota.remaining }} 条额度</template>
            <template v-else-if="quota">额度不限</template>
            <template v-else>{{ quotaError ? '用量暂不可用，可点「刷新图谱」重试。' : '正在读取用量…' }}</template>
          </p>
        </div>
        <button
          type="button"
          class="btn-brand min-h-11"
          :disabled="quota !== null && !quota.canCreate"
          @click="createOpen = !createOpen"
        >
          <Plus v-if="!createOpen" class="size-4" aria-hidden="true" />
          <X v-else class="size-4" aria-hidden="true" />
          {{ createOpen ? '收起' : '记一条记忆' }}
        </button>
      </div>
      <div v-if="quota && quota.limit !== null" class="mt-3 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
        <div
          class="h-full rounded-full"
          :class="quotaPct >= 80 ? 'bg-warn' : 'bg-brand'"
          :style="{ width: `${quotaPct}%` }"
        />
      </div>
      <p v-if="quota && !quota.canCreate" class="mt-2 text-xs leading-6 text-danger">
        记忆条目已达上限，删掉一些才能再记。
      </p>

      <form v-if="createOpen" class="mt-4 space-y-4 border-t border-line pt-4" @submit.prevent="submitCreate">
        <div>
          <label for="memory-new-title" class="label">标题</label>
          <input id="memory-new-title" v-model="createTitle" class="input" maxlength="255" :disabled="createBusy" />
        </div>
        <div>
          <label for="memory-new-content" class="label">内容</label>
          <textarea
            id="memory-new-content"
            v-model="createContent"
            class="input min-h-32 leading-7"
            maxlength="20000"
            :disabled="createBusy"
          />
        </div>
        <div class="sm:max-w-72">
          <label for="memory-new-subject" class="label">学科（可选）</label>
          <select id="memory-new-subject" v-model="createSubject" class="input" :disabled="createBusy">
            <option value="">综合</option>
            <option value="chinese">语文</option>
            <option value="math">数学</option>
            <option value="english">英语</option>
          </select>
        </div>
        <div class="flex flex-wrap gap-2">
          <button
            type="submit"
            class="btn-ink min-h-11"
            :disabled="createBusy || !createTitle.trim() || !createContent.trim()"
          >
            <Save class="size-4" aria-hidden="true" />
            {{ createBusy ? '保存中…' : '保存记忆' }}
          </button>
        </div>
        <p v-if="createError" class="text-xs leading-6 text-danger" role="alert">{{ createError }}</p>
      </form>
    </section>

    <section class="card mb-4 min-w-0 p-4 sm:p-5" aria-label="图谱筛选">
      <div role="group" aria-label="按种类筛选" class="flex flex-wrap items-center gap-2">
        <span class="text-2xs text-ink-faint">种类</span>
        <button
          v-for="option in kindOptions"
          :key="option.key"
          type="button"
          class="chip min-h-10 px-3 text-sm transition-colors"
          :class="kindFilter === option.key ? 'border border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border border-line text-ink-soft hover:bg-sand/60 hover:text-ink'"
          :aria-pressed="kindFilter === option.key"
          @click="kindFilter = option.key; applyFilters()"
        >
          {{ option.label }}
        </button>
      </div>
      <div role="group" aria-label="按学科筛选" class="mt-3 flex flex-wrap items-center gap-2">
        <span class="text-2xs text-ink-faint">学科</span>
        <button
          v-for="option in subjectOptions"
          :key="option.key"
          type="button"
          class="chip min-h-10 px-3 text-sm transition-colors"
          :class="subjectFilter === option.key ? 'border border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border border-line text-ink-soft hover:bg-sand/60 hover:text-ink'"
          :aria-pressed="subjectFilter === option.key"
          @click="subjectFilter = option.key; applyFilters()"
        >
          {{ option.label }}
        </button>
      </div>
      <label class="mt-4 block sm:max-w-96">
        <span class="flex items-baseline justify-between gap-2">
          <span class="label mb-0">相似度阈值</span>
          <span class="text-2xs tabular-nums text-ink-faint">≥ {{ Math.round(minSimilarity * 100) }}%</span>
        </span>
        <input
          v-model.number="minSimilarity"
          type="range"
          min="0.5"
          max="0.95"
          step="0.05"
          class="mt-2 w-full accent-brand"
          @change="applyThreshold"
        />
      </label>
      <p class="mt-2 text-2xs text-ink-faint">低于阈值的连线不画，松手后生效。范围 50% 到 95%。</p>

      <div v-if="graph" class="mt-4 flex flex-wrap items-center justify-between gap-2">
        <p class="text-2xs leading-6 text-ink-faint">
          共 {{ graph.total }} 条记忆 · 图谱展示 {{ graph.nodes.length }} 条 · {{ graph.edges.length }} 条相似连线
          <template v-if="graph.truncated"> · 数量超出上限，只显示最近 {{ graph.nodes.length }} 条</template>
          <template v-if="unindexedCount"> · {{ unindexedCount }} 条暂无有效向量</template>
          · 向量模型 {{ graph.embeddingModel || '未知' }}
        </p>
        <button type="button" class="btn-soft min-h-10 shrink-0" @click="refreshAll">
          <RefreshCw class="size-4" aria-hidden="true" />刷新图谱
        </button>
      </div>
    </section>

    <p v-if="notice" class="mb-3 text-xs text-success" role="status">{{ notice }}</p>
    <p v-if="loadNotice" class="mb-3 text-xs leading-6 text-danger" role="alert">{{ loadNotice }}</p>

    <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_23rem]">
      <section class="card min-w-0 p-3 sm:p-4" aria-label="记忆图谱">
        <Transition name="study-load" mode="out-in">
        <Skeleton v-if="loading" :lines="4" />
        <ErrorState v-else-if="loadError && !graph" :desc="loadError" @retry="loadGraph()" />
        <EmptyState
          v-else-if="graph && !graph.nodes.length"
          :icon="Brain"
          :title="kindFilter || subjectFilter ? '这个筛选下没有记忆' : '还没有记忆条目'"
          :desc="kindFilter || subjectFilter ? '换个种类或学科看看。' : '记下一条，索引完成后就会出现在图谱里。'"
        >
          <template v-if="!kindFilter && !subjectFilter" #action>
            <button type="button" class="btn-brand min-h-11" @click="createOpen = true">记一条记忆</button>
          </template>
        </EmptyState>
        <MemoryGraphCanvas
          v-else-if="graph"
          :nodes="graph.nodes"
          :edges="graph.edges"
          :selected-id="selectedId"
          :neighbors="neighborIds"
          @select="selectNode"
        />
        </Transition>

        <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-3 text-2xs text-ink-faint">
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full bg-chinese" aria-hidden="true" />语文</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full bg-math" aria-hidden="true" />数学</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full bg-english" aria-hidden="true" />英语</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full bg-ink-soft" aria-hidden="true" />综合</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full border-2 border-ink-soft bg-surface" aria-hidden="true" />空心 = 暂无有效向量（实心即有向量可查）</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full border-2 border-dashed border-ink-soft bg-surface" aria-hidden="true" />虚线圈 = 重建中</span>
          <span class="inline-flex items-center gap-1.5"><span class="size-2 rounded-full border-2 border-danger bg-surface" aria-hidden="true" />红圈 = 索引失败</span>
          <span class="inline-flex items-center gap-1.5"><span class="h-px w-5 bg-ink-soft/40" aria-hidden="true" />连线 = 语义相似</span>
        </div>
        <p class="mt-2 rounded-xl bg-ink/[0.03] p-3 text-2xs leading-5 text-ink-soft">
          连线只表示语义相似，不代表事实关联。没有连线的孤点只是暂时没有足够相似的邻居，一样能在列表里打开。
        </p>
      </section>

      <div class="min-w-0 space-y-4">
        <section class="card min-w-0 p-4 sm:p-5" aria-label="记忆列表">
          <h2 class="font-display text-xl font-medium text-ink">记忆列表</h2>
          <p class="mt-1 text-xs text-ink-faint">全部记忆按 50 条分页，图谱窗口外的也能打开管理</p>
          <Transition name="study-load" mode="out-in">
          <Skeleton v-if="listLoading" class="mt-4" :lines="3" />
          <ErrorState v-else-if="listError && !listItems.length" class="mt-4" :desc="listError" @retry="loadList()" />
          <div v-else>
            <p v-if="listError" class="mt-3 text-2xs leading-5 text-danger" role="alert">{{ listError }}</p>
            <p v-if="!listItems.length" class="mt-4 py-5 text-center text-xs text-ink-faint">暂无可显示的记忆。</p>
            <FilterResults tag="ul" v-else class="mt-3 max-h-96 divide-y divide-line overflow-y-auto">
              <li v-for="item in listItems" :key="item.id">
                <button
                  type="button"
                  class="flex min-h-11 w-full items-center gap-2.5 px-1 py-2 text-left transition-colors"
                  :class="item.id === selectedId ? 'bg-brand/[0.07]' : 'hover:bg-ink/[0.03]'"
                  :aria-pressed="item.id === selectedId"
                  @click="selectNode(item.id)"
                >
                  <span
                    class="size-2 shrink-0 rounded-full"
                    :class="itemIndexed(item) ? subjectBg[(item.subject ?? 'brand') as SubjectKey] : 'border-2 border-ink-soft bg-surface'"
                    aria-hidden="true"
                  />
                  <span class="min-w-0 flex-1">
                    <span class="block break-words text-sm font-medium text-ink">{{ item.title }}</span>
                    <span class="mt-0.5 block text-2xs text-ink-faint">
                      {{ kindLabel(item.kind) }} · {{ subjectLabel(item.subject) }} · {{ formatClock(item.updatedAt) }}
                    </span>
                  </span>
                  <span class="flex shrink-0 flex-wrap justify-end gap-1">
                    <StatusChip v-if="!graphNodeIds.has(item.id)" label="图谱窗口外" tone="neutral" />
                    <StatusChip
                      v-if="item.status !== 'active'"
                      :label="statusMeta[item.status]?.label ?? item.status"
                      :tone="statusMeta[item.status]?.tone ?? 'neutral'"
                    />
                  </span>
                </button>
              </li>
            </FilterResults>
            <div v-if="listCursor" class="mt-4 text-center">
              <button type="button" class="btn-ghost min-h-11" :disabled="listLoadingMore" @click="loadList(true)">
                {{ listLoadingMore ? '加载中…' : '加载更多' }}
              </button>
            </div>
            <p v-else-if="listItems.length" class="mt-3 text-center text-2xs text-ink-faint">已经到底了</p>
          </div>
          </Transition>
        </section>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="记忆详情">
          <h2 class="font-display text-xl font-medium text-ink">记忆详情</h2>
          <p class="mt-1 text-xs text-ink-faint">在图谱或列表里选一条查看和修改</p>

          <div v-if="selectedId !== null" class="mt-4 space-y-5">
            <Skeleton v-if="detailLoading" :lines="4" />
            <template v-else-if="detailError">
              <p class="text-xs leading-6 text-danger" role="alert">{{ detailError }}</p>
              <p class="text-xs leading-6 text-ink-faint">详情没读到；为避免误改，修改和删除已停用。</p>
              <button type="button" class="btn-ghost min-h-11 w-full" @click="openDetail(selectedId)">重新读取</button>
            </template>
            <template v-else-if="detail">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="chip border border-line text-ink-soft">{{ kindLabel(detail.kind) }}</span>
                <span class="chip border border-line text-ink-soft">{{ subjectLabel(detail.subject) }}</span>
                <StatusChip
                  :label="statusMeta[detail.status]?.label ?? detail.status"
                  :tone="statusMeta[detail.status]?.tone ?? 'neutral'"
                />
                <span class="ml-auto text-2xs text-ink-faint">更新于 {{ formatClock(detail.updatedAt) }}</span>
              </div>

              <div
                v-if="detail.status !== 'active' || !detailIndexed"
                class="rounded-xl p-3.5"
                :class="detail.status === 'failed' ? 'border-l-2 border-danger bg-danger/[0.04]' : 'border-l-2 border-warn bg-warn/[0.04]'"
              >
                <p class="text-xs leading-6 text-ink-soft">{{ indexStateText }}</p>
                <button
                  v-if="detail.status === 'failed'"
                  type="button"
                  class="btn-soft mt-3 min-h-11 w-full"
                  :disabled="actionBusy"
                  @click="retryIndex"
                >
                  <RefreshCw class="size-4" aria-hidden="true" />重新索引
                </button>
              </div>

              <div>
                <label for="memory-edit-title" class="label">标题</label>
                <input id="memory-edit-title" v-model="titleDraft" class="input" maxlength="255" :disabled="actionBusy" />
              </div>
              <div>
                <label for="memory-edit-content" class="label">内容</label>
                <textarea
                  id="memory-edit-content"
                  v-model="contentDraft"
                  class="input min-h-40 leading-7"
                  maxlength="20000"
                  :disabled="actionBusy"
                />
              </div>

              <p v-if="actionError" class="text-xs leading-6 text-danger" role="alert">{{ actionError }}</p>

              <button type="button" class="btn-ink min-h-11 w-full" :disabled="actionBusy || !dirty" @click="saveEdit">
                <Save class="size-4" aria-hidden="true" />{{ actionBusy ? '保存中…' : '保存修改' }}
              </button>
              <p v-if="savedAt && !dirty && !actionError" class="text-xs text-success" role="status">已保存（{{ formatClock(savedAt) }}）</p>
              <p v-else-if="dirty && !actionError" class="text-xs text-ink-faint" role="status">有未保存的修改</p>

              <div>
                <p class="text-xs font-medium text-ink">语义相近的记忆</p>
                <p v-if="!neighborRows.length" class="mt-2 text-2xs leading-5 text-ink-faint">
                  {{ neighborHint }}
                </p>
                <ul v-else class="mt-2 space-y-1.5">
                  <li v-for="row in neighborRows" :key="row.node.id">
                    <button
                      type="button"
                      class="flex min-h-11 w-full items-center justify-between gap-3 rounded-xl bg-ink/[0.03] px-3 py-2 text-left transition-colors hover:bg-sand/60"
                      @click="selectNode(row.node.id)"
                    >
                      <span class="min-w-0 break-words text-sm text-ink">{{ row.node.title }}</span>
                      <span class="shrink-0 text-2xs tabular-nums text-ink-faint">{{ Math.round(row.similarity * 100) }}%</span>
                    </button>
                  </li>
                </ul>
                <p class="mt-2 text-2xs leading-5 text-ink-faint">相似度来自向量嵌入，只表示语义相近，不代表事实关联。</p>
              </div>

              <dl class="grid grid-cols-2 gap-3 border-y border-line py-4 text-xs">
                <div><dt class="text-ink-faint">创建时间</dt><dd class="mt-1 text-ink">{{ formatClock(detail.createdAt) }}</dd></div>
                <div><dt class="text-ink-faint">向量分块</dt><dd class="mt-1 tabular-nums text-ink">{{ detail.chunkCount }} 块</dd></div>
                <div class="col-span-2"><dt class="text-ink-faint">向量模型</dt><dd class="mt-1 text-ink">{{ detail.embeddingModel || '还没生成' }}</dd></div>
              </dl>

              <button type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="actionBusy" @click="removeMemory">
                <Trash2 class="size-4" aria-hidden="true" />{{ deleteArmed ? '再次点击，确认删除' : '删除记忆' }}
              </button>
            </template>
          </div>

          <p v-else class="mt-4 rounded-xl bg-ink/[0.03] p-3 text-xs leading-6 text-ink-faint">
            还没选中记忆。点图谱里的圆点，或者用上面的列表选一条。
          </p>

          <p class="mt-4 border-t border-line pt-3 text-2xs leading-5 text-ink-faint">
            额度见
            <RouterLink to="/account/plans" class="underline underline-offset-4">账户与套餐</RouterLink>。
          </p>
        </section>
      </div>
    </div>
  </div>
</template>
