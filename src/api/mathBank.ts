import { ApiError, delay, requestJson, requestJsonCached } from './client'
import { useMock } from '@/lib/mode'
import {
  gradeFill,
  gradeMultipleChoice,
  gradeSingleChoice,
  gradeSolution,
  type BankAnswer,
  type PerSubDetail,
  type BankFigure,
  type BankGradeResult,
  type BankOption,
  type BankQuestionFormat,
  type BankScoring,
  type BankScoringStrategy,
  type DifficultyStatus,
  type FigureStatus,
  type ScoreStatus,
  type SelfGrade,
} from '@/components/math/MathGrading'

export type {
  BankAnswer,
  BankFigure,
  DifficultyStatus,
  BankGradeResult,
  BankOption,
  BankQuestionFormat,
  BankScoring,
  BankScoringStrategy,
  FigureStatus,
  ScoreStatus,
  SelfGrade,
}

export interface BankPaper {
  year: number
  paper: string
  paperName: string
  counts: Record<string, number>
  scoringKnown: Record<string, boolean>
}

export interface BankQuestionSummary {
  sourceKey: string
  title: string
  year: number
  paper: string
  paperName: string
  number: number
  questionFormat: BankQuestionFormat
  difficulty: number | null
  difficultyStatus?: DifficultyStatus
  difficultySource?: string | null
  figureStatus: FigureStatus
  needsReview: boolean
  verificationStatus: string
  answerable: boolean
  practiceReady: boolean
  scoring: { maxScore: number | null; strategy: BankScoringStrategy | null; ruleKnown: boolean }
}

export interface BankQuestionDetail {
  sourceKey: string
  title: string
  questionFormat: BankQuestionFormat
  year: number
  paper: string
  paperName: string
  number: number
  difficulty: number | null
  difficultyStatus?: DifficultyStatus
  difficultySource?: string | null
  needsReview: boolean
  warnings: string[]
  verificationStatus: string
  answerable: boolean
  practiceReady: boolean
  figureStatus: FigureStatus
  stem: {
    text: string
    options: BankOption[]
    blankCount: number
    figures: BankFigure[]
    difficultyStatus?: DifficultyStatus
    difficultySource?: string | null
  }
  scoring: BankScoring
  subquestionLabels: string[]
  hasExplanation: boolean
  attribution: string
}

export interface ExpectedAnswer {
  kind: 'single' | 'multiple' | 'fill' | 'solution'
  value?: string | null
  values?: string[] | null
  blanks?: string[][] | null
  final?: string | null
  subanswers?: { label: string; text: string }[]
}

export interface BankExplanation {
  text: string | null
  solutionLatex: string | null
  figures?: BankFigure[] | null
}

export interface BankAttemptResult {
  attemptId: number | null
  correct: boolean | null
  selfAssessedCorrect: boolean | null
  detail: { perOption?: Record<string, boolean> | null; perBlank?: { index: number; label?: string; matched: boolean; accepted: string[] }[] | null; perSub?: PerSubDetail[] | null } | null
  score: number | null
  maxScore: number | null
  scoreStatus: ScoreStatus
  rule: { strategy: BankScoringStrategy | null; known: boolean; method?: string | null }
  expected: ExpectedAnswer | null
  explanation: BankExplanation | null
}

export interface BankQuestionQuery {
  years?: number[]
  papers?: string[]
  formats?: BankQuestionFormat[]
  difficulty?: number | null
  hasFigure?: boolean
  needsReview?: boolean
  cursor?: string | null
  limit?: number
}

export interface BankAttemptInput {
  sourceKey: string
  durationS?: number
  answer: BankAnswer
}

const PAPERS_PATH = '/api/v1/math/bank/papers'
const QUESTIONS_PATH = '/api/v1/math/bank/questions'
const ATTEMPTS_PATH = '/api/v1/math/bank/attempts'

export function camelizeWire(value: unknown): unknown {
  if (Array.isArray(value)) return value.map((item) => camelizeWire(item))
  if (value !== null && typeof value === 'object' && !(value instanceof Date)) {
    const out: Record<string, unknown> = {}
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      const camel = key.replace(/_([a-z0-9])/g, (_full, char: string) => char.toUpperCase())
      out[camel] = camelizeWire(item)
    }
    return out
  }
  return value
}

function queryString(query: BankQuestionQuery): string {
  const params = new URLSearchParams()
  for (const year of query.years ?? []) params.append('year', String(year))
  for (const paper of query.papers ?? []) params.append('paper', paper)
  for (const format of query.formats ?? []) params.append('question_format', format)
  if (query.difficulty != null) params.set('difficulty', String(query.difficulty))
  if (query.hasFigure) params.set('has_figure', 'true')
  if (query.needsReview) params.set('needs_review', 'true')
  if (query.cursor) params.set('cursor', query.cursor)
  params.set('limit', String(query.limit ?? 20))
  const rendered = params.toString()
  return rendered ? `?${rendered}` : ''
}

export async function fetchBankPapers(): Promise<BankPaper[]> {
  if (useMock) {
    await delay()
    return mockPapers()
  }
  const data = camelizeWire(await requestJson<unknown>(PAPERS_PATH)) as { papers: BankPaper[] }
  return data.papers
}

export async function fetchBankQuestions(query: BankQuestionQuery): Promise<{ items: BankQuestionSummary[]; nextCursor: string | null }> {
  if (useMock) {
    await delay()
    return mockSummaries(query)
  }
  return camelizeWire(
    await requestJson<unknown>(`${QUESTIONS_PATH}${queryString(query)}`),
  ) as { items: BankQuestionSummary[]; nextCursor: string | null }
}

export async function fetchBankQuestion(
  sourceKey: string,
  options: { onCacheFallback?: (info: { storedAt: number }) => void } = {},
): Promise<BankQuestionDetail> {
  if (useMock) {
    await delay()
    const detail = mockDetails().find((item) => item.sourceKey === sourceKey)
    if (!detail) throw new ApiError('bank_question_not_found', '题目不存在', 404)
    return detail
  }
  const wire = await requestJsonCached<unknown>(`${QUESTIONS_PATH}/${encodeURIComponent(sourceKey)}`, {
    ttlMs: 60 * 60_000,
    fallbackToCache: true,
    key: `${QUESTIONS_PATH}#${sourceKey}`,
    onCacheFallback: options.onCacheFallback,
  })
  return camelizeWire(wire) as BankQuestionDetail
}

export async function submitBankAttempt(input: BankAttemptInput): Promise<BankAttemptResult> {
  if (useMock) {
    await delay()
    return gradeMockAttempt(input)
  }
  const wire = await requestJson<unknown>(ATTEMPTS_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(toWireRequest(input)),
  })
  return camelizeWire(wire) as BankAttemptResult
}

function toWireRequest(input: BankAttemptInput): unknown {
  return {
    source_key: input.sourceKey,
    duration_s: input.durationS ?? null,
    answer: toWireAnswer(input.answer),
  }
}

function toWireAnswer(answer: BankAnswer): unknown {
  if (answer.kind === 'single') return { kind: 'single', value: answer.value }
  if (answer.kind === 'multiple') return { kind: 'multiple', values: answer.values }
  if (answer.kind === 'fill') return { kind: 'fill', blanks: answer.blanks }
  if (answer.selfGrade) {
    return {
      kind: 'solution',
      text: answer.text,
      self_grade: {
        self_score: answer.selfGrade.selfScore,
        subchecks: answer.selfGrade.subchecks.map((item) => ({ label: item.label, correct: item.correct })),
      },
    }
  }
  return { kind: 'solution', text: answer.text }
}

interface MockRecord {
  detail: BankQuestionDetail
  expected: ExpectedAnswer
  explanation: BankExplanation
}

function mockScoring(
  maxScore: number | null,
  strategy: BankScoringStrategy | null,
  partialRule: Record<string, number> | null,
  ruleKnown: boolean,
): BankScoring {
  return { maxScore, strategy, partialRule, ruleKnown, ruleSource: ruleKnown ? '合成样例评分规则' : null }
}

function mockDetails(): BankQuestionDetail[] {
  return MOCK_RECORDS.map((record) => record.detail)
}

function mockPapers(): BankPaper[] {
  const counts: Record<string, number> = { singleChoice: 1, multipleChoice: 2, fillBlank: 1, solution: 1 }
  return [
    {
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      counts,
      scoringKnown: { singleChoice: true, multipleChoice: true, fillBlank: true, solution: true },
    },
  ]
}

function mockSummaries(query: BankQuestionQuery): { items: BankQuestionSummary[]; nextCursor: string | null } {
  const formats = query.formats && query.formats.length > 0 ? new Set(query.formats) : null
  const items = mockDetails()
    .filter((item) => (formats ? formats.has(item.questionFormat) : true))
    .filter((item) => (query.hasFigure ? item.stem.figures.length > 0 : true))
    .filter((item) => (query.needsReview ? item.needsReview || item.stem.figures.some((figure) => figure.status !== 'ready') : true))
    .map(
      (item): BankQuestionSummary => ({
        sourceKey: item.sourceKey,
        title: item.title,
        year: item.year,
        paper: item.paper,
        paperName: item.paperName,
        number: item.number,
        questionFormat: item.questionFormat,
        difficulty: item.difficulty,
        figureStatus: item.stem.figures.length === 0 ? 'none' : item.stem.figures.some((figure) => figure.status === 'missing') ? 'missing' : item.stem.figures.some((figure) => figure.status === 'pending') ? 'pending' : 'ready',
        needsReview: item.needsReview,
        verificationStatus: item.verificationStatus,
        answerable: item.answerable,
        practiceReady: item.practiceReady,
        difficultyStatus: item.stem.difficultyStatus ?? (item.difficulty === null ? 'unmapped' : 'provided'),
        difficultySource: item.stem.difficultySource ?? null,
        scoring: { maxScore: item.scoring.maxScore, strategy: item.scoring.strategy, ruleKnown: item.scoring.ruleKnown },
      }),
    )
  return { items, nextCursor: null }
}

function gradeMockAttempt(input: BankAttemptInput): BankAttemptResult {
  const record = MOCK_RECORDS.find((item) => item.detail.sourceKey === input.sourceKey)
  if (!record) throw new ApiError('bank_question_not_found', '题目不存在', 404)
  const format = record.detail.questionFormat
  const expectedKind = { single_choice: 'single', multiple_choice: 'multiple', fill_blank: 'fill', solution: 'solution' }[format]
  if (input.answer.kind !== expectedKind) throw new ApiError('bank_answer_kind_mismatch', '题型与答案不匹配', 409)

  if (record.detail.answerable !== true) {
    throw new ApiError('bank_question_not_answerable', '本题结构待补，暂不可作答', 409)
  }

  let graded: BankGradeResult
  try {
    if (input.answer.kind === 'single') {
      graded = gradeSingleChoice(record.expected.value ?? '', input.answer.value, record.detail.scoring)
    } else if (input.answer.kind === 'multiple') {
      if (input.answer.values.length < 1) throw new ApiError('bank_answer_invalid', '至少选择 1 项', 422)
      graded = gradeMultipleChoice(record.expected.values ?? [], input.answer.values, record.detail.scoring)
    } else if (input.answer.kind === 'fill') {
      if (input.answer.blanks.length !== record.detail.stem.blankCount) throw new ApiError('bank_answer_invalid', '空数不匹配', 422)
      graded = gradeFill(record.expected.blanks ?? [], input.answer.blanks, record.detail.scoring)
    } else {
      graded = gradeSolution(record.detail.scoring, input.answer.selfGrade)
    }
  } catch (error) {
    if (error instanceof ApiError) throw error
    const message = error instanceof Error ? error.message : ''
    if (message === 'self_score_out_of_range') throw new ApiError('bank_self_score_out_of_range', '自评分超出范围', 422)
    if (message === 'self_score_without_max') throw new ApiError('bank_self_score_without_max', '本卷评分规则未提供，不打自评分', 422)
    throw new ApiError('bank_answer_invalid', '答案格式无法提交', 422)
  }

  return {
    attemptId: MOCK_ATTEMPT_ID++,
    correct: graded.correct,
    selfAssessedCorrect: graded.selfAssessedCorrect,
    detail: graded.detail,
    score: graded.score,
    maxScore: graded.maxScore,
    scoreStatus: graded.scoreStatus,
    rule: { strategy: record.detail.scoring.strategy, known: record.detail.scoring.ruleKnown },
    expected: record.expected,
    explanation: record.explanation,
  }
}

let MOCK_ATTEMPT_ID = 1000

const MOCK_FIGURE: BankFigure = { path: '/math/figures/fixture/q01.svg', alt: '合成示意图', status: 'pending' }

const MOCK_RECORDS: MockRecord[] = [
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q01',
      title: '合成样例 单选 1',
      answerable: true,
      figureStatus: 'pending',
      verificationStatus: 'pending',
      practiceReady: false,
      questionFormat: 'single_choice',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 1,
      difficulty: 2,
      needsReview: false,
      warnings: [],
      stem: {
        text: '已知 \\(a=1\\)，则 \\(a+1=\\)（\\quad）',
        options: [
          { key: 'A', text: '\\(1\\)' },
          { key: 'B', text: '\\(2\\)' },
          { key: 'C', text: '\\(3\\)' },
          { key: 'D', text: '\\(4\\)' },
        ],
        blankCount: 0,
        figures: [MOCK_FIGURE],
      },
      scoring: mockScoring(5, 'all_or_nothing', null, true),
      subquestionLabels: [],
      hasExplanation: true,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'single', value: 'B' },
    explanation: { text: '\\(a+1=2\\)', solutionLatex: '由 \\(a=1\\) 得 \\(a+1=2\\)。', figures: [] },
  },
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q02',
      title: '合成样例 多选 2',
      answerable: true,
      figureStatus: 'none',
      verificationStatus: 'verified',
      practiceReady: true,
      questionFormat: 'multiple_choice',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 2,
      difficulty: 2,
      needsReview: false,
      warnings: [],
      stem: {
        text: '下列结论正确的是（\\quad）',
        options: [
          { key: 'A', text: '\\(1=0\\)' },
          { key: 'B', text: '\\(2>1\\)' },
          { key: 'C', text: '\\(3>2\\)' },
          { key: 'D', text: '\\(4<3\\)' },
        ],
        blankCount: 0,
        figures: [],
      },
      scoring: mockScoring(5, 'partial_credit', { full: 5, partial: 2, zero: 0 }, true),
      subquestionLabels: [],
      hasExplanation: true,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'multiple', values: ['B', 'C'] },
    explanation: { text: null, solutionLatex: 'B、C 正确。', figures: [] },
  },
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q03',
      title: '合成样例 填空 3',
      answerable: true,
      figureStatus: 'none',
      verificationStatus: 'verified',
      practiceReady: true,
      questionFormat: 'fill_blank',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 3,
      difficulty: 2,
      needsReview: false,
      warnings: [],
      stem: {
        text: '已知 \\(a=1\\)，则 \\(a+1=\\)\\fillinblank{}，\\(a+2=\\)\\fillinblank{}。',
        options: [],
        blankCount: 2,
        figures: [],
      },
      scoring: mockScoring(5, 'per_blank', null, true),
      subquestionLabels: [],
      hasExplanation: true,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'fill', blanks: [['2'], ['3', '3.0']] },
    explanation: { text: null, solutionLatex: '逐空代入得 2 与 3。', figures: [] },
  },
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q04',
      title: '合成样例 解答 4',
      answerable: true,
      figureStatus: 'none',
      verificationStatus: 'verified',
      practiceReady: true,
      questionFormat: 'solution',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 4,
      difficulty: 3,
      needsReview: false,
      warnings: [],
      stem: {
        text: '已知 \\(a=1\\)。（1）求 \\(a+1\\)；（2）求 \\(a+2\\)。',
        options: [],
        blankCount: 0,
        figures: [],
      },
      scoring: mockScoring(12, 'rubric', null, true),
      subquestionLabels: ['1', '2'],
      hasExplanation: true,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'solution', final: null, subanswers: [{ label: '1', text: '\\(a+1=2\\)' }, { label: '2', text: '\\(a+2=3\\)' }] },
    explanation: { text: null, solutionLatex: '（1）2；（2）3。', figures: [] },
  },
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q05',
      title: '合成样例 多选 5（规则未知）',
      answerable: true,
      figureStatus: 'none',
      verificationStatus: 'pending',
      practiceReady: true,
      questionFormat: 'multiple_choice',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 5,
      difficulty: 2,
      needsReview: true,
      warnings: ['scoring_rule_missing'],
      stem: {
        text: '下列结论正确的是（\\quad）',
        options: [
          { key: 'A', text: '\\(1=0\\)' },
          { key: 'B', text: '\\(2>1\\)' },
          { key: 'C', text: '\\(3>2\\)' },
          { key: 'D', text: '\\(4<3\\)' },
        ],
        blankCount: 0,
        figures: [],
      },
      scoring: mockScoring(null, null, null, false),
      subquestionLabels: [],
      hasExplanation: true,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'multiple', values: ['B', 'C'] },
    explanation: { text: null, solutionLatex: 'B、C 正确。', figures: [] },
  },
  {
    detail: {
      sourceKey: 'gaokao-math:2030:fixture:q06',
      title: '合成样例 单选 6（图选项 · 缺答案）',
      answerable: false,
      figureStatus: 'pending',
      verificationStatus: 'pending',
      practiceReady: false,
      questionFormat: 'single_choice',
      year: 2030,
      paper: 'fixture',
      paperName: '2030年合成样例卷',
      number: 6,
      difficulty: null,
      needsReview: true,
      warnings: ['answer_missing'],
      stem: {
        text: '如图所示的图形是（\\quad）',
        options: [
          { key: 'A', text: '\\(\\triangle\\)' },
          { key: 'B', text: '\\(\\square\\)' },
          { key: 'C', text: null, figure: { path: '/math/figures/fixture/q06_c.png', alt: '选项 C 示意图', status: 'pending', sourceRef: 'img/2030/fixture/q06_c', kind: 'tikz', sha256: null } },
          { key: 'D', text: null, figure: { path: '/math/figures/fixture/q06_d.png', alt: '选项 D 示意图', status: 'missing', sourceRef: 'img/2030/fixture/q06_d', kind: 'tikz', sha256: null } },
        ],
        blankCount: 0,
        figures: [],
        difficultyStatus: 'unmapped',
      },
      scoring: mockScoring(5, 'all_or_nothing', null, true),
      subquestionLabels: [],
      hasExplanation: false,
      attribution: '合成样例 · fixture（CC BY-SA 4.0）',
    },
    expected: { kind: 'single', value: null },
    explanation: { text: null, solutionLatex: null, figures: [] },
  },
]
