import {
  ApiError,
  NETWORK_MESSAGE,
  delay,
  isAbortError,
  notWiredError,
  parseApiError,
  requestJson,
  requestJsonCached,
} from './client'
import { invalidateTodayBundle } from './today'
import { fetchJob, pollJob, type JobAcceptedWire, type JobWire } from '@/lib/job'
import { useMock } from '@/lib/mode'
import { mathProblem, mistakes, mockDailyProblem, variants } from '@/mock/math'
import type { MathProblem, MistakeItem, MistakeStatus, VariantItem } from '@/mock/types'

interface MistakeWire {
  id: string
  stem: string
  knowledge: string
  errorType: string
  status: string
  date: string
  analysis: string
}

const MISTAKES_PATH = '/api/v1/math/mistakes'
const DIAGNOSE_PATH = '/api/v1/math/diagnose'
const DAILY_PATH = '/api/v1/math/daily'
const VARIANTS_PATH = '/api/v1/math/variants'
const ASSETS_PATH = '/api/v1/assets'

export interface DailyMathProblem {
  id: number
  title: string
  stem: string
}

export interface DailyMath {
  date: string
  problem: DailyMathProblem | null
}

export interface DailyMathAttempt {
  date: string
  problemId: number
  answer: string
}

export interface DailyMathResult {
  correct: boolean
  expectedAnswer: string
  explanation: string | null
}

const dailyDateFormat = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })

export function currentDailyDate(): string {
  return dailyDateFormat.format(new Date())
}

export interface DailyMathFetchOptions {
  onCacheFallback?: (info: { storedAt: number }) => void
}

export async function fetchDailyMath(options: DailyMathFetchOptions = {}): Promise<DailyMath> {
  if (useMock) {
    await delay()
    const date = currentDailyDate()
    const { id, title, stem } = mockDailyProblem(date)
    return { date, problem: { id, title, stem } }
  }
  return requestJsonCached<DailyMath>(DAILY_PATH, {
    ttlMs: 5 * 60_000,
    fallbackToCache: true,
    key: `${DAILY_PATH}#${currentDailyDate()}`,
    onCacheFallback: options.onCacheFallback,
  })
}

export async function attemptDailyMath(input: DailyMathAttempt): Promise<DailyMathResult> {
  if (useMock) {
    await delay()
    const date = currentDailyDate()
    const { id, expectedAnswer, explanation } = mockDailyProblem(date)
    if (date !== input.date) throw new ApiError('math_daily_date_mismatch', '每日挑战已换题', 409)
    if (id !== input.problemId) throw new ApiError('math_daily_problem_not_found', '题目已更新', 404)
    const answer = input.answer.normalize('NFKC').trim()
    const correct = answer !== '' && Number(answer) === Number(expectedAnswer)
    return { correct, expectedAnswer, explanation }
  }
  return requestJson<DailyMathResult>(`${DAILY_PATH}/attempt`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function recognizeProblem(): Promise<MathProblem> {
  if (useMock) {
    await delay(900)
    return mathProblem
  }
  // 真实模式走 diagnoseProblem（上传图片/文本 → 202 job → 轮询），无同步识别端点
  throw notWiredError('拍题诊断')
}

export async function fetchSocraticProblem(): Promise<MathProblem> {
  if (useMock) {
    await delay()
    return mathProblem
  }
  // 分层讲解产物由 diagnose job 生成并随 result 返回，无独立同步读取端点
  throw notWiredError('分层讲解题目')
}

export async function fetchVariants(): Promise<VariantItem[]> {
  if (useMock) {
    await delay()
    return variants
  }
  // 真实模式变式无 kind 枚举，语义 id 无法映射，改用 fetchMathVariants
  throw notWiredError('错题变式')
}

interface AssetWire {
  id: number
  mime: string
  sizeBytes: number
  sha256: string
  originalName: string | null
  ocrStatus: string
  ocrEngine: string | null
  createdAt: string
}

export async function uploadMathImage(file: File, options: { signal?: AbortSignal } = {}): Promise<number> {
  if (useMock) {
    await delay(350)
    if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
    return 90001
  }
  const form = new FormData()
  form.append('file', file)
  let response: Response
  try {
    response = await fetch(ASSETS_PATH, {
      method: 'POST',
      credentials: 'include',
      redirect: 'manual',
      signal: options.signal,
      body: form,
    })
  } catch (error) {
    if (isAbortError(error)) throw error
    throw new ApiError('network_error', NETWORK_MESSAGE, 0)
  }
  if (!response.ok) throw await parseApiError(response)
  const asset = (await response.json()) as AssetWire
  return asset.id
}

export interface MathSolutionStep {
  title: string
  feedback: string
  status: 'correct' | 'partial' | 'incorrect' | 'unknown'
}

export interface MathSolutionGrade {
  status: 'graded' | 'needs_clearer_image' | 'insufficient_context'
  score: number | null
  maxScore: number
  transcription: string
  steps: MathSolutionStep[]
  feedback: string
  model?: string
  requestId?: string
}

export interface GradeMathSolutionInput {
  problemText?: string
  answerAssetId: number
  idempotencyKey: string
}

export class MathSolutionJobFailed extends ApiError {}

export async function gradeMathSolution(
  input: GradeMathSolutionInput,
  options: { signal?: AbortSignal } = {},
): Promise<MathSolutionGrade> {
  if (useMock) {
    await delay(800)
    if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
    return {
      status: 'graded',
      score: 8,
      maxScore: 10,
      transcription: '演示识别：设 x² − 5x + 6 = 0，因式分解得 (x − 2)(x − 3) = 0，所以 x = 2 或 x = 3。',
      steps: [
        { title: '因式分解', status: 'correct', feedback: '演示反馈：两个因式展开后与原式一致。' },
        { title: '写出结论并检验', status: 'partial', feedback: '演示反馈：结论正确，可以补写代入原方程的检验。' },
      ],
      feedback: '这是固定演示结果，不是对所上传答案的真实评分。真实批改会逐步读取你的解答并给出反馈。',
    }
  }
  const accepted = await requestJson<JobAcceptedWire>('/api/v1/math/solutions/grade', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: options.signal,
    body: JSON.stringify({ ...input, answerAssetId: String(input.answerAssetId) }),
  })
  if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
  let job: JobWire
  try {
    job = await pollJob(accepted.jobId, { signal: options.signal })
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 0 && !['aborted', 'job_timeout'].includes(cause.code)) {
      throw new MathSolutionJobFailed(cause.code, cause.message, cause.status, cause.requestId)
    }
    throw cause
  }
  if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
  const result = job.result as unknown as MathSolutionGrade | null
  if (!result || !['graded', 'needs_clearer_image', 'insufficient_context'].includes(result.status) || !Array.isArray(result.steps)) {
    throw new ApiError('math_solution_invalid_result', '批改结果不完整，请重试。', 0)
  }
  return { ...result, score: result.status === 'graded' ? result.score ?? null : null }
}

export interface DiagnoseInput {
  text?: string
  imageAssetId?: number
}

interface DiagnoseProblemWire {
  stem?: string
  source?: string
  knowledge?: string
  levels?: { approach?: string; hint?: string; solution?: string }
  finalQuestion?: string
}

export interface DiagnoseOutcome {
  problem: MathProblem
  contentItemId: number | null
}

async function rethrowJobError(jobId: number, fallback: ApiError): Promise<never> {
  // job.result 的错误为 {error: {code, message}} 对象，共享 pollJob 只透传泛化 code，
  // 这里回读 job 详情给出精确错误码
  let detailed: ApiError | null = null
  try {
    const job = await fetchJob(jobId)
    const err = (job.result ?? {}) as { error?: { code?: unknown; message?: unknown } }
    if (err.error && typeof err.error === 'object') {
      const code =
        typeof err.error.code === 'string' && err.error.code !== '' ? err.error.code : fallback.code
      const message =
        typeof err.error.message === 'string' && err.error.message !== ''
          ? err.error.message
          : fallback.message
      detailed = new ApiError(code, message, 0)
    }
  } catch {
    detailed = null
  }
  throw detailed ?? fallback
}

function toProblem(wire: DiagnoseProblemWire): MathProblem {
  return {
    stem: wire.stem ?? '',
    source: wire.source ?? '',
    knowledge: wire.knowledge ?? '',
    levels: [
      { title: '先想思路', content: wire.levels?.approach ?? '' },
      { title: '再给一点提示', content: wire.levels?.hint ?? '' },
      { title: '看完整解法', content: wire.levels?.solution ?? '' },
    ],
    finalQuestion: wire.finalQuestion ?? '',
  }
}

export async function diagnoseProblem(input: DiagnoseInput, options: { signal?: AbortSignal } = {}): Promise<DiagnoseOutcome> {
  const accepted = await requestJson<JobAcceptedWire>(DIAGNOSE_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
    signal: options.signal,
  })
  let job: JobWire
  try {
    job = await pollJob(accepted.jobId, options)
  } catch (error) {
    if (options.signal?.aborted) throw error
    const fallback = error instanceof ApiError ? error : new ApiError('diagnose_failed', '诊断任务失败', 0)
    await rethrowJobError(accepted.jobId, fallback)
    throw fallback
  }
  const result = (job.result ?? {}) as { problem?: DiagnoseProblemWire; contentItemId?: unknown }
  const problemWire = result.problem
  if (!problemWire || !problemWire.stem || !problemWire.stem.trim()) {
    throw new ApiError('diagnose_empty_result', '诊断结果缺少可用题目文本', 0)
  }
  const contentItemId = typeof result.contentItemId === 'number' ? result.contentItemId : null
  return { problem: toProblem(problemWire), contentItemId }
}

export interface MathVariant {
  id: string
  label: string
  stem: string
  hint: string
  verificationStatus: string
  sourceItemId: number | null
}

interface VariantWire {
  id: string
  label: string
  stem: string
  hint: string
  verificationStatus: string
  sourceItemId: number | null
}

export async function fetchMathVariants(sourceItemId?: number): Promise<MathVariant[]> {
  const params = new URLSearchParams()
  if (sourceItemId !== undefined) params.set('sourceItemId', String(sourceItemId))
  params.set('limit', '50')
  const qs = params.toString()
  return requestJson<VariantWire[]>(`${VARIANTS_PATH}?${qs}`)
}

export async function generateVariant(sourceItemId: number): Promise<void> {
  const accepted = await requestJson<JobAcceptedWire>(VARIANTS_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sourceItemId }),
  })
  try {
    await pollJob(accepted.jobId)
  } catch (error) {
    const fallback =
      error instanceof ApiError ? error : new ApiError('variant_generate_failed', '变式生成失败', 0)
    await rethrowJobError(accepted.jobId, fallback)
  }
}

export interface VariantAttemptInput {
  answer: string
  hintUsed?: boolean
  durationS?: number
}

export interface VariantAttemptResult {
  attemptId: number
  correct: boolean
  mastery: number | null
  nextReviewAt: string | null
  analysis: string
}

interface VariantAttemptWire {
  attemptId: number
  correct: boolean
  mastery: number | null
  nextReviewAt: string | null
  analysis: string
}

export async function attemptVariant(
  itemId: number,
  input: VariantAttemptInput,
): Promise<VariantAttemptResult> {
  if (useMock) {
    // 演示规则：非空作答判对、空作答判错，两条路径均可稳定触发
    await delay()
    const correct = input.answer.trim() !== ''
    return {
      attemptId: 90001,
      correct,
      mastery: correct ? 3 : 1,
      nextReviewAt: correct ? null : '2026-11-22T08:00:00Z',
      analysis: correct
        ? '演示判定：方法迁移到位，分离参数后求导定单调、端点扫尾，结论与标准答案一致。'
        : '演示判定：答案与标准答案不一致，已安排 1 天后的复习，建议回看分层讲解的完整解法后再试。',
    }
  }
  const body: Record<string, unknown> = {
    answer: input.answer,
    hintUsed: input.hintUsed ?? false,
  }
  if (input.durationS !== undefined) body.durationS = input.durationS
  const wire = await requestJson<VariantAttemptWire>(
    `${VARIANTS_PATH}/${encodeURIComponent(String(itemId))}/attempt`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    },
  )
  invalidateTodayBundle()
  return {
    attemptId: wire.attemptId,
    correct: wire.correct,
    mastery: wire.mastery ?? null,
    nextReviewAt: wire.nextReviewAt ?? null,
    analysis: wire.analysis ?? '',
  }
}

export interface MistakeFilters {
  knowledge?: string
  errorType?: string
  status?: string
}

export async function fetchMistakes(filters: MistakeFilters = {}): Promise<MistakeItem[]> {
  if (useMock) {
    await delay()
    return mistakes
  }
  const params = new URLSearchParams()
  if (filters.knowledge) params.set('knowledge', filters.knowledge)
  if (filters.errorType) params.set('error_type', filters.errorType)
  if (filters.status) params.set('status', filters.status)
  params.set('limit', '50')
  const qs = params.toString()
  const items = await requestJson<MistakeWire[]>(`${MISTAKES_PATH}?${qs}`)
  // 后端 status 仅产生 learning/unmastered，均为前端 MistakeStatus 子集
  return items.map((m) => ({ ...m, status: m.status as MistakeStatus }))
}

export interface MasteredResult {
  acknowledged: boolean
  note: string
}

export async function masteredMistake(attemptId: string): Promise<MasteredResult> {
  return requestJson<MasteredResult>(
    `${MISTAKES_PATH}/${encodeURIComponent(attemptId)}/mastered`,
    { method: 'POST' },
  )
}
