export const DEFAULT_WORD_BOOK_ID = 'gaokao-3500'
export const DEFAULT_DAILY_NEW_WORDS = 20
export const MAX_QUEUE_LIMIT = 100
export const REVIEW_ROUND_FALLBACK = 20
export const DAILY_NEW_WORD_PRESETS = [0, 5, 10, 20, 30, 50, 100]

export interface WordPlanPrefs {
  bookId: string
  dailyNewWords: number
}

export type WordEntryKind = 'word' | 'phrase'
export type WordKindFilter = 'all' | WordEntryKind
export type WordOrderMode = 'queue' | 'alpha' | 'random'

export interface WordLike {
  id: string
  word: string
  meaning: string
}

const INFLECTION_MARKER = /【[^】]*(一般现在|过去式|过去分词|第三人称单数|单数|复数|比较级|最高级)[^】]*】/
const SINGLE_LETTER = /^[a-z]$/

export function normalizeSpelling(value: string): string {
  return value.normalize('NFKC').replace(/\s+/g, ' ').trim().toLowerCase()
}

function sharedPrefixLength(a: string, b: string): number {
  let i = 0
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1
  return i
}

export function entryKind(word: string, meaning: string): WordEntryKind {
  const head = word.trim()
  if (!/\s/.test(head)) return 'word'
  if (/[=/]/.test(head)) return 'word'
  if (INFLECTION_MARKER.test(meaning)) return 'word'
  const tokens = normalizeSpelling(head).split(' ')
  if (tokens.includes('modal')) return 'word'
  if (tokens.length === 2 && SINGLE_LETTER.test(tokens[1])) return 'word'
  if (tokens.length === 2 && sharedPrefixLength(tokens[0], tokens[1]) >= 6) return 'word'
  if (tokens.length >= 3 && tokens.every((token) => token[0] === tokens[0][0])) return 'word'
  return 'phrase'
}

export function spellingTarget(word: string, meaning: string): string {
  const head = word.trim()
  if (entryKind(head, meaning) === 'phrase') return normalizeSpelling(head)
  const primary = head.split(/[=/]/)[0].trim().split(/\s+/)[0] ?? head
  return normalizeSpelling(primary)
}

export function spellingAccepts(input: string, word: string, meaning: string): boolean {
  const given = normalizeSpelling(input)
  if (given === '') return false
  return given === normalizeSpelling(word) || given === spellingTarget(word, meaning)
}

export function fisherYates<T>(items: readonly T[], random: () => number = Math.random): T[] {
  const out = [...items]
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1))
    const swap = out[i]
    out[i] = out[j]
    out[j] = swap
  }
  return out
}

export function orderWordIds(items: readonly WordLike[], mode: WordOrderMode, random: () => number = Math.random): string[] {
  if (mode === 'alpha') {
    return [...items]
      .sort((a, b) => {
        const byWord = normalizeSpelling(a.word).localeCompare(normalizeSpelling(b.word), 'en')
        return byWord !== 0 ? byWord : a.id.localeCompare(b.id)
      })
      .map((item) => item.id)
  }
  if (mode === 'random') return fisherYates(items.map((item) => item.id), random)
  return items.map((item) => item.id)
}

export function kindOfItems(items: readonly WordLike[]): Map<string, WordEntryKind> {
  return new Map(items.map((item) => [item.id, entryKind(item.word, item.meaning)]))
}

export function visibleWordIds(
  items: readonly WordLike[],
  orderIds: readonly string[],
  filter: WordKindFilter,
): string[] {
  if (filter === 'all') return orderIds.filter((id) => items.some((item) => item.id === id))
  const kinds = kindOfItems(items)
  return orderIds.filter((id) => kinds.get(id) === filter)
}

export interface KindCounts {
  all: number
  word: number
  phrase: number
}

export function kindCounts(items: readonly WordLike[]): KindCounts {
  const counts: KindCounts = { all: items.length, word: 0, phrase: 0 }
  for (const item of items) counts[entryKind(item.word, item.meaning)] += 1
  return counts
}

export interface MeaningChoice {
  text: string
  correct: boolean
}

export function buildMeaningChoices(
  items: readonly { meaning: string }[],
  index: number,
  count = 4,
): MeaningChoice[] {
  const n = items.length
  if (!n || !items[index]) return []
  const picked = [index]
  for (let offset = 1; offset < n && picked.length < count; offset += 1) {
    const candidate = (index + offset) % n
    if (!picked.some((i) => items[i].meaning === items[candidate].meaning)) picked.push(candidate)
  }
  const rot = index % picked.length
  const ordered = [...picked.slice(rot), ...picked.slice(0, rot)]
  return ordered.map((i) => ({ text: items[i].meaning, correct: i === index }))
}

export function parseWordPlan(subjectScopes: unknown): WordPlanPrefs {
  const holder = subjectScopes as { english?: unknown } | null | undefined
  const english = (holder && typeof holder === 'object' ? holder.english : null) as Record<string, unknown> | null
  const rawBook = english && typeof english === 'object' ? english['wordBook'] : null
  const bookId = typeof rawBook === 'string' && rawBook.trim() !== '' ? rawBook.trim() : DEFAULT_WORD_BOOK_ID
  const rawDaily = english && typeof english === 'object' ? english['dailyNewWords'] : null
  let dailyNewWords = DEFAULT_DAILY_NEW_WORDS
  if (typeof rawDaily === 'number' && Number.isInteger(rawDaily) && rawDaily >= 0) {
    dailyNewWords = Math.min(rawDaily, MAX_QUEUE_LIMIT)
  }
  return { bookId, dailyNewWords }
}

export function queueLimitForPlan(dailyNewWords: number): number {
  if (!Number.isFinite(dailyNewWords) || dailyNewWords <= 0) return REVIEW_ROUND_FALLBACK
  return Math.min(Math.round(dailyNewWords), MAX_QUEUE_LIMIT)
}
