import { shallowRef, ref } from 'vue'
import { ApiError } from '@/api/client'
import type { CursorPage } from '@/types/admin'
import type { CursorParams, JsonObject, VerificationStatus } from '@/types/adminResources'

export const subjects = { chinese: '语文', math: '数学', english: '英语' }
export const kinds = { dictation: '默写', context: '情境默写', exercise: '练习题' }
export const verification = {
  pending: { label: '待核验', tone: 'warn' },
  verified: { label: '已核验', tone: 'success' },
  failed: { label: '未通过', tone: 'danger' },
} as const satisfies Record<VerificationStatus, { label: string; tone: string }>

const messages: Record<string, string> = {
  forbidden: '当前账户无权执行此操作。',
  owner_required: '此操作需要管理员权限。',
  validation_error: '请求参数未通过校验，请检查筛选条件或输入字段。',
  library_empty_diff: '内容没有变化，无需保存。',
  library_version_conflict: '此条目已被其他操作更新。请重新加载最新版本，核对内容后再保存。',
  invalid_import_item: '资源字段不完整、格式不符或包含未知字段。',
  invalid_import_items: '部分资源格式有误，请按下方提示修正。',
  library_import_conflict: '导入批次存在冲突，请核对错误明细。',
  library_integrity_conflict: '部分题目与关联资源不匹配，请核对错误明细。',
  duplicate_import_item: '同一资源在本批次中重复出现。',
  ambiguous_legacy_match: '源键匹配到多个旧条目。',
  invalid_context_prompt: '情境题提示须包含篇目名称与八个下划线。',
  context_answer_mismatch: '情境题答案须出现在对应篇目的默写原文中。',
  invalid_dictation_source: '默写条目须包含篇目标题与原文。',
  resource_write_conflict: '数据已变化或存在重复条目，请核对后重试。',
  resource_export_too_large: '导出结果超过服务限制，请缩小筛选范围后重试。',
  http_413: '数据量超过服务限制，请缩小筛选范围或拆分批次后重试。',
  knowledge_parent_not_found: '找不到指定的父级知识点。',
  knowledge_parent_cycle: '指定父级会形成循环关系。',
  knowledge_subject_conflict: '编码对应的已有知识点属于其他学科。',
  content_not_found: '找不到这条内容。',
  word_not_found: '找不到这个词汇条目。',
  knowledge_point_not_found: '找不到这个知识点。',
}

export function issueMessage(code: string, fallback = code) {
  return Object.prototype.hasOwnProperty.call(messages, code) ? messages[code] : fallback
}

export function adminResourceError(error: unknown, fallback: string) {
  if (error instanceof ApiError) {
    return issueMessage(error.code, error.message)
  }
  return fallback
}

export function labelOf(labels: Record<string, string>, value: string) {
  return Object.prototype.hasOwnProperty.call(labels, value) ? labels[value] : value
}

export function isJsonObject(value: unknown): value is JsonObject {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export function jsonText(value: unknown) {
  return JSON.stringify(value, null, 2)
}

export function parseAdminJson(text: string): unknown {
  return JSON.parse(text.replace(/^\uFEFF/, ''), (_key, value: unknown) => {
    if (typeof value === 'number' && !Number.isFinite(value)) throw new Error('数字超出可表示范围。')
    return value
  })
}

export function useAdminResourcePages<T, Q extends object>(
  fetchPage: (query: Q & CursorParams) => Promise<CursorPage<T>>,
  initialQuery: Q,
) {
  const rows = shallowRef<T[]>([])
  const query = shallowRef(initialQuery)
  const loading = ref(true)
  const error = shallowRef<unknown>(null)
  const nextCursor = ref<string | null>(null)
  const page = ref(1)
  const cursors: (string | undefined)[] = [undefined]
  let sequence = 0

  async function load(index: number, cursor: string | undefined) {
    const request = ++sequence
    page.value = index + 1
    loading.value = true
    error.value = null
    rows.value = []
    nextCursor.value = null
    try {
      const result = await fetchPage({ ...query.value, cursor })
      if (request !== sequence) return
      rows.value = result.items
      nextCursor.value = result.nextCursor
    } catch (cause) {
      if (request === sequence) error.value = cause
    } finally {
      if (request === sequence) loading.value = false
    }
  }

  function apply(filters: Q) {
    query.value = filters
    cursors.length = 1
    return load(0, undefined)
  }

  function next() {
    if (loading.value || nextCursor.value === null) return
    const index = page.value
    cursors.splice(index, cursors.length - index, nextCursor.value)
    void load(index, cursors[index])
  }

  function previous() {
    if (!loading.value && page.value > 1) void load(page.value - 2, cursors[page.value - 2])
  }

  return {
    rows, query, loading, error, nextCursor, page, apply, next, previous,
    reload: () => load(page.value - 1, cursors[page.value - 1]),
  }
}
