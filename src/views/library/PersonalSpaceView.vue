<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  Brain,
  Download,
  ExternalLink,
  FolderOpen,
  Home,
  LineChart,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
} from '@lucide/vue'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import { fetchStorage } from '@/api/account'
import {
  deleteLibraryItem,
  downloadLibraryItem,
  fetchLibrary,
  fetchLibraryItem,
  renameLibraryItem,
  type LibraryDetail,
  type LibraryItem,
  type LibraryKind,
  type LibraryStorage,
} from '@/api/library'
import { useMock } from '@/lib/mode'
import { useAuthStore } from '@/stores/auth'
import { fetchWenshuMe } from '@/views/chinese/wenshuApi'
import type { WenshuMyPassage } from '@/views/chinese/wenshuTypes'
import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'
import MaterialItemPanel from './MaterialItemPanel.vue'
import LibraryItemEditor from '@/components/library/LibraryItemEditor.vue'
import { sameSession, sessionKey } from './sessionIdentity'
import {
  formatBytes,
  formatClock,
  formatDate,
  kindMeta,
  matchesView,
  normalizePurpose,
  practiceKindLabels,
  purposeFromPayload,
  purposeOfItem,
  spaceViewOf,
  spaceViews,
  type SpaceView,
} from './writingSpaces'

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

type ViewDetail = LibraryDetail & { localOnly?: boolean }

const WENSHU_PASSAGE_PREFIX = 'wenshu-passage:'
const WENSHU_VIEW_KEYS = new Set(['practice', 'imitation'])
const CHINESE_VIEW_KEYS = new Set(['practice', 'work', 'language', 'imitation', 'paragraph', 'outline', 'collection'])

const props = withDefaults(defineProps<{ variant?: 'global' | 'chinese' }>(), { variant: 'global' })
const isChinese = computed(() => props.variant === 'chinese')
const availableViews = computed(() => (
  isChinese.value ? spaceViews.filter((view) => CHINESE_VIEW_KEYS.has(view.key)) : spaceViews
))

function isWenshuResource(id: string): boolean {
  return id.startsWith(WENSHU_PASSAGE_PREFIX)
}

function passageHref(id: string): string {
  return `/chinese/composition?w=passages&pass=${encodeURIComponent(id.slice(WENSHU_PASSAGE_PREFIX.length))}`
}

function passageResources(items: WenshuMyPassage[], needle: string): ViewResource[] {
  const q = needle.trim().toLowerCase()
  return items
    .filter((item) => item && typeof item.text === 'string' && item.id)
    .filter((item) => !q || item.text.toLowerCase().includes(q))
    .map((item) => {
      const body = item.text.trim()
      const at = typeof item.at === 'number' && item.at > 0 ? item.at : Date.now()
      const stamp = new Date(at).toISOString()
      const id = `${WENSHU_PASSAGE_PREFIX}${item.id}`
      return {
        id,
        kind: 'writing_practice',
        title: body.slice(0, 24) || '我的语段',
        summary: body,
        status: 'ready',
        sizeBytes: 0,
        createdAt: stamp,
        updatedAt: stamp,
        href: passageHref(id),
        deletable: false,
        downloadable: false,
        downloadUrl: null,
        purpose: 'imitation',
      }
    })
}

const RENAME_FALLBACK_KINDS: LibraryKind[] = [
  'courseware',
  'function_plot',
  'calculation',
  'writing_practice',
  'writing_material',
  'writing_work',
]

const route = useRoute()
const router = useRouter()

const viewKey = ref('practice')
const query = ref('')
const resources = ref<ViewResource[]>([])
const cursors = reactive<Record<string, string | null>>({})
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref('')
const loadNotice = ref('')
const storage = ref<LibraryStorage | null>(null)
const purposeCache = reactive<Record<string, string | null>>({})
const resolving = new Set<string>()

const selectedId = ref<string | null>(null)
const selected = ref<ViewDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const detailReady = ref(false)
const editorItem = ref<ViewResource | null>(null)

const renameTitle = ref('')
const actionError = ref('')
const actionBusy = ref(false)
const notice = ref('')
const deleteArmed = ref(false)

const activeView = computed<SpaceView>(() => spaceViewOf(viewKey.value))
const pageEyebrow = computed(() => (isChinese.value ? '语文 · 我的练习' : '我的 · 个人空间'))
const pageTitle = computed(() => (isChinese.value ? '写过的，接着改' : '写过的东西，都在这儿'))
const pageDesc = computed(() => (
  isChinese.value
    ? '作文存稿、提纲、语言升格和语段仿写都在语文里继续，不用跳回个人空间。'
    : '练习、素材、习作和资料按用途归类，都能打开、修改、删除。'
))
const listTitle = computed(() => (isChinese.value ? '已保存练习' : '资源'))
const visible = computed(() => resources.value.filter((r) => matchesView(r, activeView.value, purposeCache[r.id] ?? null)))
const hasMore = computed(() => Object.values(cursors).some((cursor) => !!cursor))
const drawerOpen = computed(() => selectedId.value !== null)
const staticItem = computed(() => useMock || selected.value?.localOnly === true)
const canRename = computed(() => {
  const item = selected.value
  if (!item || !detailReady.value || detailError.value || detailLoading.value) return false
  if (item.localOnly) return true
  if (useMock) return false
  return item.renamable ?? RENAME_FALLBACK_KINDS.includes(item.kind)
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
const drawerTitle = computed(() => selected.value?.title ?? '资源详情')
const drawerDesc = computed(() => {
  if (!selected.value) return undefined
  if (selected.value.kind === 'writing_practice') {
    const purpose = normalizePurpose(selected.value.purpose) ?? purposeFromPayload(selected.value.payload)
    return purpose ? `写作练习 · ${practiceKindLabels[purpose]}` : '写作练习'
  }
  return kindMeta[selected.value.kind].label
})
const storageView = computed(() => {
  if (!storage.value) return null
  const { usedBytes, limitBytes } = storage.value
  return {
    used: formatBytes(usedBytes),
    limit: limitBytes > 0 ? formatBytes(limitBytes) : '不限',
    percent: limitBytes > 0 ? Math.min(100, Math.round(usedBytes / limitBytes * 100)) : 0,
  }
})

function practiceChip(resource: ViewResource): string | null {
  const purpose = purposeOfItem(resource) ?? normalizePurpose(purposeCache[resource.id])
  return purpose ? practiceKindLabels[purpose] : null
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

function viewFromQuery(): string {
  const tab = typeof route.query.tab === 'string' ? route.query.tab : ''
  if (tab === 'practice') return 'practice'
  const purpose = typeof route.query.purpose === 'string' ? route.query.purpose : ''
  return availableViews.value.some((view) => view.key === purpose) ? purpose : 'practice'
}

function queryEditorId(): string | null {
  if (isChinese.value) {
    const edit = typeof route.query.edit === 'string' ? route.query.edit.trim() : ''
    if (edit) return edit
  }
  const item = typeof route.query.item === 'string' ? route.query.item.trim() : ''
  return item || null
}

function syncQuery() {
  const next: Record<string, string> = {}
  if (viewKey.value === 'practice') next.tab = 'practice'
  else next.purpose = viewKey.value
  const q = query.value.trim()
  if (q) next.q = q
  const activeItemId = editorItem.value?.id ?? selectedId.value
  if (activeItemId) next[isChinese.value ? 'edit' : 'item'] = activeItemId
  const keys = Object.keys(next)
  const current = route.query
  const same = keys.length === Object.keys(current).length && keys.every((key) => current[key] === next[key])
  if (!same) void router.replace({ query: next })
}

let loadGen = 0
let disposed = false

async function load(more = false) {
  if (more && (loadingMore.value || loading.value)) return
  const gen = ++loadGen
  const view = activeView.value
  const q = query.value.trim() || undefined
  if (useMock) {
    loading.value = true
    loadError.value = ''
    loadNotice.value = ''
    const all = [...demoResources(), ...localMathResources()]
    resources.value = all.filter((r) => matchesView(r, view, null)).sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1))
    Object.keys(cursors).forEach((key) => { delete cursors[key] })
    try {
      const page = await fetchStorage()
      if (gen === loadGen) storage.value = page
    } catch {
      if (gen === loadGen) storage.value = null
    }
    if (gen === loadGen) loading.value = false
    return
  }
  if (more) {
    loadingMore.value = true
  } else {
    loadingMore.value = false
    loading.value = true
    loadError.value = ''
  }
  loadNotice.value = ''
  const merged: ViewResource[] = more ? [...resources.value] : []
  const nextCursors: Record<string, string | null> = {}
  const failures: string[] = []
  const exhaustive = Boolean(view.practiceKinds)
  const owner = sessionKey()
  const wantsWenshu = !more && WENSHU_VIEW_KEYS.has(view.key)
  let wenshuFailure = ''
  const wenshuTask = (async (): Promise<ViewResource[]> => {
    if (!wantsWenshu) return []
    try {
      const result = await fetchWenshuMe()
      if (gen !== loadGen || disposed || !sameSession(owner)) return []
      return passageResources(result.me.myPassages ?? [], q ?? '')
    } catch (cause) {
      if (gen === loadGen && !disposed && sameSession(owner)) {
        wenshuFailure = `我的语段：${cause instanceof Error ? cause.message : '读取失败'}`
      }
      return []
    }
  })()
  const [, wenshuItems] = await Promise.all([
    Promise.all(view.kinds.map(async (kind) => {
      let cursor = more ? cursors[kind] ?? null : null
      let pages = 0
      try {
        for (;;) {
          const page = await fetchLibrary({ kind, q, cursor, limit: 50 })
          if (gen !== loadGen || disposed || !sameSession(owner)) return
          merged.push(...(page.items as ViewResource[]))
          if (page.storage) storage.value = page.storage
          cursor = page.nextCursor
          pages++
          if (!cursor || !exhaustive || pages >= 20) break
        }
        nextCursors[kind] = cursor
      } catch (cause) {
        failures.push(`${kindMeta[kind].label}：${cause instanceof Error ? cause.message : '读取失败'}`)
      }
    })),
    wenshuTask,
  ])
  merged.push(...wenshuItems)
  if (gen !== loadGen || disposed || !sameSession(owner)) return
  const seen = new Set<string>()
  resources.value = merged
    .filter((item) => (seen.has(item.id) ? false : (seen.add(item.id), true)))
    .sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1))
  Object.keys(cursors).forEach((key) => { delete cursors[key] })
  Object.assign(cursors, nextCursors)
  const totalSources = view.kinds.length + (wantsWenshu ? 1 : 0)
  const failedSources = failures.length + (wenshuFailure ? 1 : 0)
  if (failedSources) {
    const messages = [...failures, ...(wenshuFailure ? [wenshuFailure] : [])]
    if (failedSources >= totalSources) loadError.value = messages.join('；')
    else loadNotice.value = `部分资料没读到：${messages.join('；')}`
  }
  resolvePurposes(resources.value)
  loading.value = false
  loadingMore.value = false
}

function resolvePurposes(items: ViewResource[]) {
  if (!activeView.value.practiceKinds) return
  const owner = sessionKey()
  items
    .filter((item) => item.kind === 'writing_practice' && !purposeOfItem(item) && !(item.id in purposeCache) && !resolving.has(item.id))
    .slice(0, 12)
    .forEach((item) => {
      resolving.add(item.id)
      void fetchLibraryItem(item.id)
        .then((detail) => {
          if (disposed || !sameSession(owner)) return
          purposeCache[item.id] = purposeFromPayload(detail.payload)
        })
        .catch(() => {
          if (disposed || !sameSession(owner)) return
          purposeCache[item.id] = null
        })
        .finally(() => {
          if (disposed || !sameSession(owner)) return
          resolving.delete(item.id)
          if (!resolving.size) resolvePurposes(resources.value)
        })
    })
}

function setView(key: string) {
  if (viewKey.value === key) return
  viewKey.value = key
  closeDrawer()
  syncQuery()
  void load()
}

let searchTimer: ReturnType<typeof setTimeout> | null = null

function onSearchInput() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    syncQuery()
    void load()
  }, 300)
}

function isEditorLike(resource: ViewResource): boolean {
  return resource.kind === 'writing_practice' || isWenshuResource(resource.id)
}

function openEditor(resource: ViewResource) {
  closeDrawer(false)
  editorItem.value = resource
  notice.value = ''
  syncQuery()
}

async function openResource(resource: ViewResource) {
  if (isEditorLike(resource)) {
    openEditor(resource)
    return
  }
  selectedId.value = resource.id
  selected.value = resource as ViewDetail
  detailLoading.value = false
  detailError.value = ''
  detailReady.value = false
  renameTitle.value = resource.title
  actionError.value = ''
  notice.value = ''
  deleteArmed.value = false
  syncQuery()
  if (useMock || resource.localOnly) {
    detailReady.value = true
    return
  }
  await loadDetail(resource.id)
}

let detailGen = 0

async function loadDetail(id: string) {
  const gen = ++detailGen
  detailLoading.value = true
  detailError.value = ''
  detailReady.value = false
  try {
    const detail = await fetchLibraryItem(id)
    if (gen !== detailGen || selectedId.value !== id) return
    selected.value = detail
    renameTitle.value = detail.title
    detailReady.value = true
  } catch (cause) {
    if (gen !== detailGen || selectedId.value !== id) return
    detailError.value = cause instanceof Error ? cause.message : '资源详情读取失败。'
  } finally {
    if (gen === detailGen) detailLoading.value = false
  }
}

function openById(id: string) {
  const row = resources.value.find((item) => item.id === id)
  if (row) return openResource(row)
  if (isWenshuResource(id)) {
    openEditor({ id, kind: 'writing_practice', title: '我的语段', purpose: 'imitation', summary: '', status: 'ready', sizeBytes: 0, createdAt: '', updatedAt: '', href: passageHref(id), deletable: false, downloadable: false, downloadUrl: null })
    return Promise.resolve()
  }
  const kind = id.split(':')[0] as LibraryKind
  if (!kindMeta[kind]) {
    loadError.value = `打不开这条资源：标识「${id}」无法识别。`
    return Promise.resolve()
  }
  if (kind === 'writing_practice') {
    openEditor({ id, kind, title: '资源详情', summary: '', status: 'ready', sizeBytes: 0, createdAt: '', updatedAt: '', href: '', deletable: false, downloadable: false, downloadUrl: null })
    return Promise.resolve()
  }
  selectedId.value = id
  selected.value = {
    id,
    kind,
    title: '资源详情',
    summary: '',
    status: 'ready',
    sizeBytes: 0,
    createdAt: '',
    updatedAt: '',
    href: '',
    deletable: false,
    downloadable: false,
    downloadUrl: null,
  }
  renameTitle.value = ''
  actionError.value = ''
  notice.value = ''
  deleteArmed.value = false
  syncQuery()
  return loadDetail(id)
}

function closeDrawer(sync = true) {
  detailGen++
  selectedId.value = null
  selected.value = null
  detailError.value = ''
  detailReady.value = false
  deleteArmed.value = false
  if (sync) syncQuery()
}

function closeEditor() {
  editorItem.value = null
  syncQuery()
}

function onEditorSaved(update: { id: string; title: string; summary: string; updatedAt: string }) {
  if (disposed) return
  const row = resources.value.find((item) => item.id === update.id)
  if (row) Object.assign(row, { title: update.title, summary: update.summary, updatedAt: update.updatedAt })
  notice.value = '已保存'
}

function onEditorDeleted(id: string) {
  if (disposed) return
  resources.value = resources.value.filter((item) => item.id !== id)
  delete purposeCache[id]
  closeEditor()
  notice.value = '资源已删除'
}

function onUpdated(detail: LibraryDetail) {
  if (disposed || detail.id !== selectedId.value) return
  selected.value = detail
  const row = resources.value.find((item) => item.id === detail.id)
  if (row) Object.assign(row, { title: detail.title, summary: detail.summary, updatedAt: detail.updatedAt, renamable: detail.renamable, deletable: detail.deletable })
  purposeCache[detail.id] = purposeFromPayload(detail.payload)
}

function onDeleted(id: string) {
  if (disposed || id !== selectedId.value) return
  resources.value = resources.value.filter((item) => item.id !== id)
  delete purposeCache[id]
  closeDrawer()
  notice.value = '资源已删除'
}

async function saveRename() {
  const resource = selected.value
  const title = renameTitle.value.trim()
  if (!resource || !title || !canRename.value || actionBusy.value) return
  const id = resource.id
  const owner = sessionKey()
  actionBusy.value = true
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const raw = localStorage.getItem('stairs-math-lab-resources')
      const items = raw ? JSON.parse(raw) : []
      const target = Array.isArray(items) ? items.find((item) => item.id === id) : null
      if (!target) throw new Error('演示资源不存在或已删除。')
      target.title = title
      target.updatedAt = new Date().toISOString()
      localStorage.setItem('stairs-math-lab-resources', JSON.stringify(items))
      Object.assign(resource, { title, updatedAt: target.updatedAt })
      notice.value = '演示资源已重命名'
    } else {
      const updated = await renameLibraryItem(id, title)
      if (disposed || !sameSession(owner) || id !== selectedId.value) return
      Object.assign(resource, updated)
      notice.value = '标题已保存'
    }
    const row = resources.value.find((item) => item.id === id)
    if (row) Object.assign(row, { title: resource.title, updatedAt: resource.updatedAt })
  } catch (cause) {
    if (disposed || !sameSession(owner) || id !== selectedId.value) return
    actionError.value = cause instanceof Error ? cause.message : '重命名失败，请重试。'
  } finally {
    if (!disposed) actionBusy.value = false
  }
}

async function removeSelected() {
  const resource = selected.value
  if (!resource?.deletable || !detailReady.value || detailError.value || actionBusy.value) return
  if (!deleteArmed.value) { deleteArmed.value = true; return }
  const id = resource.id
  const owner = sessionKey()
  actionBusy.value = true
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const raw = localStorage.getItem('stairs-math-lab-resources')
      const items = raw ? JSON.parse(raw) : []
      localStorage.setItem('stairs-math-lab-resources', JSON.stringify(Array.isArray(items) ? items.filter((item) => item.id !== id) : []))
      notice.value = '演示资源已删除'
    } else {
      await deleteLibraryItem(id)
      if (disposed || !sameSession(owner) || id !== selectedId.value) return
      notice.value = '资源已删除'
    }
    resources.value = resources.value.filter((item) => item.id !== id)
    closeDrawer()
  } catch (cause) {
    if (disposed || !sameSession(owner) || id !== selectedId.value) return
    actionError.value = cause instanceof Error ? cause.message : '删除失败，请重试。'
    deleteArmed.value = false
  } finally {
    if (!disposed) actionBusy.value = false
  }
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
  const owner = sessionKey()
  actionError.value = ''
  try {
    if (resource.localOnly) {
      const svg = typeof resource.payload?.svg === 'string' ? resource.payload.svg : ''
      if (svg) downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), resource.title, 'svg')
      return
    }
    const blob = await downloadLibraryItem(resource.id, resource.downloadUrl)
    if (disposed || !sameSession(owner)) return
    const mime = resource.asset?.mime ?? blob.type
    const extension = resource.kind === 'function_plot' ? 'svg' : ({ 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' } as Record<string, string>)[mime] ?? 'bin'
    downloadBlob(blob, resource.title, extension)
  } catch (cause) {
    if (disposed || !sameSession(owner)) return
    actionError.value = cause instanceof Error ? cause.message : '下载失败。'
  }
}

watch([() => route.query.item, () => route.query.edit], () => {
  const id = queryEditorId()
  if (id === (editorItem.value?.id ?? selectedId.value)) return
  if (id) void openById(id)
  else {
    closeDrawer()
    closeEditor()
  }
})

const auth = useAuthStore()
const identity = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))
let knownIdentity: string | null = auth.loaded ? identity.value : null

function invalidateLocalState() {
  loadGen++
  detailGen++
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
  resources.value = []
  Object.keys(cursors).forEach((key) => { delete cursors[key] })
  Object.keys(purposeCache).forEach((key) => { delete purposeCache[key] })
  resolving.clear()
  editorItem.value = null
  selectedId.value = null
  selected.value = null
  detailLoading.value = false
  detailError.value = ''
  detailReady.value = false
  renameTitle.value = ''
  actionError.value = ''
  notice.value = ''
  deleteArmed.value = false
  loadError.value = ''
  loadNotice.value = ''
  storage.value = null
}

watch(identity, (next) => {
  if (next === knownIdentity) return
  const initialResolution = knownIdentity === null
  knownIdentity = next
  if (initialResolution) return
  invalidateLocalState()
  syncQuery()
  void load()
})

onBeforeUnmount(() => {
  disposed = true
  loadGen++
  detailGen++
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
})

watch([() => route.query.tab, () => route.query.purpose], () => {
  const next = viewFromQuery()
  if (next === viewKey.value) return
  viewKey.value = next
  closeDrawer()
  void load()
})

onMounted(() => {
  viewKey.value = viewFromQuery()
  query.value = typeof route.query.q === 'string' ? route.query.q : ''
  void load()
  const item = queryEditorId()
  if (item) void openById(item)
})
</script>

<template>
  <div class="mx-auto max-w-[88rem]" data-od-id="personal-space">
    <PageHeader :eyebrow="pageEyebrow" :title="pageTitle" :desc="pageDesc" compact />
    <div class="mb-4 flex flex-wrap gap-2">
      <template v-if="isChinese">
        <RouterLink to="/chinese/composition?w=practice" class="btn-brand min-h-10"><Sparkles class="size-4" />继续写作</RouterLink>
        <RouterLink to="/chinese" class="btn-ghost min-h-10"><Home class="size-4" />语文工作台</RouterLink>
      </template>
      <template v-else>
        <RouterLink to="/courseware" class="btn-brand min-h-10"><Plus class="size-4" />导入课件</RouterLink>
        <RouterLink to="/chinese/composition" class="btn-ghost min-h-10"><Sparkles class="size-4" />去语文写作</RouterLink>
        <RouterLink to="/math/lab" class="btn-ghost min-h-10"><LineChart class="size-4" />开始数学探究</RouterLink>
        <RouterLink to="/library/memories" class="btn-ghost min-h-10"><Brain class="size-4" />记忆图谱</RouterLink>
      </template>
    </div>

    <section class="card mb-4 grid gap-4 p-4 sm:grid-cols-3 sm:p-5" :aria-label="isChinese ? '语文练习概览' : '个人空间概览'">
      <div>
        <p class="text-xs text-ink-faint">当前分类 · {{ activeView.label }}</p>
        <p class="mt-1 font-display text-3xl font-medium tabular-nums text-ink">{{ visible.length }}</p>
        <p class="mt-1 text-xs text-ink-faint">{{ activeView.hint }}</p>
      </div>
      <div>
        <p class="text-xs text-ink-faint">构成</p>
        <p class="mt-2 text-sm tabular-nums text-ink">当前用途共 {{ visible.length }} 条资源</p>
        <p class="mt-1 text-xs text-ink-faint">练习、素材、习作都在资源库里，可直接管理</p>
      </div>
      <div>
        <div class="flex items-baseline justify-between gap-2">
          <p class="text-xs text-ink-faint">账户存储</p>
          <RouterLink v-if="!isChinese" to="/account/plans" class="text-xs text-ink-soft underline underline-offset-4">存储详情</RouterLink>
        </div>
        <p v-if="storageView" class="mt-2 text-sm tabular-nums text-ink">{{ storageView.used }} <span class="text-ink-faint">/ {{ storageView.limit }}</span></p>
        <div v-if="storageView && storage?.limitBytes" class="mt-2 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]"><div class="h-full rounded-full bg-brand" :style="{ width: `${storageView.percent}%` }" /></div>
      </div>
    </section>

    <section class="card mb-4 min-w-0 p-4 sm:p-5" aria-label="按用途筛选">
      <div class="flex flex-wrap items-center gap-2" role="group" aria-label="用途分类">
        <button
          v-for="view in availableViews"
          :key="view.key"
          type="button"
          class="chip min-h-10 px-3 text-sm transition-colors"
          :class="viewKey === view.key ? 'border border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border border-line text-ink-soft hover:bg-sand/60 hover:text-ink'"
          :aria-pressed="viewKey === view.key"
          @click="setView(view.key)"
        >
          <component :is="view.icon" class="mr-1 inline size-3.5" aria-hidden="true" />{{ view.label }}
        </button>
      </div>
      <label class="mt-4 block sm:max-w-96">
        <span class="sr-only">搜索个人资源</span>
        <span class="relative block">
          <Search class="pointer-events-none absolute left-3 top-3 size-4 text-ink-faint" />
          <input v-model="query" class="input pl-9" type="search" :placeholder="isChinese ? '搜索练习标题或正文' : '搜索标题或内容'" @input="onSearchInput" />
        </span>
      </label>
      <p class="mt-2 text-xs text-ink-faint">{{ useMock ? '演示资源与本机保存会明确标记' : '资源按当前账户隔离' }}</p>
    </section>

    <p v-if="notice" class="mb-3 text-xs text-success" role="status">{{ notice }}</p>
    <p v-if="loadNotice" class="mb-3 text-xs leading-6 text-danger" role="alert">{{ loadNotice }}</p>

    <section class="card mb-4 min-w-0 p-4 sm:p-5" aria-labelledby="resource-list-title">
      <div class="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <h2 id="resource-list-title" class="font-display text-xl font-medium text-ink">{{ listTitle }} · {{ activeView.label }}</h2>
          </div>
          <p class="mt-1 text-xs text-ink-faint">{{ isChinese ? '打开就能接着改，删除前会再确认' : '资源库里的内容可直接改' }}</p>
        </div>
      </div>
      <Transition name="study-load" mode="out-in">
      <ChineseOvenLoader v-if="loading && isChinese" compact class="mt-4" />
      <Skeleton v-else-if="loading" class="mt-4" :lines="4" />
      <ErrorState v-else-if="loadError && !resources.length" class="mt-4" :desc="loadError" @retry="load()" />
      <EmptyState
        v-else-if="!visible.length"
        class="mt-4"
        :icon="FolderOpen"
        :title="resources.length ? '这个用途下没有匹配的资源' : `「${activeView.label}」还没有资源`"
        :desc="resources.length ? '试试清空搜索。' : activeView.hint"
      />
      <FilterResults tag="ul" v-else class="divide-y divide-line">
        <li v-for="resource in visible" :key="resource.id" class="flex min-w-0 items-center gap-3 py-4">
          <span class="grid size-11 shrink-0 place-items-center rounded-xl bg-ink/[0.05] text-ink-soft"><component :is="kindMeta[resource.kind].icon" class="size-5" /></span>
          <button type="button" class="min-w-0 flex-1 text-left" @click="openResource(resource)">
            <span class="flex flex-wrap items-center gap-2">
              <span class="break-words text-sm font-medium text-ink">{{ resource.title }}</span>
              <StatusChip v-if="practiceChip(resource)" :label="practiceChip(resource) ?? ''" tone="neutral" />
              <StatusChip v-if="resource.localOnly" label="本机演示" tone="neutral" />
              <StatusChip v-else-if="resource.id.startsWith('demo-')" label="演示" tone="neutral" />
            </span>
            <span class="mt-1 line-clamp-2 text-xs leading-5 text-ink-soft">{{ resource.summary }}</span>
            <span class="mt-1 block text-2xs text-ink-faint">{{ kindMeta[resource.kind].label }} · 更新于 {{ formatDate(resource.updatedAt) }}<template v-if="resource.sizeBytes"> · {{ formatBytes(resource.sizeBytes) }}</template></span>
          </button>
          <button type="button" class="btn-ghost min-h-10 shrink-0 px-3" @click="openResource(resource)">{{ isEditorLike(resource) ? '编辑' : '管理' }}</button>
        </li>
      </FilterResults>
      </Transition>
      <div v-if="hasMore" class="mt-4 flex justify-center">
        <ChineseOvenLoader v-if="loadingMore && isChinese" compact />
        <button v-else type="button" class="btn-ghost min-h-11" :disabled="loadingMore" @click="load(true)">{{ loadingMore ? '加载中…' : '加载更多' }}</button>
      </div>
    </section>

    <AdminDrawer :open="drawerOpen" :title="drawerTitle" :desc="drawerDesc" @close="closeDrawer">
      <div v-if="selected" class="space-y-5">
        <ChineseOvenLoader v-if="detailLoading && isChinese" compact />
        <Skeleton v-else-if="detailLoading" :lines="4" />
        <template v-else-if="detailError">
          <p class="text-xs leading-6 text-danger" role="alert">{{ detailError }}</p>
          <p class="text-xs leading-6 text-ink-faint">详情没读到；为避免误改，修改和删除已停用。</p>
          <button type="button" class="btn-ghost min-h-11 w-full" @click="loadDetail(selected.id)">重新读取</button>
        </template>
        <template v-else>
          <MaterialItemPanel
            v-if="selected.kind === 'writing_material' && !staticItem"
            :key="selected.id"
            :item="selected"
            @updated="onUpdated"
            @deleted="onDeleted"
          />
          <div v-else class="space-y-5">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="chip border border-line text-ink-soft">{{ kindMeta[selected.kind].label }}</span>
              <span v-if="selected.updatedAt" class="ml-auto text-2xs text-ink-faint">更新于 {{ formatClock(selected.updatedAt) }}</span>
            </div>
            <div>
              <p class="text-xs text-ink-faint">内容摘要</p>
              <p class="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ selected.summary }}</p>
            </div>
            <div v-if="selected.pages?.length">
              <p class="text-xs font-medium text-ink">课件页目</p>
              <ol class="mt-2 max-h-56 space-y-1 overflow-y-auto rounded-xl bg-paper p-3">
                <li v-for="page in selected.pages" :key="page.number" class="text-xs leading-6 text-ink-soft">{{ page.number }}. {{ page.title }}</li>
              </ol>
            </div>
            <pre v-if="selectedPayloadText" class="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-paper p-3 font-body text-xs leading-6 text-ink-soft">{{ selectedPayloadText }}</pre>
            <dl class="grid grid-cols-2 gap-3 border-y border-line py-4 text-xs">
              <div><dt class="text-ink-faint">创建时间</dt><dd class="mt-1 text-ink">{{ formatDate(selected.createdAt) }}</dd></div>
              <div><dt class="text-ink-faint">资源类型</dt><dd class="mt-1 text-ink">{{ kindMeta[selected.kind].label }}</dd></div>
            </dl>
            <RouterLink v-if="selected.href" :to="selected.href" class="btn-brand flex min-h-11 w-full"><ExternalLink class="size-4" />打开并继续</RouterLink>
            <button v-if="selected.downloadable" type="button" class="btn-ghost min-h-11 w-full" @click="downloadSelected"><Download class="size-4" />下载{{ selected.kind === 'function_plot' ? ' SVG' : '文件' }}</button>
            <form v-if="canRename" class="border-t border-line pt-4" @submit.prevent="saveRename">
              <label for="resource-rename" class="label">重命名</label>
              <div class="flex gap-2">
                <input id="resource-rename" v-model="renameTitle" class="input min-w-0" maxlength="80" required :disabled="actionBusy" />
                <button type="submit" class="btn-soft shrink-0" :disabled="actionBusy || !renameTitle.trim()"><Pencil class="size-4" />保存</button>
              </div>
            </form>
            <p v-else-if="!selected.renamable && detailReady" class="border-t border-line pt-4 text-xs leading-6 text-ink-faint">这类资源不支持改标题。</p>
            <p v-if="actionError" class="text-xs leading-6 text-danger" role="alert">{{ actionError }}</p>
            <button v-if="selected.deletable" type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="actionBusy" @click="removeSelected"><Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : '删除资源' }}</button>
            <p class="text-xs leading-6 text-ink-faint">不可信内容隔离查看</p>
          </div>
        </template>
      </div>
    </AdminDrawer>

    <LibraryItemEditor
      v-if="editorItem"
      :key="editorItem.id"
      :resource="editorItem"
      :variant="isChinese ? 'chinese' : 'global'"
      @close="closeEditor"
      @saved="onEditorSaved"
      @deleted="onEditorDeleted"
    />
  </div>
</template>
