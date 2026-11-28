export type DictationGenreClass = 'prose' | 'poetry' | 'composite'

export interface DictationCatalogEntry {
  piece: string
  author: string
  volume: string
  module: string
  unit: string
  lesson: string
  genreClass: DictationGenreClass
}

export interface DictationLessonGroup {
  unit: string
  lesson: string
  entries: DictationCatalogEntry[]
}

export interface DictationVolumeGroup {
  volume: string
  lessons: DictationLessonGroup[]
}

export const TEXTBOOK_VOLUMES = [
  '必修上册',
  '必修下册',
  '选择性必修上册',
  '选择性必修中册',
  '选择性必修下册',
] as const
export const EXTENSION_VOLUME = '课标拓展'
export const FALLBACK_VOLUME = '综合'
export const RECITAL_SECTION = '古诗词诵读'

export const GENRE_CLASS_LABELS: Record<DictationGenreClass, string> = {
  prose: '古文',
  poetry: '古诗词',
  composite: '综合篇目',
}

const GENRE_ORDER: DictationGenreClass[] = ['prose', 'poetry', 'composite']

export function genreClassLabel(value: DictationGenreClass): string {
  return GENRE_CLASS_LABELS[value] ?? GENRE_CLASS_LABELS.composite
}

export function genreOrder(): DictationGenreClass[] {
  return [...GENRE_ORDER]
}

export function volumeRank(volume: string): number {
  const known = (TEXTBOOK_VOLUMES as readonly string[]).indexOf(volume)
  if (known >= 0) return known
  if (volume === EXTENSION_VOLUME) return TEXTBOOK_VOLUMES.length
  if (volume === FALLBACK_VOLUME) return TEXTBOOK_VOLUMES.length + 2
  return TEXTBOOK_VOLUMES.length + 1
}

export function placementLabel(entry: {
  volume?: string
  unit?: string
  lesson?: string
}): string {
  return [entry.volume ?? '', entry.unit ?? '', entry.lesson ?? ''].filter((part) => part !== '').join(' · ')
}

export function lessonGroupLabel(group: Pick<DictationLessonGroup, 'unit' | 'lesson'>): string {
  return group.lesson ? `${group.unit} · ${group.lesson}` : group.unit
}

export function isCompositeEntry(entry: DictationCatalogEntry): boolean {
  return entry.piece === ''
}

export function namedCatalogPieces(entries: DictationCatalogEntry[]): DictationCatalogEntry[] {
  return entries.filter((entry) => !isCompositeEntry(entry))
}

export function hasCompositeEntry(entries: DictationCatalogEntry[]): boolean {
  return entries.some((entry) => isCompositeEntry(entry))
}

function byVolumeThenName(a: string, b: string): number {
  const rank = volumeRank(a) - volumeRank(b)
  if (rank !== 0) return rank
  return a < b ? -1 : a > b ? 1 : 0
}

export function catalogVolumes(entries: DictationCatalogEntry[]): string[] {
  const volumes = new Set<string>()
  for (const entry of entries) volumes.add(entry.volume)
  return Array.from(volumes).sort(byVolumeThenName)
}

export interface CatalogFilter {
  volume?: string
  genre?: DictationGenreClass | 'all'
}

export function filterCatalogEntries(
  entries: DictationCatalogEntry[],
  filter: CatalogFilter = {},
): DictationCatalogEntry[] {
  return entries.filter((entry) => {
    if (filter.volume && filter.volume !== 'all' && entry.volume !== filter.volume) return false
    if (filter.genre && filter.genre !== 'all' && entry.genreClass !== filter.genre) return false
    return true
  })
}

export function groupCatalogEntries(entries: DictationCatalogEntry[]): DictationVolumeGroup[] {
  const volumes = new Map<string, Map<string, DictationLessonGroup>>()
  for (const entry of entries) {
    let lessons = volumes.get(entry.volume)
    if (!lessons) {
      lessons = new Map()
      volumes.set(entry.volume, lessons)
    }
    const key = `${entry.unit}\u0000${entry.lesson}`
    const group = lessons.get(key)
    if (group) group.entries.push(entry)
    else lessons.set(key, { unit: entry.unit, lesson: entry.lesson, entries: [entry] })
  }
  return Array.from(volumes.entries())
    .sort(([a], [b]) => byVolumeThenName(a, b))
    .map(([volume, lessons]) => ({ volume, lessons: Array.from(lessons.values()) }))
}

const DEMO_SOURCE_CATEGORIES: Record<string, DictationCatalogEntry> = {
  '《劝学》荀子': {
    piece: '劝学',
    author: '荀子',
    volume: '必修上册',
    module: '必修上册',
    unit: '第6单元',
    lesson: '第10课',
    genreClass: 'prose',
  },
  '《赤壁赋》苏轼': {
    piece: '赤壁赋',
    author: '苏轼',
    volume: '必修上册',
    module: '必修上册',
    unit: '第7单元',
    lesson: '第16课',
    genreClass: 'prose',
  },
  '《虞美人》李煜': {
    piece: '虞美人·春花秋月何时了',
    author: '李煜',
    volume: '必修上册',
    module: '必修上册',
    unit: RECITAL_SECTION,
    lesson: '',
    genreClass: 'poetry',
  },
  '《离骚》屈原': {
    piece: '离骚',
    author: '屈原',
    volume: '选择性必修下册',
    module: '选择性必修下册',
    unit: '第1单元',
    lesson: '第1课',
    genreClass: 'poetry',
  },
}

const DEMO_KIND_SOURCES: Record<string, string[]> = {
  dictation: ['《劝学》荀子', '《赤壁赋》苏轼', '《虞美人》李煜', '《离骚》屈原'],
  context: ['《劝学》荀子', '《赤壁赋》苏轼', '《虞美人》李煜', '《离骚》屈原'],
  word_meaning: ['《劝学》荀子', '《离骚》屈原'],
  translation: ['《劝学》荀子', '《赤壁赋》苏轼'],
}

export function demoCategoryOfSource(source: string): DictationCatalogEntry | null {
  return DEMO_SOURCE_CATEGORIES[source] ?? null
}

export function demoDictationCatalog(kind = 'context'): DictationCatalogEntry[] {
  const seen = new Set<string>()
  const entries: DictationCatalogEntry[] = []
  for (const source of DEMO_KIND_SOURCES[kind] ?? []) {
    const entry = DEMO_SOURCE_CATEGORIES[source]
    if (!entry || seen.has(entry.piece)) continue
    seen.add(entry.piece)
    entries.push(entry)
  }
  return groupCatalogEntries(entries).flatMap((group) =>
    group.lessons.flatMap((lesson) => lesson.entries),
  )
}
