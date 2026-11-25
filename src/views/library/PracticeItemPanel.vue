<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ExternalLink, Pencil, RefreshCw, Save, Trash2 } from 'lucide-vue-next'
import { RouterLink } from 'vue-router'
import { ApiError } from '@/api/client'
import { deleteLibraryItem, fetchLibraryItem, type LibraryDetail, type WritingPracticeKind } from '@/api/library'
import { saveWritingPractice } from '@/api/writingPractice'
import { sameSession, sessionKey } from './sessionIdentity'
import { formatClock, kindMeta, normalizePurpose, outlineHref, practiceKindLabels } from './writingSpaces'

const props = defineProps<{ item: LibraryDetail }>()

const emit = defineEmits<{
  updated: [item: LibraryDetail]
  deleted: [id: string]
}>()

let requestGen = 0
let alive = true

onBeforeUnmount(() => {
  alive = false
  requestGen++
})

function stale(gen: number): boolean {
  return !alive || gen !== requestGen
}

function identityDropped(owner: string): boolean {
  return !sameSession(owner)
}

const payload = computed(() => {
  const raw = props.item.payload ?? {}
  return {
    kind: normalizePurpose(raw.kind),
    content: typeof raw.content === 'string' ? raw.content : '',
    source: typeof raw.source === 'string' ? raw.source : '',
    metadata: raw.metadata && typeof raw.metadata === 'object' ? raw.metadata as Record<string, unknown> : {},
  }
})

const purpose = computed<WritingPracticeKind | null>(() => normalizePurpose(props.item.purpose) ?? payload.value.kind)
const isOutline = computed(() => purpose.value === 'outline')
const known = computed(() => purpose.value !== null && payload.value.content.length > 0)

const title = ref(props.item.title)
const content = ref(payload.value.content)
const busy = ref(false)
const error = ref('')
const conflict = ref(false)
const savedAt = ref('')
const deleteArmed = ref(false)
const reloading = ref(false)

const titleChanged = computed(() => title.value.trim() !== props.item.title)
const contentChanged = computed(() => !isOutline.value && content.value !== payload.value.content)
const dirty = computed(() => titleChanged.value || contentChanged.value)

const mapHref = computed(() => {
  if (props.item.href.includes('practice=')) return props.item.href
  return outlineHref(props.item.id)
})

function resetFrom(item: LibraryDetail) {
  title.value = item.title
  const raw = item.payload ?? {}
  content.value = typeof raw.content === 'string' ? raw.content : ''
  error.value = ''
  conflict.value = false
  savedAt.value = ''
  deleteArmed.value = false
}

async function save() {
  if (busy.value || reloading.value || !known.value) return
  const nextTitle = title.value.trim()
  const nextContent = isOutline.value ? payload.value.content : content.value
  if (!nextTitle) {
    error.value = '标题不能为空。'
    return
  }
  if (!nextContent.trim()) {
    error.value = '正文不能为空。'
    return
  }
  if (nextContent.length > 100000) {
    error.value = '正文太长了，最多 10 万字，请拆开保存。'
    return
  }
  if (!dirty.value) {
    error.value = ''
    return
  }
  const gen = ++requestGen
  const owner = sessionKey()
  busy.value = true
  error.value = ''
  conflict.value = false
  try {
    const result = await saveWritingPractice({
      id: props.item.id,
      title: nextTitle,
      kind: payload.value.kind!,
      content: nextContent,
      source: payload.value.source || undefined,
      metadata: payload.value.metadata,
      updatedAt: props.item.updatedAt,
    })
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，这次改动没有保存。'
      return
    }
    const updated: LibraryDetail = {
      ...props.item,
      title: result.title,
      updatedAt: result.updatedAt,
      summary: result.content.slice(0, 180),
      payload: { kind: result.kind, content: result.content, source: result.source, metadata: result.metadata },
    }
    title.value = result.title
    content.value = result.content
    savedAt.value = result.updatedAt
    emit('updated', updated)
  } catch (cause) {
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，这次改动没有保存。'
      return
    }
    if (cause instanceof ApiError && cause.status === 409) {
      conflict.value = true
      error.value = '这条练习在别处被改过，为避免覆盖没有保存。可以重新载入最新内容，或先把你的稿子复制走。'
    } else {
      error.value = cause instanceof Error ? cause.message : '保存失败，请重试。'
    }
  } finally {
    if (!stale(gen)) busy.value = false
  }
}

async function reloadLatest() {
  if (reloading.value || busy.value) return
  if (dirty.value && !window.confirm('重新载入会丢掉当前没保存的修改，确定吗？')) return
  const gen = ++requestGen
  const owner = sessionKey()
  const titleSnapshot = title.value
  const contentSnapshot = content.value
  reloading.value = true
  try {
    const fresh = await fetchLibraryItem(props.item.id)
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，没有重新载入。'
      return
    }
    const touched = title.value !== titleSnapshot || content.value !== contentSnapshot
    if (!touched) resetFrom(fresh)
    emit('updated', fresh)
  } catch (cause) {
    if (stale(gen)) return
    if (identityDropped(owner)) return
    error.value = cause instanceof Error ? cause.message : '重新载入失败，请重试。'
  } finally {
    if (!stale(gen)) reloading.value = false
  }
}

async function remove() {
  if (busy.value || reloading.value || !props.item.deletable) return
  if (!deleteArmed.value) {
    deleteArmed.value = true
    return
  }
  const gen = ++requestGen
  const owner = sessionKey()
  const id = props.item.id
  busy.value = true
  error.value = ''
  try {
    await deleteLibraryItem(id)
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，这次删除结果不再回写。'
      return
    }
    emit('deleted', id)
  } catch (cause) {
    if (stale(gen)) return
    if (identityDropped(owner)) return
    error.value = cause instanceof Error ? cause.message : '删除失败，请重试。'
    deleteArmed.value = false
  } finally {
    if (!stale(gen)) busy.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="chip border border-chinese/25 bg-chinese/[0.05] text-chinese">{{ purpose ? practiceKindLabels[purpose] : '写作练习' }}</span>
      <span class="chip border border-line text-ink-soft">{{ kindMeta[item.kind].label }}</span>
      <span v-if="isOutline" class="chip border border-warn/30 bg-warn/[0.06] text-warn">导图同步</span>
      <span class="ml-auto text-2xs text-ink-faint">更新于 {{ formatClock(item.updatedAt) }}</span>
    </div>

    <p v-if="!known" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      这条练习的正文格式无法识别，暂时不能编辑，避免写坏数据。可以删除它，或回到来源页面重新保存。
    </p>

    <div v-if="known">
      <label for="practice-title" class="label">标题</label>
      <input id="practice-title" v-model="title" class="input" maxlength="80" :disabled="busy || reloading" />
    </div>

    <div v-if="known && isOutline">
      <p class="label">大纲导图</p>
      <p class="rounded-xl bg-ink/[0.03] p-3.5 text-sm leading-7 text-ink-soft">
        大纲正文跟着导图走，直接改文字会让导图和正文对不上，所以这里只改标题。要调整内容去导图里编辑。
      </p>
      <RouterLink :to="mapHref" class="btn-brand mt-3 flex min-h-11 w-full"><ExternalLink class="size-4" />打开导图编辑</RouterLink>
      <pre class="mt-3 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-paper p-3 font-body text-xs leading-6 text-ink-soft">{{ payload.content }}</pre>
    </div>

    <div v-else-if="known">
      <label for="practice-content" class="label">正文</label>
      <textarea id="practice-content" v-model="content" class="input min-h-56 leading-7" :disabled="busy || reloading" spellcheck="false" />
      <p class="mt-1 text-2xs text-ink-faint">{{ content.length }} 字</p>
    </div>

    <dl v-if="known && payload.source" class="grid grid-cols-1 gap-3 border-y border-line py-4 text-xs">
      <div><dt class="text-ink-faint">来源</dt><dd class="mt-1 break-words text-ink">{{ payload.source }}</dd></div>
    </dl>

    <p v-if="error" class="text-xs leading-6 text-danger" role="alert">{{ error }}</p>

    <div v-if="known" class="flex flex-wrap gap-2">
      <button type="button" class="btn-ink min-h-11 flex-1" :disabled="busy || reloading || !dirty" @click="save">
        <Save class="size-4" />{{ busy ? '保存中…' : savedAt && !dirty ? '已保存' : '保存修改' }}
      </button>
      <button v-if="conflict" type="button" class="btn-ghost min-h-11" :disabled="reloading || busy" @click="reloadLatest"><RefreshCw class="size-4" />{{ reloading ? '载入中…' : '载入最新' }}</button>
      <button v-else type="button" class="btn-ghost min-h-11" :disabled="reloading || busy" @click="reloadLatest"><RefreshCw class="size-4" />重新载入</button>
    </div>
    <p v-if="savedAt && !dirty && !error" class="text-xs text-success" role="status">已保存（{{ formatClock(savedAt) }}）</p>
    <p v-else-if="dirty && !error" class="text-xs text-ink-faint" role="status">有未保存的修改</p>

    <button v-if="item.deletable" type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="busy || reloading" @click="remove">
      <Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : '删除练习' }}
    </button>
    <p v-if="!item.renamable && known" class="text-xs leading-6 text-ink-faint"><Pencil class="mr-1 inline size-3" aria-hidden="true" />这条资源不允许改标题。</p>
  </div>
</template>
