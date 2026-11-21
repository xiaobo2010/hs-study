<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { Upload } from 'lucide-vue-next'
import { AdminResourceImportError, importAdminResources } from '@/api/adminResources'
import type { AdminResource, ImportResult } from '@/types/adminResources'
import AdminDrawer from './AdminDrawer.vue'
import { adminResourceError, isJsonObject, issueMessage, parseAdminJson } from './adminResourceSupport'

const props = defineProps<{ open: boolean; resource: AdminResource; label: string }>()
const emit = defineEmits<{ close: []; imported: [] }>()

const text = ref('')
const filename = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const reading = ref(false)
const pending = ref<'preview' | 'import' | null>(null)
const result = shallowRef<ImportResult | null>(null)
const approvedItems = shallowRef<unknown[] | null>(null)
const error = ref('')
const completed = ref(false)
const busy = computed(() => reading.value || pending.value !== null)
let fileSequence = 0

function invalidate() {
  result.value = null
  approvedItems.value = null
  error.value = ''
  completed.value = false
}

watch(() => props.open, () => {
  fileSequence++
  reading.value = false
  text.value = ''
  filename.value = ''
  invalidate()
})

async function loadFile(files: FileList | null) {
  if (!files?.length || pending.value !== null) return
  const request = ++fileSequence
  invalidate()
  text.value = ''
  filename.value = ''
  reading.value = false
  if (files.length !== 1) {
    error.value = '请一次选择一个 JSON 文件。'
    return
  }
  reading.value = true
  try {
    const file = files[0]
    const contents = await file.text()
    if (request !== fileSequence) return
    text.value = contents.replace(/^\uFEFF/, '')
    filename.value = file.name
  } catch {
    if (request === fileSequence) error.value = '无法读取文件，请重新选择或粘贴 JSON。'
  } finally {
    if (request === fileSequence) reading.value = false
  }
}

function onPick(event: Event) {
  const input = event.target as HTMLInputElement
  void loadFile(input.files)
  input.value = ''
}

function onInput() {
  filename.value = ''
  invalidate()
}

function parseItems(): unknown[] {
  const value = parseAdminJson(text.value)
  if (!isJsonObject(value) || !Array.isArray(value.items) || Object.keys(value).length !== 1) {
    throw new Error('文件或粘贴内容须为 {"items": [...]}，根对象只包含 items 数组。')
  }
  if (value.items.length > 500) throw new Error('每批最多 500 条资源。')
  return value.items
}

async function submit(dryRun: boolean) {
  if (busy.value || completed.value) return
  const previousApproval = approvedItems.value
  invalidate()
  let items: unknown[]
  if (dryRun) {
    try {
      items = parseItems()
    } catch (cause) {
      error.value = cause instanceof Error ? `无法预演：${cause.message}` : '无法解析 JSON。'
      return
    }
  } else {
    if (!previousApproval) return
    items = previousApproval
  }

  pending.value = dryRun ? 'preview' : 'import'
  try {
    const outcome = await importAdminResources(props.resource, items, dryRun)
    result.value = outcome
    if (outcome.errors.length > 0) return
    if (dryRun) approvedItems.value = items
    else {
      completed.value = true
      emit('imported')
    }
  } catch (cause) {
    if (cause instanceof AdminResourceImportError) result.value = cause.result
    error.value = adminResourceError(cause, dryRun ? '预演请求失败，请检查网络后重试。' : '无法确认导入结果，请重新预演后再试。')
  } finally {
    pending.value = null
  }
}

function close() {
  if (pending.value === null) emit('close')
}
</script>

<template>
  <AdminDrawer :open="open" :title="`导入${label}`" desc="先预演校验，再确认写入。每批最多 500 条。" @close="close">
    <div class="min-w-0 space-y-5">
      <div
        class="rounded-xl border border-dashed border-line bg-paper p-4 text-center"
        @dragover.prevent
        @drop.prevent="loadFile($event.dataTransfer?.files ?? null)"
      >
        <Upload class="mx-auto h-5 w-5 text-ink-faint" aria-hidden="true" />
        <p class="my-2 break-words text-sm text-ink-soft">{{ reading ? '正在读取文件…' : filename || '将 JSON 文件拖到这里' }}</p>
        <input ref="fileInput" type="file" accept=".json,application/json" hidden @change="onPick" />
        <button type="button" class="btn-ghost" :disabled="busy" @click="fileInput?.click()">选择文件</button>
      </div>

      <div>
        <label for="resource-import-json" class="label">或粘贴 JSON</label>
        <textarea
          id="resource-import-json"
          v-model="text"
          class="input max-w-full resize-y font-mono"
          rows="7"
          spellcheck="false"
          :disabled="busy"
          placeholder='{"items": [...]}'
          @input="onInput"
        />
      </div>

      <button type="button" class="btn-brand" :disabled="busy || !text.trim() || completed" @click="submit(true)">
        {{ pending === 'preview' ? '正在预演…' : approvedItems ? '重新预演' : '预演导入' }}
      </button>
      <p v-if="error" class="break-words text-sm text-danger" role="alert">{{ error }}</p>

      <section v-if="result" class="space-y-3 rounded-xl border border-line bg-paper p-4" aria-live="polite">
        <h3 class="font-display text-lg">{{ completed ? '导入完成' : approvedItems ? '预演通过' : '校验结果' }}</h3>
        <dl class="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div v-for="[name, count] in [['新增', result.created], ['更新', result.updated], ['跳过', result.skipped], ['错误', result.errors.length]]" :key="name">
            <dt class="text-xs text-ink-soft">{{ name }}</dt>
            <dd class="font-display text-xl tabular-nums">{{ count }}</dd>
          </div>
        </dl>
        <ul v-if="result.errors.length" class="max-h-60 list-disc space-y-2 overflow-y-auto pl-5 text-sm text-danger">
          <li v-for="(issue, index) in result.errors" :key="index" class="break-words">
            <strong>{{ typeof issue.index === 'number' ? `第 ${issue.index + 1} 行` : '整批' }}</strong>
            · {{ issueMessage(issue.code, issue.message || issue.code) }}
            <span v-if="issue.fields?.length || issue.itemId != null" class="block text-xs text-ink-soft">
              <template v-if="issue.fields?.length">字段：{{ issue.fields.join('、') }}</template>
              <template v-if="issue.itemId != null">{{ issue.fields?.length ? ' · ' : '' }}关联资源 #{{ issue.itemId }}</template>
            </span>
          </li>
        </ul>
        <p v-if="result.errors.length" class="text-xs text-ink-soft">行号按 items 中的条目顺序计数。本批未写入。</p>
        <template v-else-if="approvedItems">
          <p class="text-sm text-ink-soft">预演未写入数据。确认后将提交这 {{ approvedItems.length }} 条资源。</p>
          <button type="button" class="btn-brand" :disabled="busy" @click="submit(false)">确认正式导入</button>
        </template>
      </section>
      <p v-if="pending === 'import'" class="text-sm text-ink-soft" role="status">正在正式导入…</p>
    </div>
  </AdminDrawer>
</template>
