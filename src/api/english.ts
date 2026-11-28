import { ApiError, delay, requestJson, requestJsonCached } from './client'
import { invalidateTodayBundle } from './today'
import { fetchProfile, fetchStats } from './profile'
import { useMock } from '@/lib/mode'
import { continuationTask, letterTask, mockWordBooks, practiceSet, words } from '@/mock/english'
import { parseWordPlan, type WordPlanPrefs } from '@/lib/wordStudy'
import type { JobAcceptedWire } from '@/lib/job'
import { pollJob } from '@/lib/job'
import type { EssayReviewData, PracticeSet, WordItem } from '@/mock/types'

interface WordWire {
  id: string
  word: string
  phonetic: string | null
  pos: string | null
  meaning: string
  example: string | null
  exampleZh: string | null
  collocation: string | null
  isNew: boolean
}

const WORDS_QUEUE_PATH = '/api/v1/english/words/queue'
const WORDS_ATTEMPT_PATH = '/api/v1/english/words/attempt'
const PRACTICE_SETS_PATH = '/api/v1/english/practice/sets'
const PRACTICE_SUBMIT_PATH = '/api/v1/english/practice/submit'
const PRACTICE_GENERATE_PATH = '/api/v1/english/practice/generate'
const WRITING_TASKS_PATH = '/api/v1/english/writing/tasks'
const WRITING_WORKS_PATH = '/api/v1/english/writing/works'
const WRITING_FRAMEWORK_REVIEW_PATH = '/api/v1/english/writing/framework-review'
const WRITING_SUBMIT_PATH = '/api/v1/english/writing/submit'

// 后端 WordAttemptIn/WordAttemptOut（camelCase 别名序列化）：
// 入参 wordId(int)/correct(bool)/stage(recognize|recall|spell)/durationS/rating
// 出参 wordId/dueAt/state(new|learning|review)/lapses，dueAt 为服务端调度后的到期时间
export type WordAttemptStage = 'recognize' | 'recall' | 'spell'

export interface WordAttemptInput {
  // 后端 word_id 为 int；前端 WordOut.id 是 str(word.id)，提交前转换
  wordId: string
  correct: boolean
  stage: WordAttemptStage
  durationS?: number
}

export interface WordAttemptResult {
  wordId: number
  dueAt: string | null
  state: 'new' | 'learning' | 'review'
  lapses: number
}

// 仅真实模式调用（mock 模式由 WordsView 侧 useMock 分流，不伪造调度结果）
export async function submitWordAttempt(input: WordAttemptInput): Promise<WordAttemptResult> {
  const wordId = Number(input.wordId)
  if (!Number.isInteger(wordId)) {
    throw new ApiError('bad_word_id', `单词 id 非法：${input.wordId}`, 0)
  }
  const result = await requestJson<WordAttemptResult>(WORDS_ATTEMPT_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      wordId,
      correct: input.correct,
      stage: input.stage,
      ...(input.durationS !== undefined ? { durationS: input.durationS } : {}),
    }),
  })
  invalidateTodayBundle()
  return result
}

const WORDS_BOOKS_PATH = '/api/v1/english/words/books'
const WORDS_BOOK_PATH = '/api/v1/english/words/book'
const WORD_PLAN_STORAGE_KEY = 'hs-word-plan'

export interface WordBookOption {
  id: string
  name: string
  wordCount: number
  current: boolean
}

export interface WordBookProgress {
  mastered: number
  target: number
}

export async function fetchWordSession(options: { limit?: number } = {}): Promise<WordItem[]> {
  const limit =
    options.limit !== undefined && Number.isFinite(options.limit)
      ? Math.min(Math.max(Math.round(options.limit), 1), 100)
      : null
  if (useMock) {
    await delay()
    return limit === null ? words : words.slice(0, limit)
  }
  const items = await requestJson<WordWire[]>(limit === null ? WORDS_QUEUE_PATH : `${WORDS_QUEUE_PATH}?limit=${limit}`)
  return items.map((w) => ({
    id: w.id,
    word: w.word,
    phonetic: w.phonetic ?? '',
    pos: w.pos ?? '',
    meaning: w.meaning,
    example: w.example ?? '',
    exampleZh: w.exampleZh ?? '',
    collocation: w.collocation ?? '',
    isNew: w.isNew,
  }))
}

export async function fetchWordBooks(): Promise<WordBookOption[]> {
  if (useMock) {
    await delay()
    const plan = readMockWordPlan()
    return mockWordBooks.map((book) => ({ ...book, current: book.id === plan.bookId }))
  }
  return requestJson<WordBookOption[]>(WORDS_BOOKS_PATH)
}

export async function fetchWordBookProgress(): Promise<WordBookProgress> {
  const stats = await fetchStats()
  return { mastered: stats.wordsMastered, target: stats.wordsTarget }
}

function readMockWordPlan(): WordPlanPrefs {
  try {
    const raw = localStorage.getItem(WORD_PLAN_STORAGE_KEY)
    if (raw) return parseWordPlan({ english: JSON.parse(raw) })
  } catch {
  }
  return parseWordPlan(null)
}

export async function fetchWordPlan(): Promise<WordPlanPrefs> {
  if (useMock) {
    await delay()
    return readMockWordPlan()
  }
  const profile = await fetchProfile()
  return parseWordPlan(profile.subjectScopes)
}

export async function updateWordPlan(input: { bookId: string; dailyNewWords: number }): Promise<WordPlanPrefs> {
  const next = parseWordPlan({ english: { wordBook: input.bookId, dailyNewWords: input.dailyNewWords } })
  if (useMock) {
    await delay(240)
    localStorage.setItem(
      WORD_PLAN_STORAGE_KEY,
      JSON.stringify({ wordBook: next.bookId, dailyNewWords: next.dailyNewWords }),
    )
    return next
  }
  const saved = await requestJson<{ bookId: string; dailyNewWords: number | null }>(WORDS_BOOK_PATH, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ bookId: input.bookId, dailyNewWords: input.dailyNewWords }),
  })
  return parseWordPlan({ english: { wordBook: saved.bookId, dailyNewWords: saved.dailyNewWords } })
}

export async function fetchPracticeSet(): Promise<PracticeSet> {
  if (useMock) {
    await delay()
    return practiceSet
  }
  return requestJson<PracticeSet>(PRACTICE_SETS_PATH)
}

// 后端 PracticeSubmitIn/PracticeSubmitOut（camelCase 别名序列化）：
// 入参 {answers: {<题目id>: 所选下标|填入文本}}（id 为 practice/sets 返回的 ContentItem id）
// 出参 {score, total, details: [{id, correct, expected, errorType}], recommendedNext}
// errorType 取内容数据自带错因分类，内容库无分类数据时为 null；不虚构
export interface PracticeSubmitDetail {
  id: string
  correct: boolean
  expected: number | string
  errorType: string | null
}

export interface PracticeSubmitResult {
  score: number
  total: number
  details: PracticeSubmitDetail[]
  recommendedNext: 'repractice' | 'words' | null
}

export async function submitPracticeAnswers(answers: Record<string, number | string>): Promise<PracticeSubmitResult> {
  return requestJson<PracticeSubmitResult>(PRACTICE_SUBMIT_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ answers }),
  })
}

export type PracticeGenerateType = 'grammar_cloze' | 'reading_cloze'

export interface PracticeGenerateInput {
  type: PracticeGenerateType
  topic?: string
  difficulty?: string
}

export async function generatePractice(input: PracticeGenerateInput): Promise<void> {
  if (useMock) {
    await delay(1200)
    return
  }
  const accepted = await requestJson<JobAcceptedWire>(PRACTICE_GENERATE_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      type: input.type,
      ...(input.topic ? { topic: input.topic } : {}),
      ...(input.difficulty ? { difficulty: input.difficulty } : {}),
    }),
  })
  await pollJob(accepted.jobId, { timeoutMs: 300_000 })
}

// 后端 GET /english/writing/tasks 返回 WritingTaskOut[]（camelCase 别名）：
// {id, type, title, introZh, material, framework: [{label, answer}]}，不含批改结果（走 202 异步任务）
export interface WritingTaskData {
  id: string
  type: string
  title: string
  introZh: string
  material: string
  framework: { label: string; answer: string }[]
}

// mock 任务附带演示批改 review；真实任务无该字段
export type WritingTaskWire = WritingTaskData & { review?: EssayReviewData }

export async function fetchWritingTask(type: 'continuation' | 'letter'): Promise<WritingTaskWire> {
  if (useMock) {
    await delay()
    return type === 'continuation'
      ? { id: 'mock-continuation', type: 'continuation', ...continuationTask }
      : { id: 'mock-letter', type: 'letter', ...letterTask }
  }
  const tasks = await requestJsonCached<WritingTaskWire[]>(
    `${WRITING_TASKS_PATH}?type=${type === 'letter' ? 'application' : 'continuation'}`,
    { ttlMs: 5 * 60_000, fallbackToCache: true },
  )
  const task = tasks[0]
  if (!task) {
    throw new ApiError('no_writing_task', '暂无该类型的英语写作任务内容', 0)
  }
  return task
}

// 后端 GET /english/writing/works（与 chinese works 共享 WritingWorkOut schema）：
// {id, subject, workType, title, createdAt, versions: [{id, versionNo, framework, text, createdAt}]}
export interface WritingVersionData {
  id: number
  versionNo: number
  framework: Record<string, unknown> | null
  text: string | null
  createdAt: string
}

export interface WritingWorkData {
  id: number
  subject: string
  workType: string
  title: string
  createdAt: string
  versions: WritingVersionData[]
}

export async function fetchWritingWorks(): Promise<WritingWorkData[]> {
  return requestJson<WritingWorkData[]>(WRITING_WORKS_PATH)
}

// 后端 POST /english/writing/framework-review（WritingFrameworkReviewIn，camelCase 别名）：
// 入参 {taskType, framework} → 202 {jobId}；job result 键为 verdict/slots/overall
export interface WritingFrameworkSlotFeedback {
  key: string
  verdict: string
  comment: string
}

export interface WritingFrameworkFeedback {
  verdict: string
  slots: WritingFrameworkSlotFeedback[]
  overall: string
}

export interface WritingFrameworkReviewInput {
  taskType: 'continuation' | 'application'
  taskMaterial?: string
  framework: Record<string, unknown>
}

// 后端 POST /english/writing/submit（WritingSubmitIn，camelCase 别名）：
// 入参 {taskType, title, text} → 202 {jobId}；job result 键为 essay/workId/versionId
export interface WritingEssayResult {
  essay: EssayReviewData
  workId: number
  versionId: number
}

export interface WritingSubmitInput {
  taskType: 'continuation' | 'application'
  taskMaterial?: string
  title?: string
  text: string
}

async function runJobResult(jobId: number): Promise<Record<string, unknown>> {
  const job = await pollJob(jobId)
  if (!job.result) {
    throw new ApiError('job_no_result', `任务 ${jobId} 未返回结果`, 0)
  }
  return job.result
}

function requiredText(holder: Record<string, unknown>, key: string): string | null {
  const value = holder[key]
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function frameworkSlots(value: unknown): WritingFrameworkSlotFeedback[] | null {
  if (!Array.isArray(value) || value.length === 0) return null
  const slots: WritingFrameworkSlotFeedback[] = []
  for (const item of value) {
    if (typeof item !== 'object' || item === null) return null
    const record = item as Record<string, unknown>
    const key = requiredText(record, 'key')
    const verdict = requiredText(record, 'verdict')
    const comment = requiredText(record, 'comment')
    if (key === null || verdict === null || comment === null) return null
    slots.push({ key, verdict, comment })
  }
  return slots
}

export async function submitWritingFrameworkReview(
  input: WritingFrameworkReviewInput,
): Promise<WritingFrameworkFeedback> {
  const accepted = await requestJson<JobAcceptedWire>(WRITING_FRAMEWORK_REVIEW_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ taskType: input.taskType, framework: input.framework, taskMaterial: input.taskMaterial?.trim() || null }),
  })
  const result = await runJobResult(accepted.jobId)
  const verdict = requiredText(result, 'verdict')
  const overall = requiredText(result, 'overall')
  const slots = frameworkSlots(result['slots'])
  if (verdict === null || overall === null || slots === null) {
    throw new ApiError('job_bad_result', `任务 ${accepted.jobId} 返回的框架点评格式不合法`, 0)
  }
  return { verdict, slots, overall }
}

function essayReviewData(value: unknown): EssayReviewData | null {
  if (typeof value !== 'object' || value === null) return null
  const record = value as Record<string, unknown>
  if (
    typeof record['title'] !== 'string' ||
    typeof record['prompt'] !== 'string' ||
    !Array.isArray(record['paragraphs']) ||
    !Array.isArray(record['dimensions']) ||
    typeof record['totalScore'] !== 'number' ||
    typeof record['totalMax'] !== 'number' ||
    typeof record['grade'] !== 'string' ||
    typeof record['overall'] !== 'string'
  ) {
    return null
  }
  return value as EssayReviewData
}

function optionalInt(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) ? value : null
}

export async function submitWritingEssay(input: WritingSubmitInput): Promise<WritingEssayResult> {
  const accepted = await requestJson<JobAcceptedWire>(WRITING_SUBMIT_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      taskType: input.taskType,
      taskMaterial: input.taskMaterial?.trim() || null,
      ...(input.title ? { title: input.title } : {}),
      text: input.text,
    }),
  })
  const result = await runJobResult(accepted.jobId)
  const essay = essayReviewData(result['essay'])
  const workId = optionalInt(result['workId'])
  const versionId = optionalInt(result['versionId'])
  if (essay === null || workId === null || versionId === null) {
    throw new ApiError('job_bad_result', `任务 ${accepted.jobId} 返回的批改结果格式不合法`, 0)
  }
  invalidateTodayBundle()
  return { essay, workId, versionId }
}
