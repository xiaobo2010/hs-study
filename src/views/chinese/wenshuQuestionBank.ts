export interface QuestionBankItem {
  id: string
  year: string
  region?: string
  type?: string
  material?: string
  keywords?: string[]
  angles?: string[]
  tips?: string
  mother?: string
}

export interface QuestionBankFilters {
  group?: string
  year?: string
  keyword?: string
}

export interface QuestionBankFilterOptions<T extends QuestionBankItem> {
  groupOf?: (item: T) => string
  pinnedId?: string
}

export function questionIdFromQuery(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

export function normalizeQuestionText(value: unknown): string {
  return String(value ?? '').replace(/\s+/g, ' ').trim()
}

export function questionPromptExcerpt(item: QuestionBankItem, max = 96): string {
  const text = normalizeQuestionText(item.material)
  if (!text) return '未命名题目'
  return text.length > max ? `${text.slice(0, max)}……` : text
}

export function questionPreviewExcerpt(item: QuestionBankItem, max = 320): string {
  const text = normalizeQuestionText(item.material)
  if (!text) return '（还没有材料）'
  return text.length > max ? `${text.slice(0, max)}……` : text
}

export function questionSearchText(item: QuestionBankItem): string {
  return normalizeQuestionText([
    item.year,
    item.region,
    item.type,
    item.material,
    ...(item.keywords ?? []),
    ...(item.angles ?? []),
    item.tips,
    item.mother,
  ].filter(Boolean).join(' ')).toLowerCase()
}

export function questionMatchesKeyword(item: QuestionBankItem, keyword: string): boolean {
  const query = normalizeQuestionText(keyword).toLowerCase()
  if (!query) return true
  return questionSearchText(item).includes(query)
}

export function filterQuestionBank<T extends QuestionBankItem>(
  items: readonly T[],
  filters: QuestionBankFilters,
  options: QuestionBankFilterOptions<T> = {},
): T[] {
  const group = filters.group ?? ''
  const year = filters.year ?? ''
  const keyword = filters.keyword ?? ''
  const groupOf = options.groupOf ?? ((item: T) => item.type ?? '')
  const pinnedId = options.pinnedId ?? ''

  const matched = items.filter((item) => {
    if (group && groupOf(item) !== group) return false
    if (year && String(item.year) !== year) return false
    return questionMatchesKeyword(item, keyword)
  })

  if (!pinnedId || matched.some((item) => item.id === pinnedId)) return matched
  const pinned = items.find((item) => item.id === pinnedId)
  return pinned ? [pinned, ...matched] : matched
}
