export type BankQuestionFormat = 'single_choice' | 'multiple_choice' | 'fill_blank' | 'solution'

export type BankScoringStrategy = 'all_or_nothing' | 'partial_credit' | 'per_blank' | 'rubric' | 'manual'

export type ScoreStatus = 'scored' | 'rule_unknown' | 'self' | 'none'

export type FigureStatus = 'ready' | 'pending' | 'missing' | 'none'

export interface BankOption {
  key: string
  text: string | null
  figure?: BankFigure | null
}

export interface BankFigure {
  path: string
  alt: string | null
  status: FigureStatus
  sourceRef?: string | null
  kind?: string | null
  sha256?: string | null
}

export interface BankScoring {
  maxScore: number | null
  strategy: BankScoringStrategy | null
  partialRule: Record<string, number> | null
  ruleKnown: boolean
  ruleSource: string | null
}

export type DifficultyStatus = 'provided' | 'estimated' | 'unmapped'

export interface SelfSubcheck {
  label: string
  correct: boolean
}

export interface SelfGrade {
  selfScore: number | null
  subchecks: SelfSubcheck[]
}

export type BankAnswer =
  | { kind: 'single'; value: string }
  | { kind: 'multiple'; values: string[] }
  | { kind: 'fill'; blanks: string[] }
  | { kind: 'solution'; text: string; selfGrade?: SelfGrade }

export interface PerBlankDetail {
  index: number
  label?: string
  matched: boolean
  accepted: string[]
}

export interface PerSubDetail {
  label: string
  correct: boolean
}

export interface BankGradeResult {
  correct: boolean | null
  selfAssessedCorrect: boolean | null
  detail: { perOption?: Record<string, boolean> | null; perBlank?: PerBlankDetail[] | null; perSub?: PerSubDetail[] | null } | null
  score: number | null
  maxScore: number | null
  scoreStatus: ScoreStatus
}

export interface ExpectedShape {
  kind?: string
  value?: string | null
  values?: string[] | null
}

export interface OptionReveal {
  perOption: Record<string, boolean>
  expectedKeys: string[]
}

export function optionReveal(result: { detail?: BankGradeResult['detail']; expected?: ExpectedShape | null } | null): OptionReveal | null {
  const perOption = result?.detail?.perOption ?? null
  if (!perOption) return null
  const expected = result?.expected ?? null
  const expectedKeys = expected?.values ?? (expected?.value ? [expected.value] : [])
  return { perOption, expectedKeys }
}

export type SelfGradeCheck =
  | { ok: true; grade: SelfGrade }
  | { ok: false; error: 'self_score_out_of_range' | 'self_score_without_max' | 'self_score_invalid' }

const OPTION_KEY_RE = /^[A-D]$/

export function buildSingleAnswer(value: string): BankAnswer {
  const key = value.trim().toUpperCase()
  if (!OPTION_KEY_RE.test(key)) throw new Error('bank_answer_invalid')
  return { kind: 'single', value: key }
}

export function buildMultipleAnswer(values: string[]): BankAnswer {
  const keys = [...new Set(values.map((item) => item.trim().toUpperCase()).filter((item) => OPTION_KEY_RE.test(item)))].sort()
  if (keys.length < 1) throw new Error('bank_answer_invalid')
  return { kind: 'multiple', values: keys }
}

export function buildFillAnswer(blanks: string[]): BankAnswer {
  if (blanks.length < 1) throw new Error('bank_answer_invalid')
  return { kind: 'fill', blanks: blanks.map((item) => item.trim()) }
}

export function buildSolutionAnswer(text: string, selfGrade?: SelfGrade): BankAnswer {
  const trimmed = text.trim()
  if (!trimmed) throw new Error('bank_answer_invalid')
  if (selfGrade) return { kind: 'solution', text: trimmed, selfGrade }
  return { kind: 'solution', text: trimmed }
}

export function checkSelfGrade(selfScore: number | null, subchecks: SelfSubcheck[], scoring: BankScoring): SelfGradeCheck {
  const grade: SelfGrade = { selfScore, subchecks }
  if (selfScore === null) return { ok: true, grade }
  if (typeof selfScore !== 'number' || !Number.isFinite(selfScore)) return { ok: false, error: 'self_score_invalid' }
  if (!scoring.ruleKnown || scoring.maxScore === null) return { ok: false, error: 'self_score_without_max' }
  if (selfScore < 0 || selfScore > scoring.maxScore) return { ok: false, error: 'self_score_out_of_range' }
  return { ok: true, grade }
}

export function numberFillMarkers(text: string): string {
  let index = 0
  return text.replace(/\\fillinblank\{[^{}]*\}/g, () => {
    index += 1
    return `[第 ${index} 空]`
  })
}

function setsEqual(left: string[], right: string[]): boolean {
  const a = [...new Set(left)].sort()
  const b = [...new Set(right)].sort()
  return a.length === b.length && a.every((item, i) => item === b[i])
}

function partialScore(scoring: BankScoring, key: 'full' | 'partial' | 'zero'): number | null {
  if (!scoring.ruleKnown || scoring.partialRule === null) return null
  const value = scoring.partialRule[key]
  return typeof value === 'number' ? value : null
}

export function gradeSingleChoice(expected: string, selected: string, scoring: BankScoring): BankGradeResult {
  const correct = expected.toUpperCase() === selected.toUpperCase()
  const known = scoring.ruleKnown && scoring.maxScore !== null
  return {
    correct,
    selfAssessedCorrect: null,
    detail: { perOption: { [expected.toUpperCase()]: correct } },
    score: known ? (correct ? scoring.maxScore : 0) : null,
    maxScore: scoring.maxScore,
    scoreStatus: known ? 'scored' : 'rule_unknown',
  }
}

export function gradeMultipleChoice(expected: string[], selected: string[], scoring: BankScoring): BankGradeResult {
  const expectedKeys = [...new Set(expected.map((item) => item.toUpperCase()))].sort()
  const selectedKeys = [...new Set(selected.map((item) => item.toUpperCase()))].sort()
  const correct = setsEqual(expectedKeys, selectedKeys)
  const hasWrong = selectedKeys.some((key) => !expectedKeys.includes(key))
  const perOption: Record<string, boolean> = {}
  for (const key of new Set([...expectedKeys, ...selectedKeys])) {
    perOption[key] = expectedKeys.includes(key) === selectedKeys.includes(key)
  }
  const ruleKey = correct ? 'full' : hasWrong ? 'zero' : 'partial'
  const score = partialScore(scoring, ruleKey)
  return {
    correct,
    selfAssessedCorrect: null,
    detail: { perOption },
    score,
    maxScore: scoring.maxScore,
    scoreStatus: score === null ? 'rule_unknown' : 'scored',
  }
}

export function gradeFill(expected: string[][], submitted: string[], scoring: BankScoring): BankGradeResult {
  const perBlank: PerBlankDetail[] = expected.map((accepted, index) => {
    const given = (submitted[index] ?? '').trim()
    const matched = accepted.some((item) => item.trim() === given)
    return { index, label: String(index + 1), matched, accepted }
  })
  const correct = perBlank.every((item) => item.matched)
  const maxScore = scoring.maxScore
  let score: number | null = null
  if (scoring.ruleKnown && maxScore !== null) {
    if (scoring.strategy === 'all_or_nothing') score = correct ? maxScore : 0
    else if (scoring.strategy === 'per_blank') {
      const matched = perBlank.filter((item) => item.matched).length
      score = Math.round((maxScore * matched) / perBlank.length * 100) / 100
    }
  }
  return {
    correct,
    selfAssessedCorrect: null,
    detail: { perBlank },
    score,
    maxScore: scoring.maxScore,
    scoreStatus: score === null ? 'rule_unknown' : 'scored',
  }
}

export function gradeSolution(scoring: BankScoring, selfGrade?: SelfGrade): BankGradeResult {
  if (!selfGrade) {
    return {
      correct: null,
      selfAssessedCorrect: null,
      detail: null,
      score: null,
      maxScore: scoring.maxScore,
      scoreStatus: 'none',
    }
  }
  const check = checkSelfGrade(selfGrade.selfScore, selfGrade.subchecks, scoring)
  if ('error' in check) throw new Error(check.error)
  const selfAssessedCorrect = check.grade.subchecks.length > 0 ? check.grade.subchecks.every((item) => item.correct) : null
  const score = check.grade.selfScore
  return {
    correct: null,
    selfAssessedCorrect,
    detail: { perSub: check.grade.subchecks.map((item) => ({ label: item.label, correct: item.correct })) },
    score,
    maxScore: scoring.maxScore,
    scoreStatus: 'self',
  }
}

export function scoreLine(result: BankGradeResult): string {
  if (result.scoreStatus === 'rule_unknown') return '本卷评分规则未提供，不显示估分'
  if (result.scoreStatus === 'none') return '本题不自动评分'
  const max = result.maxScore
  if (result.scoreStatus === 'self') {
    if (result.score === null || max === null) return '已记录自评（本卷评分规则未提供，不显示估分）'
    return `自评 ${result.score} / ${max} 分`
  }
  if (result.score === null || max === null) return '本卷评分规则未提供，不显示估分'
  if (result.correct === true) return `答对了，得 ${result.score} / ${max} 分`
  if (result.score > 0) return `部分正确，按本卷规则得 ${result.score} / ${max} 分`
  return `得 ${result.score} / ${max} 分`
}

export function selfAssessedLine(selfAssessedCorrect: boolean | null): string | null {
  if (selfAssessedCorrect === null) return null
  return selfAssessedCorrect ? '自评：小问全对' : '自评：有小问未对'
}

export function fillSummaryLine(result: BankGradeResult): string | null {
  const perBlank = result.detail?.perBlank ?? null
  if (!perBlank || perBlank.length === 0) return null
  const matched = perBlank.filter((item) => item.matched).length
  return `对 ${matched} / ${perBlank.length} 空`
}

export function difficultyLabel(difficulty: number | null, status?: DifficultyStatus | null): string | null {
  if (status === 'unmapped') return null
  if (difficulty === null || !Number.isFinite(difficulty)) return null
  if (status === 'estimated') return `估算难度 ${difficulty} / 3`
  return `难度 ${difficulty} / 3`
}

export function objectiveGradeDisabled(answerable: boolean | null | undefined): boolean {
  return answerable !== true
}

export function toggleFilter<T>(list: T[], item: T): T[] {
  return list.includes(item) ? list.filter((entry) => entry !== item) : [...list, item]
}

export type SelfScoreParse = { status: 'empty' } | { status: 'value'; value: number } | { status: 'invalid' }

export function parseSelfScoreInput(raw: string | number | null | undefined): SelfScoreParse {
  if (raw === null || raw === undefined) return { status: 'empty' }
  if (typeof raw === 'number') {
    return Number.isFinite(raw) ? { status: 'value', value: raw } : { status: 'invalid' }
  }
  if (typeof raw !== 'string') return { status: 'invalid' }
  const trimmed = raw.trim()
  if (trimmed === '') return { status: 'empty' }
  const parsed = Number(trimmed)
  if (!Number.isFinite(parsed)) return { status: 'invalid' }
  return { status: 'value', value: parsed }
}
