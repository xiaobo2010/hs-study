<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Save, Trash2 } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { deleteLibraryItem, updateLibraryItem, type LibraryDetail } from '@/api/library'
import { sameSession, sessionKey } from './sessionIdentity'
import { formatClock, joinTags, materialRecord, splitTags, type MaterialRecord } from './writingSpaces'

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

const record = computed<MaterialRecord | null>(() => materialRecord(props.item))

const title = ref('')
const content = ref('')
const themes = ref('')
const angles = ref('')
const source = ref('')
const note = ref('')

function applyDetail(detail: LibraryDetail) {
  const rec = materialRecord(detail)
  if (!rec) return
  title.value = rec.title
  content.value = rec.content
  themes.value = joinTags(rec.themes)
  angles.value = joinTags(rec.angles)
  source.value = rec.source
  note.value = rec.note
}

applyDetail(props.item)

watch(() => props.item, (next, prev) => {
  if (next?.id === prev?.id) return
  applyDetail(next)
  error.value = ''
  savedAt.value = ''
  deleteArmed.value = false
})

const dirty = computed(() => {
  const rec = record.value
  if (!rec) return false
  return title.value.trim() !== rec.title
    || content.value !== rec.content
    || joinTags(splitTags(themes.value)) !== joinTags(rec.themes)
    || joinTags(splitTags(angles.value)) !== joinTags(rec.angles)
    || source.value.trim() !== rec.source
    || note.value.trim() !== rec.note
})

const busy = ref(false)
const error = ref('')
const savedAt = ref('')
const deleteArmed = ref(false)

defineExpose({ dirty, busy })

async function save() {
  const rec = record.value
  if (!rec || busy.value || !dirty.value) return
  const nextTitle = title.value.trim()
  const nextContent = content.value.trim()
  const nextThemes = splitTags(themes.value)
  const nextAngles = splitTags(angles.value)
  if (!nextTitle) {
    error.value = '标题不能为空。'
    return
  }
  if (!nextContent) {
    error.value = '素材正文不能为空。'
    return
  }
  if (nextThemes.length > 50 || nextAngles.length > 50) {
    error.value = '主题或角度标签最多 50 个。'
    return
  }
  const gen = ++requestGen
  const owner = sessionKey()
  const id = props.item.id
  busy.value = true
  error.value = ''
  try {
    const detail = await updateLibraryItem(id, {
      title: nextTitle,
      content: nextContent,
      themes: nextThemes,
      angles: nextAngles,
      source: source.value.trim() || null,
      note: note.value.trim() || null,
    })
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，这次改动没有保存。'
      return
    }
    applyDetail(detail)
    emit('updated', detail)
    savedAt.value = detail.updatedAt
  } catch (cause) {
    if (stale(gen)) return
    if (identityDropped(owner)) {
      error.value = '账号已切换，这次改动没有保存。'
      return
    }
    if (cause instanceof ApiError && cause.status === 409) {
      error.value = '素材在别处改过，未保存以免覆盖。请重新打开后再改。'
    } else {
      error.value = cause instanceof Error ? cause.message : '保存失败，请重试。'
    }
  } finally {
    if (!stale(gen)) busy.value = false
  }
}

async function remove() {
  if (busy.value || !props.item.deletable) return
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
      <span class="chip border border-chinese/25 bg-chinese/[0.05] text-chinese">写作素材</span>
      <span v-if="record?.wenshuCardId" class="chip border border-warn/30 bg-warn/[0.06] text-warn">来自公开素材</span>
      <span v-if="record?.verification" class="chip border border-line text-ink-soft">{{ record.verification }}</span>
      <span class="ml-auto text-2xs text-ink-faint">更新于 {{ formatClock(item.updatedAt) }}</span>
    </div>

    <p v-if="!record" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      这条素材读不出正文，暂时不能编辑。可以删除它，或去素材库重新整理。
    </p>

    <template v-if="record">
      <div>
        <label for="material-title" class="label">标题</label>
        <input id="material-title" v-model="title" class="input" maxlength="80" :disabled="busy" />
      </div>
      <div>
        <label for="material-content" class="label">素材正文</label>
        <textarea id="material-content" v-model="content" class="input min-h-56 leading-7" :disabled="busy" />
      </div>
      <div class="grid gap-4 sm:grid-cols-2">
        <div>
          <label for="material-themes" class="label">主题</label>
          <input id="material-themes" v-model="themes" class="input" placeholder="用逗号分隔，例如 坚持，成长" :disabled="busy" />
        </div>
        <div>
          <label for="material-angles" class="label">角度</label>
          <input id="material-angles" v-model="angles" class="input" placeholder="用逗号分隔，例如 个人选择" :disabled="busy" />
        </div>
      </div>
      <div>
        <label for="material-source" class="label">来源</label>
        <input id="material-source" v-model="source" class="input" maxlength="200" :disabled="busy" />
      </div>
      <div>
        <label for="material-note" class="label">备注</label>
        <textarea id="material-note" v-model="note" class="input min-h-20 leading-6" maxlength="4000" :disabled="busy" />
      </div>
    </template>

    <p v-if="error" class="text-xs leading-6 text-danger" role="alert">{{ error }}</p>

    <button v-if="record" type="button" class="btn-ink min-h-11 w-full" :disabled="busy || !dirty" @click="save">
      <Save class="size-4" />{{ busy ? '保存中…' : '保存修改' }}
    </button>
    <p v-if="record && savedAt && !dirty && !error" class="text-xs text-success" role="status">已保存（{{ formatClock(savedAt) }}）</p>
    <p v-else-if="record && dirty && !error" class="text-xs text-ink-faint" role="status">有未保存的修改</p>

    <button v-if="item.deletable" type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="busy" @click="remove">
      <Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : '删除素材' }}
    </button>
  </div>
</template>
