<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ExternalLink, FileText, Search, X } from 'lucide-vue-next'
import { describeWebSearchError, runWebSearch, webExtract, type WebSearchHit, type WebSearchTimeRange } from '@/api/web-search'
import { materialKinds } from '@/views/chinese/materialForm'
import { isSourceSaved, saveSource, type SourceSaveItem, type SourceSaveTarget } from './sourceSave'

withDefaults(defineProps<{
  attachable?: boolean
  defaultTarget?: SourceSaveTarget
}>(), {
  attachable: false,
  defaultTarget: 'library',
})

const emit = defineEmits<{
  attach: [text: string, accept: (ok: boolean) => void]
  close: []
}>()

const query = ref('')
const timeRange = ref<WebSearchTimeRange | ''>('')
const searching = ref(false)
const hits = ref<WebSearchHit[]>([])
const searchedQuery = ref('')
const searchedAt = ref('')
const provider = ref('')
const requestId = ref('')
const hint = ref('')
const selected = ref<WebSearchHit | null>(null)
const editorText = ref('')
const editorTruncated = ref(false)
const fetchedAt = ref('')
const extractedRequestId = ref('')
const extracting = ref(false)
const saving = ref<SourceSaveTarget | ''>('')
const materialKind = ref(materialKinds[0].key)
const copied = ref(false)
const queryInput = ref<HTMLInputElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
let disposed = false
let restoreEl: HTMLElement | null = null
let bodyLocked = false
let prevBodyOverflow = ''
let extractSeq = 0

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

function close(): void {
  emit('close')
}

function onDocKeydown(e: KeyboardEvent): void {
  if (e.defaultPrevented) return
  const panel = panelRef.value
  if (!panel) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopImmediatePropagation()
    close()
    return
  }
  if (e.key !== 'Tab') return
  const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0)
  if (!focusables.length) return
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const current = document.activeElement
  if (!panel.contains(current)) {
    e.preventDefault()
    e.stopImmediatePropagation()
    first.focus()
    return
  }
  if (e.shiftKey && current === first) {
    e.preventDefault()
    e.stopImmediatePropagation()
    last.focus()
    return
  }
  if (!e.shiftKey && current === last) {
    e.preventDefault()
    e.stopImmediatePropagation()
    first.focus()
    return
  }
  e.stopImmediatePropagation()
}

onMounted(() => {
  restoreEl = (document.activeElement as HTMLElement | null) ?? null
  document.addEventListener('keydown', onDocKeydown, true)
  prevBodyOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  bodyLocked = true
  void nextTick(() => {
    if (!disposed) queryInput.value?.focus()
  })
})

onBeforeUnmount(() => {
  disposed = true
  document.removeEventListener('keydown', onDocKeydown, true)
  if (bodyLocked) {
    document.body.style.overflow = prevBodyOverflow
    bodyLocked = false
  }
  restoreEl?.focus?.()
  restoreEl = null
})

async function search(): Promise<void> {
  const q = query.value.trim()
  if (q === '' || searching.value) return
  extractSeq++
  searching.value = true
  hint.value = ''
  try {
    const res = await runWebSearch({
      query: q,
      maxResults: 5,
      ...(timeRange.value ? { timeRange: timeRange.value } : {}),
    })
    if (disposed) return
    hits.value = res.results
    searchedQuery.value = res.query || q
    searchedAt.value = res.searchedAt
    provider.value = res.provider
    requestId.value = res.requestId ?? ''
    selected.value = null
    editorText.value = ''
    editorTruncated.value = false
    hint.value = res.results.length ? '' : '没有结果，换个词'
  } catch (err) {
    if (disposed) return
    hint.value = describeWebSearchError(err)
  } finally {
    if (!disposed) searching.value = false
  }
}

function pick(hit: WebSearchHit): void {
  extractSeq++
  selected.value = hit
  editorText.value = hit.content
  editorTruncated.value = hit.truncated
  fetchedAt.value = ''
  extractedRequestId.value = ''
  copied.value = false
  hint.value = ''
}

async function extract(): Promise<void> {
  const hit = selected.value
  if (!hit || extracting.value) return
  const seq = ++extractSeq
  const targetUrl = hit.url
  const startedText = editorText.value
  extracting.value = true
  hint.value = ''
  try {
    const res = await webExtract({ url: targetUrl })
    if (disposed || seq !== extractSeq || selected.value?.url !== targetUrl) return
    if (editorText.value !== startedText) {
      hint.value = '编辑中，未覆盖'
      return
    }
    if (res.title.trim()) selected.value = { ...hit, title: res.title.trim() }
    editorText.value = res.content
    editorTruncated.value = res.truncated
    fetchedAt.value = res.fetchedAt
    extractedRequestId.value = res.requestId ?? ''
  } catch (err) {
    if (disposed || seq !== extractSeq) return
    hint.value = describeWebSearchError(err)
  } finally {
    if (!disposed) extracting.value = false
  }
}

function itemForSave(): SourceSaveItem | null {
  const hit = selected.value
  const body = editorText.value.trim()
  if (!hit || body === '') return null
  return {
    title: hit.title,
    url: hit.url,
    content: body,
    query: searchedQuery.value || query.value.trim(),
    provider: provider.value || undefined,
    searchedAt: searchedAt.value || undefined,
    fetchedAt: fetchedAt.value || undefined,
    requestId: extractedRequestId.value || requestId.value || undefined,
    truncated: editorTruncated.value,
  }
}

const saveItem = computed(() => itemForSave())
const librarySaved = computed(() => {
  const item = saveItem.value
  return item ? isSourceSaved('library', item) : false
})
const materialSaved = computed(() => {
  const item = saveItem.value
  return item ? isSourceSaved('material', item, materialKind.value) : false
})

const ATTACH_MAX = 2000

function formattedAttachment(): string {
  const hit = selected.value
  const body = editorText.value.trim()
  if (!hit || body === '') return ''
  return `[网页资料·待核实]\n${hit.title}\n${hit.url}\n${body}`
}

function attach(): void {
  const text = formattedAttachment()
  if (text === '') return
  if (text.length > ATTACH_MAX) {
    hint.value = '摘录过长，请精简后附上'
    return
  }
  let accepted = false
  emit('attach', text, (ok: boolean) => {
    accepted = ok
  })
  if (accepted) {
    close()
  } else {
    hint.value = '超出字数，未附上'
  }
}

async function copyEditor(): Promise<void> {
  const text = editorText.value.trim()
  if (text === '') return
  try {
    await navigator.clipboard.writeText(text)
    if (!disposed) copied.value = true
  } catch {
    if (!disposed) hint.value = '复制失败'
  }
}

async function save(target: SourceSaveTarget): Promise<void> {
  const item = itemForSave()
  if (!item || saving.value) return
  saving.value = target
  hint.value = ''
  try {
    await saveSource(target, item, materialKind.value)
  } catch {
    if (disposed) return
    hint.value = '保存失败，草稿还在'
  } finally {
    if (!disposed) saving.value = ''
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] flex items-end justify-center bg-ink/35 p-3 sm:items-center" @click.self="close">
      <section
        ref="panelRef"
        role="dialog"
        aria-modal="true"
        aria-label="联网搜索"
        class="flex max-h-[92dvh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-line bg-paper shadow-pop"
      >
        <header class="flex items-center gap-2 border-b border-line px-4 py-2.5">
          <b class="min-w-0 flex-1 font-display text-lg font-medium text-ink">联网搜索</b>
          <span class="chip shrink-0 border border-warn/30 bg-warn/[0.06] text-warn">结果待核实</span>
          <button type="button" class="grid h-10 w-10 place-items-center rounded-lg text-ink-soft hover:bg-ink/[0.04] hover:text-ink" aria-label="关闭联网搜索" @click="close">
            <X class="h-5 w-5" />
          </button>
        </header>

        <div class="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2.5">
          <label for="web-search-q" class="sr-only">查询词</label>
          <input
            id="web-search-q"
            ref="queryInput"
            v-model="query"
            class="input h-10 min-w-0 flex-1"
            maxlength="500"
            placeholder="查询词"
            @keydown.enter.prevent="search"
          />
          <label for="web-search-range" class="sr-only">时间范围</label>
          <select id="web-search-range" v-model="timeRange" class="input h-10 w-28">
            <option value="">全部</option>
            <option value="day">近一天</option>
            <option value="week">近一周</option>
            <option value="month">近一月</option>
            <option value="year">近一年</option>
          </select>
          <button type="button" class="btn-ink h-10 disabled:opacity-40" :disabled="searching || !query.trim()" @click="search">
            <Search class="h-4 w-4" aria-hidden="true" />{{ searching ? '搜索中…' : '搜索' }}
          </button>
        </div>

        <p v-if="hint" class="px-4 pt-2 text-xs leading-6 text-warn" role="status">{{ hint }}</p>
        <p v-else-if="searchedAt" class="px-4 pt-2 text-xs leading-6 text-ink-faint">检索于 {{ searchedAt.slice(0, 10) }}</p>

        <div class="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain p-3">
          <article v-for="hit in hits" :key="hit.url" class="rounded-xl border p-3" :class="selected?.url === hit.url ? 'border-chinese/40 bg-chinese/[0.04]' : 'border-line'">
            <div class="flex flex-wrap items-baseline gap-2">
              <a
                class="min-w-0 break-words text-sm font-medium text-ink underline-offset-4 hover:underline"
                :href="hit.url"
                target="_blank"
                rel="noopener noreferrer"
              >{{ hit.title }}<ExternalLink class="ml-1 inline h-3 w-3" aria-hidden="true" /></a>
              <span class="chip shrink-0 border border-warn/30 text-warn">待核实</span>
            </div>
            <p class="mt-0.5 break-all text-2xs text-ink-faint">{{ hit.url }}</p>
            <p v-if="hit.publishedDate" class="mt-0.5 text-2xs text-ink-faint">{{ hit.publishedDate }}</p>
            <p class="mt-1 break-words text-xs leading-6 text-ink-soft">{{ hit.content.slice(0, 160) }}</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-8" @click="pick(hit)">选取</button>
            </div>
          </article>
        </div>

        <section v-if="selected" class="border-t border-line p-3" aria-label="来源内容">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="min-w-0 break-words text-sm font-medium text-ink">{{ selected.title }}</b>
            <span v-if="editorTruncated" class="chip border border-warn/30 text-warn">已截断</span>
            <button type="button" class="btn-ghost ml-auto h-8 disabled:opacity-40" :disabled="extracting" @click="extract">
              <FileText class="h-3.5 w-3.5" aria-hidden="true" />{{ extracting ? '抓取中…' : '抓取全文' }}
            </button>
          </div>
          <label for="web-source-editor" class="sr-only">来源内容（可编辑）</label>
          <textarea id="web-source-editor" v-model="editorText" rows="5" class="input mt-2 block resize-y !text-base" placeholder="来源内容（可编辑）" />
          <div class="mt-2.5 flex flex-wrap items-center gap-2">
            <button v-if="attachable" type="button" class="btn-ink h-9 disabled:opacity-40" :disabled="!editorText.trim()" @click="attach">附到草稿</button>
            <button type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="!editorText.trim()" @click="copyEditor">{{ copied ? '已复制' : '复制' }}</button>
            <button
              type="button"
              class="h-9 disabled:opacity-40"
              :class="defaultTarget === 'library' ? 'btn-ink' : 'btn-ghost'"
              :disabled="!editorText.trim() || saving !== '' || librarySaved"
              @click="save('library')"
            >{{ librarySaved ? '已存' : '存个人空间' }}</button>
            <span class="flex items-center gap-1.5">
              <label for="web-source-kind" class="text-xs text-ink-faint">类型</label>
              <select id="web-source-kind" v-model="materialKind" class="input h-9 w-28">
                <option v-for="k in materialKinds" :key="k.key" :value="k.key">{{ k.label }}</option>
              </select>
            </span>
            <button
              type="button"
              class="h-9 disabled:opacity-40"
              :class="defaultTarget === 'material' ? 'btn-ink' : 'btn-ghost'"
              :disabled="!editorText.trim() || saving !== '' || materialSaved"
              @click="save('material')"
            >{{ materialSaved ? '已存' : '存素材库' }}</button>
          </div>
        </section>
      </section>
    </div>
  </Teleport>
</template>
