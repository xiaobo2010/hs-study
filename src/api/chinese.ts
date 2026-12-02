import { delay, notWiredError, parseApiError, requestJson, requestJsonCached } from './client'
import { invalidateTodayBundle } from './today'
import { useMock } from '@/lib/mode'
import { pollJob, type JobAcceptedWire } from '@/lib/job'
import { countDiffKinds, diffChars, type DiffChar } from '@/lib/diff'
import {
  demoCategoryOfSource,
  demoDictationCatalog,
  type DictationCatalogEntry,
  type DictationGenreClass,
} from '@/lib/dictationCategories'
import {
  addMockMaterial,
  compositionTopics,
  dictationItems,
  essayReview,
  essayVersions,
  frameworkFeedback,
  outline,
  patchMockMaterial,
  removeMockMaterial,
  translationItems,
  versionChanges,
  wordMeaningItems,
  writingMaterials,
} from '@/mock/chinese'
import type {
  CompositionOutline,
  CompositionTopic,
  DictationItem,
  EssayReviewData,
  EssayVersion,
  FrameworkFeedback,
  GeneratedMaterial,
  WritingMaterial,
  WritingWork,
} from '@/mock/types'

interface CompositionTopicWire {
  id: string
  material: string
  requirements: string[]
  angleHints: string[]
  aiGenerated: boolean
}

interface DictationItemWire {
  id: string
  source: string
  hint: string
  answer: string
  commonErrors: string[]
  difficulty: number
  piece: string
  volume: string
  module: string
  unit: string
  lesson: string
  genreClass: DictationGenreClass
}

interface DictationCatalogEntryWire {
  piece: string
  author: string
  volume: string
  module: string
  unit: string
  lesson: string
  genreClass: DictationGenreClass
}

interface DictationDueItemWire extends DictationItemWire {
  taskId: number
  dueAt: string
}

// POST /dictation/attempt 响应（camelCase，见 DictationAttemptOut / test_chinese_domain.py）
interface DictationAttemptWire {
  itemId: number
  correct: boolean
  answer: string | null
  source: string
  diff: DictationDiffEntryWire[]
  errorType: string | null
  nextReviewAt: string | null
}

interface DictationDiffEntryWire {
  char: string
  status: 'ok' | 'wrong' | 'missing' | 'extra'
  expected?: string
}

interface OutlineJobResult {
  title: string
  sections: { stage: string; content: string }[]
}

interface EssaySubmitJobResult {
  essay: EssayReviewData
  workId: number
  versionId: number
}

interface MaterialGenerateJobResult {
  material: GeneratedMaterial
  materialId: number
}

interface MaterialVerifyJobResult {
  materialId: number
  verification: string
  note: string | null
}

interface WritingFeedbackWire {
  score: { totalScore: number; totalMax: number } | null
  dimensions: { name: string; score: number; max: number; comment: string }[]
  paragraphNotes: unknown[]
  overall: string | null
}

interface WritingVersionWire {
  id: number
  versionNo: number
  framework: Record<string, unknown> | null
  text: string | null
  feedback: WritingFeedbackWire | null
  createdAt: string
}

interface WritingWorkWire {
  id: number
  subject: string
  workType: string
  title: string
  createdAt: string
  versions: WritingVersionWire[]
}

export interface OutlineInput {
  topicId?: string
  topicText?: string
  mode: 'guided' | 'reference'
  thesis?: string
  materialIds?: number[]
}

export interface FrameworkReviewInput {
  topicId?: string
  topicText?: string
  thesis: string
  points: string[]
  evidences: string[]
  materialIds?: number[]
}

export interface EssaySubmitInput {
  topicId?: string
  topicText?: string
  workId?: number
  title?: string
  text: string
  outlineId?: number
  materialIds?: number[]
}

export interface EssaySubmitResult {
  review: EssayReviewData
  workId: number
  versionId: number
}

export interface MaterialDraft {
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  source?: string | null
  note?: string | null
  origin?: 'self' | 'web'
}

export interface MaterialCollectInput extends MaterialDraft {
  cardId: string
}

export interface MaterialPatch {
  title?: string
  content?: string
  themes?: string[]
  angles?: string[]
  source?: string | null
  note?: string | null
}

export interface MaterialsQuery {
  theme?: string
  kind?: string
  cursor?: string
  limit?: number
}

export interface MaterialGenerateInput {
  theme: string
  angle?: string
}

export interface MaterialGenerateResult {
  material: GeneratedMaterial
  materialId: number
}

export interface MaterialVerifyResult {
  verification: string
  note: string | null
}

// 四种题型对应 backend DICTATION_KINDS；学生端情境默写显式请求 kind=context，dictation 仅保留旧数据兼容
export type DictationKind = 'dictation' | 'context' | 'word_meaning' | 'translation'

export interface DictationQueueQuery {
  kind?: DictationKind
  phenomenon?: string
  volume?: string
  genre?: DictationGenreClass
  piece?: string
}

// 题卡 = DictationItem + 可选 phenomenon（mock 演示数据携带；真实模式 queue 响应无该字段）
// difficulty 真实模式必回（backend DictationItemOut）；mock 演示数据未标注难度
export type DictationCard = DictationItem & {
  phenomenon?: string
  difficulty?: number
  piece?: string
  volume?: string
  module?: string
  unit?: string
  lesson?: string
  genreClass?: DictationGenreClass
}

// 到期复习卡：本人 pending 到期 ReviewTask 去重后的题卡 + 任务信息（DictationDueItemOut）
export type DictationDueCard = DictationCard & { taskId: number; dueAt: string }

export interface DictationAttemptInput {
  itemId: string
  kind?: DictationKind
  text: string
}

export interface DictationAttemptResult {
  itemId: string
  correct: boolean
  answer: string | null
  source: string
  diff: DiffChar[]
  errorType: string | null
  nextReviewAt: string | null
}

const COMPOSITION_TOPICS_PATH = '/api/v1/chinese/composition/topics'
const DICTATION_QUEUE_PATH = '/api/v1/chinese/dictation/queue'
const DICTATION_CATALOG_PATH = '/api/v1/chinese/dictation/catalog'
const DICTATION_DUE_PATH = '/api/v1/chinese/dictation/due'
const DICTATION_ATTEMPT_PATH = '/api/v1/chinese/dictation/attempt'
const OUTLINE_PATH = '/api/v1/chinese/composition/outline'
const FRAMEWORK_REVIEW_PATH = '/api/v1/chinese/composition/framework-review'
const COMPOSITION_SUBMIT_PATH = '/api/v1/chinese/composition/submit'
const WORKS_PATH = '/api/v1/chinese/works'
const MATERIALS_PATH = '/api/v1/chinese/materials'

const JSON_HEADERS = { 'Content-Type': 'application/json' }

async function runJob<T>(path: string, body: unknown): Promise<T> {
  const accepted = await requestJson<JobAcceptedWire>(path, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  })
  const job = await pollJob(accepted.jobId)
  return (job.result ?? {}) as unknown as T
}

export async function fetchCompositionTopics(): Promise<CompositionTopic[]> {
  if (useMock) {
    await delay()
    return compositionTopics
  }
  const topics = await requestJsonCached<CompositionTopicWire[]>(COMPOSITION_TOPICS_PATH, {
    ttlMs: 10 * 60_000,
    fallbackToCache: true,
  })
  return topics.map((t) => ({
    id: t.id,
    material: t.material,
    requirements: t.requirements,
    angleHints: t.angleHints,
  }))
}

export async function fetchOutline(input: OutlineInput): Promise<CompositionOutline> {
  if (useMock) {
    await delay(300)
    return outline
  }
  const result = await runJob<OutlineJobResult>(OUTLINE_PATH, {
    topicId: input.topicId ?? null,
    topicText: input.topicText?.trim() || null,
    mode: input.mode,
    thesis: input.thesis ?? null,
    materialIds: input.materialIds && input.materialIds.length > 0 ? input.materialIds : null,
  })
  return {
    title: result.title,
    sections: result.sections.map((s) => ({ stage: s.stage, content: s.content })),
  }
}

export async function fetchFrameworkFeedback(input: FrameworkReviewInput): Promise<FrameworkFeedback> {
  if (useMock) {
    await delay(500)
    return frameworkFeedback
  }
  return runJob<FrameworkFeedback>(FRAMEWORK_REVIEW_PATH, {
    topicId: input.topicId ?? null,
    topicText: input.topicText?.trim() || null,
    thesis: input.thesis,
    points: input.points,
    evidences: input.evidences,
    materialIds: input.materialIds && input.materialIds.length > 0 ? input.materialIds : null,
  })
}

export async function submitEssayForReview(input: EssaySubmitInput): Promise<EssaySubmitResult> {
  if (useMock) {
    await delay(600)
    return { review: essayReview, workId: 901, versionId: 902 }
  }
  const result = await runJob<EssaySubmitJobResult>(COMPOSITION_SUBMIT_PATH, {
    topicId: input.topicId ?? null,
    topicText: input.topicText?.trim() || null,
    workId: input.workId ?? null,
    title: input.title ?? null,
    text: input.text,
    outlineId: input.outlineId ?? null,
    materialIds: input.materialIds && input.materialIds.length > 0 ? input.materialIds : null,
  })
  if (Number.isInteger(result.versionId)) invalidateTodayBundle()
  return { review: result.essay, workId: result.workId, versionId: result.versionId }
}

export async function fetchEssayReview(): Promise<EssayReviewData> {
  if (useMock) {
    await delay(600)
    return essayReview
  }
  // 真实模式的批改入口是 submitEssayForReview（202 异步任务）；此处仅保留 mock 演示取数
  throw notWiredError('作文批改')
}

export async function fetchEssayVersions(): Promise<{ versions: EssayVersion[]; changes: string[] }> {
  if (useMock) {
    await delay()
    return { versions: essayVersions, changes: versionChanges }
  }
  // 后端 GET /chinese/works 的 WritingVersionOut 仅有 versionNo/framework/text/createdAt，
  // 与演示版 EssayVersion（score/note/paragraphs）不兼容；真实模式的习作库走 fetchWritingWorks
  throw notWiredError('作文版本库')
}

export async function fetchWritingWorks(): Promise<WritingWork[]> {
  if (useMock) {
    await delay()
    return []
  }
  const works = await requestJson<WritingWorkWire[]>(WORKS_PATH)
  return works.map((w) => ({
    id: w.id,
    title: w.title,
    createdAt: w.createdAt,
    versions: w.versions.map((v) => ({
      id: v.id,
      versionNo: v.versionNo,
      framework: v.framework,
      text: v.text,
      createdAt: v.createdAt,
      feedback: v.feedback ?? null,
    })),
  }))
}

export async function fetchWritingMaterials(query: MaterialsQuery = {}): Promise<WritingMaterial[]> {
  if (useMock) {
    await delay()
    let items = writingMaterials.filter((material) => !mockUncollectedCards.has(material.id))
    if (query.kind) items = items.filter((m) => m.kind === query.kind)
    if (query.theme) items = items.filter((m) => m.themes.includes(query.theme as string))
    return [...items]
  }
  const params = new URLSearchParams()
  if (query.theme) params.set('theme', query.theme)
  if (query.kind) params.set('kind', query.kind)
  if (query.cursor) params.set('cursor', query.cursor)
  params.set('limit', String(query.limit ?? 20))
  return requestJson<WritingMaterial[]>(`${MATERIALS_PATH}?${params.toString()}`)
}

const mockUncollectedCards = new Set<number>()

function findMockLegacy(input: MaterialCollectInput): WritingMaterial | undefined {
  return writingMaterials.find(
    (m) => !m.wenshuCardId
      && m.kind === input.kind
      && m.title === input.title
      && (m.content === input.content || (!!input.source && m.source === input.source)),
  )
}

export async function fetchCollectedWritingMaterials(): Promise<WritingMaterial[]> {
  if (useMock) {
    await delay()
    return writingMaterials.filter((m) => m.wenshuCardId && !mockUncollectedCards.has(m.id))
  }
  return requestJson<WritingMaterial[]>(`${MATERIALS_PATH}/collected`)
}

export async function collectWritingMaterial(input: MaterialCollectInput): Promise<WritingMaterial> {
  if (useMock) {
    await delay()
    const known = writingMaterials.find((m) => m.wenshuCardId === input.cardId)
    if (known) {
      mockUncollectedCards.delete(known.id)
      return known
    }
    const legacy = findMockLegacy(input)
    if (legacy) {
      legacy.wenshuCardId = input.cardId
      return legacy
    }
    return addMockMaterial({
      kind: input.kind,
      title: input.title,
      content: input.content,
      themes: input.themes,
      angles: input.angles,
      origin: input.origin ?? 'self',
      source: input.source ?? null,
      verification: 'unverified',
      note: input.note ?? null,
      wenshuCardId: input.cardId,
    })
  }
  return requestJson<WritingMaterial>(`${MATERIALS_PATH}/collect`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(input),
  })
}

export async function uncollectWritingMaterial(cardId: string): Promise<void> {
  if (useMock) {
    await delay()
    const material = writingMaterials.find((m) => m.wenshuCardId === cardId)
    if (material) {
      mockUncollectedCards.add(material.id)
    }
    return
  }
  await requestJson<void>(`${MATERIALS_PATH}/collect/${encodeURIComponent(cardId)}`, { method: 'DELETE' })
}

export async function createWritingMaterial(draft: MaterialDraft, options: { idempotencyKey?: string } = {}): Promise<WritingMaterial> {
  if (useMock) {
    await delay()
    return addMockMaterial({
      kind: draft.kind,
      title: draft.title,
      content: draft.content,
      themes: draft.themes,
      angles: draft.angles,
      origin: draft.origin ?? 'self',
      source: draft.source ?? null,
      verification: 'unverified',
      note: draft.note ?? null,
    })
  }
  return requestJson<WritingMaterial>(MATERIALS_PATH, {
    method: 'POST',
    headers: { ...JSON_HEADERS, ...(options.idempotencyKey ? { 'Idempotency-Key': options.idempotencyKey } : {}) },
    body: JSON.stringify(draft),
  })
}

export async function updateWritingMaterial(id: number, patch: MaterialPatch): Promise<WritingMaterial> {
  if (useMock) {
    await delay()
    const material = patchMockMaterial(id, patch)
    if (!material) throw new Error('material_not_found')
    return material
  }
  return requestJson<WritingMaterial>(`${MATERIALS_PATH}/${id}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify(patch),
  })
}

export async function deleteWritingMaterial(id: number): Promise<void> {
  if (useMock) {
    await delay()
    removeMockMaterial(id)
    return
  }
  await requestJson<void>(`${MATERIALS_PATH}/${id}`, { method: 'DELETE' })
}

export async function generateWritingMaterial(input: MaterialGenerateInput): Promise<MaterialGenerateResult> {
  if (useMock) {
    await delay(900)
    const draft: GeneratedMaterial = {
      kind: 'quote',
      title: `「${input.theme}」演示素材`,
      content: `围绕「${input.theme}」${input.angle ? `从「${input.angle}」角度` : ''}生成的演示素材正文，事实与出处均为演示内容，仅用于预览 AI 生成的效果。`,
      themes: [input.theme],
      angles: input.angle ? [input.angle] : [],
      source: '《演示语录》',
      origin: 'ai',
      verification: 'unverified',
    }
    const saved = addMockMaterial({ ...draft, note: null })
    return { material: draft, materialId: saved.id }
  }
  return runJob<MaterialGenerateJobResult>(`${MATERIALS_PATH}/generate`, {
    theme: input.theme,
    angle: input.angle ?? null,
  })
}

export async function verifyWritingMaterial(id: number): Promise<MaterialVerifyResult> {
  if (useMock) {
    await delay(800)
    const material = patchMockMaterial(id, { verification: 'verified', note: '演示：来源可查证。' })
    if (!material) throw new Error('material_not_found')
    return { verification: material.verification, note: material.note }
  }
  const result = await runJob<MaterialVerifyJobResult>(`${MATERIALS_PATH}/${id}/verify`, {})
  return { verification: result.verification, note: result.note }
}

export async function fetchDictationCatalog(kind: DictationKind = 'context'): Promise<DictationCatalogEntry[]> {
  if (useMock) {
    await delay()
    return demoDictationCatalog(kind)
  }
  const entries = await requestJsonCached<DictationCatalogEntryWire[]>(`${DICTATION_CATALOG_PATH}?kind=${kind}`, {
    ttlMs: 10 * 60_000,
    fallbackToCache: true,
  })
  return entries.map((entry) => ({
    piece: entry.piece,
    author: entry.author,
    volume: entry.volume,
    module: entry.module,
    unit: entry.unit,
    lesson: entry.lesson,
    genreClass: entry.genreClass,
  }))
}

export async function fetchDictationItems(query: DictationQueueQuery = {}): Promise<DictationCard[]> {
  if (useMock) {
    await delay()
    let items: DictationCard[]
    if (query.kind === 'word_meaning') items = wordMeaningItems
    else if (query.kind === 'translation') items = translationItems
    else items = dictationItems
    if (query.phenomenon) items = items.filter((item) => item.phenomenon === query.phenomenon)
    if (query.volume || query.genre || query.piece) {
      items = items.filter((item) => {
        const category = demoCategoryOfSource(item.source ?? '')
        if (!category) return false
        if (query.volume && category.volume !== query.volume) return false
        if (query.genre && category.genreClass !== query.genre) return false
        if (query.piece && category.piece !== query.piece) return false
        return true
      })
    }
    return [...items].map((item) => {
      const category = demoCategoryOfSource(item.source ?? '')
      return {
        ...item,
        piece: category?.piece ?? '',
        volume: category?.volume ?? '综合',
        module: category?.module ?? '综合',
        unit: category?.unit ?? '',
        lesson: category?.lesson ?? '',
        genreClass: category?.genreClass ?? 'composite',
      }
    })
  }
  const params = new URLSearchParams()
  if (query.kind) params.set('kind', query.kind)
  if (query.phenomenon) params.set('phenomenon', query.phenomenon)
  if (query.volume) params.set('volume', query.volume)
  if (query.genre) params.set('genre', query.genre)
  if (query.piece) params.set('piece', query.piece)
  params.set('limit', '100')
  const items: DictationItemWire[] = []
  let lastId: string | undefined
  for (;;) {
    const page = await requestJson<DictationItemWire[]>(`${DICTATION_QUEUE_PATH}?${params.toString()}`)
    items.push(...page)
    if (page.length < 100) break
    const nextId = page[page.length - 1]?.id
    if (!nextId || nextId === lastId) throw new Error('题库分页未能前进，请重试')
    lastId = nextId
    params.set('cursor', nextId)
  }
  return items.map((item) => ({
    id: item.id,
    source: item.source,
    hint: item.hint,
    answer: item.answer,
    commonErrors: item.commonErrors,
    difficulty: item.difficulty,
    piece: item.piece,
    volume: item.volume,
    module: item.module,
    unit: item.unit,
    lesson: item.lesson,
    genreClass: item.genreClass,
  }))
}

// GET /dictation/due：本人 pending 到期复习任务（origin=dictation，去重）
// 响应可能混合题型且无 kind 字段；作答时省略 kind 交由服务端按 ContentItem.kind 判断
export async function fetchDictationDueItems(query: { cursor?: string; limit?: number } = {}): Promise<DictationDueCard[]> {
  if (useMock) {
    await delay()
    return []
  }
  const params = new URLSearchParams()
  if (query.cursor) params.set('cursor', query.cursor)
  params.set('limit', String(query.limit ?? 20))
  const items = await requestJson<DictationDueItemWire[]>(`${DICTATION_DUE_PATH}?${params.toString()}`)
  return items.map((item) => ({
    id: item.id,
    source: item.source,
    hint: item.hint,
    answer: item.answer,
    commonErrors: item.commonErrors,
    difficulty: item.difficulty,
    piece: item.piece,
    volume: item.volume,
    module: item.module,
    unit: item.unit,
    lesson: item.lesson,
    genreClass: item.genreClass,
    taskId: item.taskId,
    dueAt: item.dueAt,
  }))
}

// 服务端判分（POST /dictation/attempt）与本地逐字 diff 双轨：
// 正常路径以服务端返回为准；mock 模式与请求失败时退回本地 diffChars 判分
const DIFF_STATUS_TO_KIND: Record<DictationDiffEntryWire['status'], DiffChar['kind']> = {
  ok: 'ok',
  wrong: 'wrong',
  missing: 'miss',
  extra: 'extra',
}

// 与 backend normalize_text 一致：比较时忽略空白与标点
function normalizeForJudge(value: string): string {
  return value.replace(/[\s\p{P}]/gu, '')
}

function judgeMockAttempt(input: DictationAttemptInput): DictationAttemptResult {
  const pool: DictationItem[] = [...dictationItems, ...wordMeaningItems, ...translationItems]
  const item = pool.find((entry) => entry.id === input.itemId)
  if (!item) throw new Error('content_not_found')
  const expected = normalizeForJudge(item.answer)
  const correct = expected !== '' && expected === normalizeForJudge(input.text)
  const diff: DiffChar[] = correct ? [] : diffChars(item.answer, input.text.trim())
  let errorType: string | null = null
  if (!correct) {
    if (input.kind === 'word_meaning') errorType = 'meaning_incomplete'
    else if (input.kind === 'translation') errorType = 'keypoint_missed'
    else {
      const { wrong, miss, extra } = countDiffKinds(diff)
      errorType = wrong + miss + extra <= 2 ? 'typo' : 'context_misread'
    }
  }
  const nextReviewAt = correct ? null : new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString()
  return {
    itemId: item.id,
    correct,
    answer: item.answer,
    source: item.source,
    diff,
    errorType,
    nextReviewAt,
  }
}

export async function submitDictationAttempt(input: DictationAttemptInput): Promise<DictationAttemptResult> {
  if (useMock) {
    await delay(200)
    return judgeMockAttempt(input)
  }
  const result = await requestJson<DictationAttemptWire>(DICTATION_ATTEMPT_PATH, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({
      itemId: Number(input.itemId),
      kind: input.kind ?? null,
      text: input.text,
    }),
  })
  invalidateTodayBundle()
  return {
    itemId: String(result.itemId),
    correct: result.correct,
    answer: result.answer ?? null,
    source: result.source,
    diff: result.diff.map((entry) => ({
      char: entry.char,
      kind: DIFF_STATUS_TO_KIND[entry.status] ?? 'wrong',
      ...(entry.expected !== undefined ? { expected: entry.expected } : {}),
    })),
    errorType: result.errorType ?? null,
    nextReviewAt: result.nextReviewAt ?? null,
  }
}

// GET /api/v1/chinese/works/{id}/export?format=pdf（backend/app/routers/chinese.py:449）
// 同源 cookie 鉴权；400 pdf_font_unavailable / 404 work_not_found 由 parseApiError 转成 ApiError
export async function exportWritingWorkPdf(workId: number): Promise<Blob> {
  if (useMock) throw notWiredError('演示模式下 PDF 导出')
  const response = await fetch(`${WORKS_PATH}/${workId}/export?format=pdf`, {
    credentials: 'include',
  })
  if (!response.ok) throw await parseApiError(response)
  return await response.blob()
}
