<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { ErrorState, Skeleton } from 'xiaobo-ui'
import { fetchAdminResource, updateAdminResource } from '@/api/adminResources'
import { ApiError } from '@/api/client'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrJsonText } from '@/lib/ocr-text'
import type { AdminResource, ResourceDetails, ResourcePatches } from '@/types/adminResources'
import AdminDrawer from './AdminDrawer.vue'
import { formatDateTime } from './format'
import {
  adminResourceError, isJsonObject, jsonText, kinds, labelOf, parseAdminJson, subjects, verification,
} from './adminResourceSupport'

const props = defineProps<{ id: number | null; resource: AdminResource; label: string }>()
const emit = defineEmits<{ close: []; saved: [] }>()

type Detail = ResourceDetails[AdminResource]
type Field = {
  key: string
  label: string
  type?: 'json' | 'textarea' | 'difficulty' | 'status' | 'ids'
  required?: boolean
  maxLength?: number
  hint?: string
  accepts?: (value: unknown) => boolean
}

const isObjectOrNull = (value: unknown) => value === null || isJsonObject(value)
const isListOrNull = (itemCheck: (value: unknown) => boolean) =>
  (value: unknown) => value === null || (Array.isArray(value) && value.every(itemCheck))

const groups: Record<AdminResource, Field[]> = {
  library: [
    { key: 'difficulty', label: '难度', type: 'difficulty' },
    { key: 'verificationStatus', label: '核验状态', type: 'status' },
    { key: 'knowledgePointIds', label: '关联知识点 ID', type: 'ids', hint: '用逗号、顿号或空格分隔。留空移除全部关联。' },
    { key: 'stem', label: '题干', type: 'json', accepts: isObjectOrNull, hint: 'JSON 对象或 null。' },
    { key: 'answer', label: '答案', type: 'json', accepts: isObjectOrNull, hint: 'JSON 对象或 null。' },
    { key: 'explanation', label: '解析', type: 'json', accepts: isObjectOrNull, hint: 'JSON 对象或 null。' },
  ],
  words: [
    { key: 'headword', label: '词头', required: true, maxLength: 128 },
    { key: 'phonetic', label: '音标', maxLength: 128 },
    { key: 'level', label: '等级', maxLength: 32 },
    { key: 'definitions', label: '释义', type: 'json', accepts: isListOrNull(isJsonObject), hint: 'JSON 对象数组或 null。' },
    { key: 'example', label: '例句', type: 'json', accepts: isObjectOrNull, hint: 'JSON 对象或 null。' },
    {
      key: 'collocations', label: '搭配', type: 'json', hint: 'JSON 字符串数组或 null。',
      accepts: isListOrNull((item) => typeof item === 'string'),
    },
    {
      key: 'confusions', label: '易混词', type: 'json', hint: '由字符串或对象组成的 JSON 数组，也可为 null。',
      accepts: isListOrNull((item) => typeof item === 'string' || isJsonObject(item)),
    },
  ],
  'knowledge-points': [
    { key: 'name', label: '名称', required: true, maxLength: 255 },
    { key: 'parentCode', label: '父级编码', maxLength: 64, hint: '留空解除父级关系。' },
    { key: 'description', label: '描述', type: 'textarea', maxLength: 32_000 },
  ],
}

const fields = computed(() => groups[props.resource])
const detail = shallowRef<Detail | null>(null)
const draft = ref<Record<string, string>>({})
const baseline = shallowRef<Record<string, string>>({})
const fieldErrors = ref<Record<string, string>>({})
const loading = ref(false)
const saving = ref(false)
const loadError = ref('')
const saveError = ref('')
const saved = ref(false)
const conflict = ref(false)
let sequence = 0

const dirty = computed(() => fields.value.some(({ key }) => draft.value[key] !== baseline.value[key]))
const regularFields = computed(() => fields.value.filter((field) => field.type !== 'json'))
const jsonFields = computed(() => fields.value.filter((field) => field.type === 'json'))

const metadata = computed(() => {
  const item = detail.value
  if (item && 'stem' in item) {
    return [
      ['学科', labelOf(subjects, item.subject)], ['类型', labelOf(kinds, item.kind)],
      ['来源类型', item.sourceType], ['源键', item.sourceKey ?? '—'], ['版本', `v${item.version}`],
      ['创建者 ID', item.createdBy ?? '—'], ['创建时间', formatDateTime(item.createdAt)],
      ['最近修改', formatDateTime(item.updatedAt)],
    ]
  }
  if (item && 'code' in item) {
    return [['学科', labelOf(subjects, item.subject)], ['编码', item.code], ['父级 ID', item.parentId ?? '—']]
  }
  return []
})

function setDetail(item: Detail) {
  const values: Record<string, string> = {}
  for (const field of fields.value) {
    const value = item[field.key as keyof typeof item] as unknown
    values[field.key] = field.type === 'json' ? jsonText(value ?? null)
      : Array.isArray(value) ? value.join(', ') : String(value ?? '')
  }
  detail.value = item
  draft.value = { ...values }
  baseline.value = values
}

async function load() {
  const request = ++sequence
  const { id, resource } = props
  if (id === null) return
  loading.value = true
  loadError.value = ''
  try {
    const item = await fetchAdminResource(resource, id)
    if (request !== sequence) return
    setDetail(item)
    fieldErrors.value = {}
    saveError.value = ''
    conflict.value = false
  } catch (cause) {
    if (request === sequence) loadError.value = adminResourceError(cause, '详情加载失败，请检查网络后重试。')
  } finally {
    if (request === sequence) loading.value = false
  }
}

watch(() => [props.id, props.resource], () => {
  detail.value = null
  saved.value = false
  loadError.value = ''
  saveError.value = ''
  fieldErrors.value = {}
  conflict.value = false
  void load()
}, { immediate: true })

function parseField(field: Field, text: string): unknown {
  if (field.type === 'json') {
    const value = parseAdminJson(text)
    if (!field.accepts?.(value)) throw new Error(field.hint)
    return value
  }
  if (field.type === 'ids') {
    const ids = text.split(/[\s,，、]+/).filter(Boolean)
    if (ids.length > 500) throw new Error('最多填写 500 个 ID。')
    if (ids.some((id) => !/^\d+$/.test(id) || Number(id) < 1 || Number(id) > 2_147_483_647)) {
      throw new Error('每个知识点 ID 必须是 1 至 2147483647 的整数。')
    }
    return ids.map(Number)
  }
  if (field.type === 'difficulty') return Number(text)
  const value = field.type === 'textarea' ? text : text.trim()
  if (field.required && value === '') throw new Error(`请填写${field.label}。`)
  return value === '' ? null : value
}

function canonical(value: unknown): string {
  return JSON.stringify(value, (_key, item: unknown) => {
    if (!isJsonObject(item)) return item
    return Object.fromEntries(Object.keys(item).sort().map((key) => [key, item[key]]))
  })
}

function formatField(field: Field) {
  try {
    draft.value[field.key] = jsonText(parseField(field, draft.value[field.key]))
    delete fieldErrors.value[field.key]
  } catch (cause) {
    fieldErrors.value[field.key] = cause instanceof Error ? cause.message : '无法解析 JSON。'
  }
}

function appendStem(text: string) {
  if (saving.value || loading.value || conflict.value || props.resource !== 'library') return
  try {
    draft.value.stem = appendOcrJsonText(draft.value.stem, text)
    delete fieldErrors.value.stem
  } catch (cause) {
    fieldErrors.value.stem = cause instanceof Error ? cause.message : '请先检查题干 JSON 格式。'
  }
}

const stemOcrReady = computed(() => {
  try {
    appendOcrJsonText(draft.value.stem ?? 'null', '')
    return true
  } catch {
    return false
  }
})

function close() {
  if (!saving.value) emit('close')
}

async function save() {
  const { id, resource } = props
  const item = detail.value
  if (id === null || !item || saving.value || conflict.value) return
  saved.value = false
  saveError.value = ''
  fieldErrors.value = {}
  const patch: Record<string, unknown> = {}
  for (const field of fields.value) {
    const text = draft.value[field.key]
    if (text === baseline.value[field.key]) continue
    try {
      const value = parseField(field, text)
      const oldValue = item[field.key as keyof typeof item]
      if (canonical(value) !== canonical(oldValue)) patch[field.key] = value
    } catch (cause) {
      fieldErrors.value[field.key] = cause instanceof Error ? cause.message : '输入值无效。'
    }
  }
  const firstError = Object.keys(fieldErrors.value)[0]
  if (firstError) {
    void nextTick(() => {
      for (const key of Object.keys(fieldErrors.value)) {
        const details = document.getElementById(`resource-edit-${key}`)?.closest('details')
        if (details) details.open = true
      }
      document.getElementById(`resource-edit-${firstError}`)?.focus()
    })
    return
  }
  if (Object.keys(patch).length === 0) {
    saveError.value = '内容没有变化，无需保存。'
    return
  }
  if ('version' in item) patch.expectedVersion = item.version
  saving.value = true
  try {
    const updated = await updateAdminResource(resource, id, patch as ResourcePatches[AdminResource])
    setDetail(updated)
    saved.value = true
    emit('saved')
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409 && cause.code === 'library_version_conflict'
    saveError.value = adminResourceError(cause, '无法确认保存结果，请检查网络后重新加载条目。')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AdminDrawer :open="id !== null" :title="`${label}详情`" :desc="id !== null ? `资源 ID ${id}` : undefined" @close="close">
    <ErrorState v-if="loadError && !detail" title="无法加载详情" :desc="loadError" @retry="load" />
    <Skeleton v-else-if="loading && !detail" :lines="4" role="status" aria-label="正在加载详情" />
    <form v-else-if="detail" class="min-w-0 space-y-5" novalidate @submit.prevent="save">
      <dl v-if="metadata.length" class="grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl border border-line bg-paper p-4 text-xs">
        <div v-for="[name, value] in metadata" :key="name" class="min-w-0">
          <dt class="text-ink-faint">{{ name }}</dt>
          <dd class="mt-0.5 break-words text-ink-soft">{{ value }}</dd>
        </div>
      </dl>
      <fieldset :disabled="saving || loading" class="min-w-0 space-y-4">
        <legend class="mb-3 font-display text-lg text-ink">编辑字段</legend>
        <div v-for="field in regularFields" :key="field.key">
          <label class="label" :for="`resource-edit-${field.key}`">{{ field.label }}</label>
          <select v-if="field.type === 'difficulty'" :id="`resource-edit-${field.key}`" v-model="draft[field.key]" class="input">
            <option value="1">1</option><option value="2">2</option><option value="3">3</option>
          </select>
          <select v-else-if="field.type === 'status'" :id="`resource-edit-${field.key}`" v-model="draft[field.key]" class="input">
            <option v-for="(status, key) in verification" :key="key" :value="key">{{ status.label }}</option>
          </select>
          <textarea
            v-else-if="field.type === 'textarea'"
            :id="`resource-edit-${field.key}`"
            v-model="draft[field.key]"
            :maxlength="field.maxLength"
            class="input"
            rows="5"
          />
          <input
            v-else
            :id="`resource-edit-${field.key}`"
            v-model="draft[field.key]"
            :maxlength="field.maxLength"
            :required="field.required"
            :aria-invalid="Boolean(fieldErrors[field.key])"
            :aria-describedby="field.hint || fieldErrors[field.key] ? `resource-hint-${field.key}` : undefined"
            class="input"
            @input="delete fieldErrors[field.key]"
          />
          <p v-if="field.hint || fieldErrors[field.key]" :id="`resource-hint-${field.key}`" class="mt-1 text-xs" :class="fieldErrors[field.key] ? 'text-danger' : 'text-ink-faint'">
            {{ fieldErrors[field.key] || field.hint }}
          </p>
        </div>

        <div v-if="jsonFields.length" class="space-y-2 pt-2">
          <p class="text-xs font-medium text-ink-soft">JSON 字段</p>
          <details
            v-for="field in jsonFields"
            :key="field.key"
            class="rounded-xl border border-line bg-paper"
          >
            <summary class="cursor-pointer break-words px-3 py-2 text-sm font-medium text-ink">
              {{ field.label }}<span v-if="fieldErrors[field.key]" class="ml-2 text-xs text-danger">格式有误</span>
            </summary>
            <div class="space-y-2 p-3 pt-1">
              <label class="sr-only" :for="`resource-edit-${field.key}`">{{ field.label }} JSON</label>
              <p :id="`resource-hint-${field.key}`" class="text-xs text-ink-faint">{{ field.hint }}</p>
              <textarea
                :id="`resource-edit-${field.key}`"
                v-model="draft[field.key]"
                class="input max-w-full resize-y font-mono"
                spellcheck="false"
                rows="6"
                :aria-invalid="Boolean(fieldErrors[field.key])"
                :aria-describedby="`resource-hint-${field.key}${fieldErrors[field.key] ? ` resource-error-${field.key}` : ''}`"
                @input="delete fieldErrors[field.key]"
              />
              <template v-if="field.key === 'stem'">
                <OcrInput :target-key="`${resource}:${id}:${sequence}`" :disabled="saving || loading || conflict || !stemOcrReady" @recognized="appendStem" />
                <p class="text-xs leading-6 text-ink-soft">识别文字只追加到 stem.text，保留题干中的其他字段。{{ !stemOcrReady ? '请先修正 JSON 格式。' : '保存前请校对。' }}</p>
              </template>
              <p v-if="fieldErrors[field.key]" :id="`resource-error-${field.key}`" class="break-words text-xs text-danger" role="alert">{{ fieldErrors[field.key] }}</p>
              <button type="button" class="btn-ghost" @click="formatField(field)">格式化</button>
            </div>
          </details>
        </div>
      </fieldset>

      <p v-if="saveError" class="rounded-xl border border-danger/30 bg-danger/[0.06] p-3 text-sm text-danger" role="alert">{{ saveError }}</p>
      <p v-if="loadError" class="text-sm text-danger" role="alert">{{ loadError }}</p>
      <p v-if="saved && !dirty" class="text-sm text-success" role="status">修改已保存。</p>
      <div class="flex flex-wrap gap-2 border-t border-line pt-4">
        <button v-if="conflict" type="button" class="btn-brand h-auto min-h-10 py-2" :disabled="loading" @click="load">
          {{ loading ? '正在加载…' : '重新加载并放弃未保存的修改' }}
        </button>
        <button v-else type="submit" class="btn-brand" :disabled="!dirty || saving">{{ saving ? '保存中…' : '保存修改' }}</button>
        <button type="button" class="btn-ghost" :disabled="saving" @click="close">关闭</button>
      </div>
    </form>
  </AdminDrawer>
</template>
