import { safeWebUrl } from '../../api/web-search'

export interface RawFigureRef {
  status?: unknown
  [key: string]: unknown
}

export interface RawQuestionRecord {
  source_key?: unknown
  difficulty?: unknown
  verification_status?: unknown
  stem?: {
    question_format?: unknown
    title?: unknown
    text?: unknown
    difficulty_status?: unknown
    needs_review?: unknown
    warnings?: unknown
    options?: { key?: unknown; text?: unknown; figure?: RawFigureRef | null; [key: string]: unknown }[]
    figures?: RawFigureRef[]
    scoring?: { max_score?: unknown; rule_known?: unknown; [key: string]: unknown }
    [key: string]: unknown
  }
  answer?: unknown
  explanation?: unknown
  [key: string]: unknown
}

export type RecordsParse =
  | { ok: true; records: RawQuestionRecord[] }
  | { ok: false; message: string }

export interface RecordSummary {
  sourceKey: string
  title: string
  format: string
  needsReview: boolean
  estimatedDifficulty: boolean
  gaps: { answer: boolean; score: boolean; difficulty: boolean; figure: boolean }
}

export interface PreviewRef {
  draft_id: number
  version: number
  preview_token: string | null
}

export interface ApplyGate {
  isOwner: boolean
  mockMode: boolean
  confirmChecked: boolean
  unsaved: boolean
  reportValid: boolean | null
  preview: PreviewRef | null
  draft: { id: number; version: number }
}

export interface ExtractMeta {
  license: string | null
  permission_evidence: string
  year: number | null
  paper: string
  revision: string
}

const REVISION_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/
const PAPER_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

const FORMAT_LABELS: Record<string, string> = {
  single_choice: '单选题',
  multiple_choice: '多选题',
  fill_blank: '填空题',
  solution: '解答题',
}

const DRAFT_STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  validated: '已校验',
  conflict: '有冲突',
  applied: '已写入',
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export function parseRecordsText(text: string): RecordsParse {
  const trimmed = text.trim()
  if (trimmed === '') return { ok: true, records: [] }
  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch (error) {
    const message = error instanceof Error ? error.message : '无法解析'
    return { ok: false, message: `JSON 语法错误：${message}` }
  }
  if (!Array.isArray(parsed)) return { ok: false, message: 'records 需要是题目对象组成的数组' }
  for (let index = 0; index < parsed.length; index += 1) {
    const item = parsed[index]
    if (!isRecord(item)) return { ok: false, message: `第 ${index + 1} 条不是题目对象` }
  }
  return { ok: true, records: parsed as RawQuestionRecord[] }
}

export function serializeRecords(records: RawQuestionRecord[]): string {
  return JSON.stringify(records, null, 2)
}

export function questionFormatLabel(format: unknown): string {
  return typeof format === 'string' && FORMAT_LABELS[format] ? FORMAT_LABELS[format] : '题型未知'
}

export function draftStatusLabel(status: unknown): string {
  return typeof status === 'string' && DRAFT_STATUS_LABELS[status] ? DRAFT_STATUS_LABELS[status] : '状态未知'
}

export function captureStatusText(status: unknown): string {
  if (status === 'ready') return '文字已提取'
  if (status === 'needs_ocr') return '需要 OCR，文字未提取'
  if (status === 'unavailable') return '无法提取文字'
  return '状态未知'
}

function explanationUsable(explanation: unknown): boolean {
  if (!isRecord(explanation)) return false
  return textOr(explanation.text).trim() !== '' || textOr(explanation.solution_latex).trim() !== ''
}

function validSubanswers(answer: Record<string, unknown>): number {
  const subs = Array.isArray(answer.subanswers) ? answer.subanswers : []
  return subs.filter(
    (sub) => isRecord(sub) && textOr(sub.label).trim() !== '' && textOr(sub.text).trim() !== '',
  ).length
}

export function answerLooksUnknown(record: RawQuestionRecord): boolean {
  const answer = record.answer
  if (!isRecord(answer)) return true
  const kind = textOr(answer.kind)
  if (kind === 'single') return textOr(answer.value).trim() === ''
  if (kind === 'multiple') return !stringsOf(answer.values).some((item) => item.trim() !== '')
  if (kind === 'fill') {
    const groups = Array.isArray(answer.blanks) ? answer.blanks : []
    return !groups.some((group) => stringsOf(group).some((item) => item.trim() !== ''))
  }
  if (kind === 'solution') {
    if (validSubanswers(answer) > 0) return false
    if (textOr(answer.final).trim() !== '') return false
    return !explanationUsable(record.explanation)
  }
  return true
}

export function pendingFigureCount(record: RawQuestionRecord): number {
  const stem = isRecord(record.stem) ? record.stem : {}
  const figures: { status?: unknown }[] = []
  if (Array.isArray(stem.figures)) figures.push(...stem.figures.filter(isRecord))
  if (Array.isArray(stem.options)) {
    for (const option of stem.options) {
      const figure = isRecord(option) && isRecord(option.figure) ? option.figure : null
      if (figure) figures.push(figure)
    }
  }
  const explanation = record.explanation
  if (isRecord(explanation) && Array.isArray(explanation.figures)) {
    figures.push(...explanation.figures.filter(isRecord))
  }
  return figures.filter((figure) => figure.status !== 'ready').length
}

export function recordSummary(record: RawQuestionRecord): RecordSummary {
  const stem = isRecord(record.stem) ? record.stem : {}
  const scoring = isRecord(stem.scoring) ? stem.scoring : {}
  return {
    sourceKey: typeof record.source_key === 'string' ? record.source_key : '（缺 source_key）',
    title: typeof stem.title === 'string' && stem.title.trim() !== '' ? stem.title : '（缺标题）',
    format: questionFormatLabel(stem.question_format),
    needsReview: stem.needs_review === true,
    estimatedDifficulty: stem.difficulty_status === 'estimated',
    gaps: {
      answer: answerLooksUnknown(record),
      score: scoring.max_score === null || scoring.max_score === undefined,
      difficulty: record.difficulty === null || record.difficulty === undefined,
      figure: pendingFigureCount(record) > 0,
    },
  }
}

export function recordGaps(summary: RecordSummary): string[] {
  const tags: string[] = []
  if (summary.gaps.answer) tags.push('答案未知')
  if (summary.gaps.score) tags.push('分值待定')
  if (summary.gaps.difficulty) tags.push('难度未标注')
  if (summary.estimatedDifficulty) tags.push('难度为估算')
  if (summary.gaps.figure) tags.push('图待补')
  if (summary.needsReview) tags.push('待复核')
  return tags
}

export function newRevision(now: Date = new Date()): string {
  const pad = (value: number, size: number) => String(value).padStart(size, '0')
  return (
    `${now.getFullYear()}${pad(now.getMonth() + 1, 2)}${pad(now.getDate(), 2)}` +
    `${pad(now.getHours(), 2)}${pad(now.getMinutes(), 2)}${pad(now.getSeconds(), 2)}`
  )
}

export function revisionValid(revision: string): boolean {
  return REVISION_PATTERN.test(revision)
}

export function previewIsStale(preview: PreviewRef | null, draft: { id: number; version: number }): boolean {
  if (preview === null) return true
  return preview.draft_id !== draft.id || preview.version !== draft.version
}

export function canApply(gate: ApplyGate): boolean {
  return (
    gate.isOwner &&
    !gate.mockMode &&
    gate.confirmChecked &&
    !gate.unsaved &&
    gate.reportValid === true &&
    !previewIsStale(gate.preview, gate.draft) &&
    typeof gate.preview?.preview_token === 'string' &&
    gate.preview.preview_token !== ''
  )
}

export function applyBlockedReason(gate: ApplyGate): string | null {
  if (gate.mockMode) return '演示模式不写入题库'
  if (!gate.isOwner) return '只有站长可以写入公共题库'
  if (gate.unsaved) return '草稿有未保存的修改，先保存再校验'
  if (gate.reportValid !== true) return '先完成校验预览'
  if (previewIsStale(gate.preview, gate.draft)) return '预览已过期，请重新校验'
  if (!gate.confirmChecked) return '请先勾选核对确认'
  return null
}

export interface SubmissionState {
  submitted_at?: string | null
  review_draft_id?: number | null
}

export function submissionStateLabel(draft: SubmissionState): string | null {
  if (draft.review_draft_id !== null && draft.review_draft_id !== undefined) return '站长已接收'
  if (draft.submitted_at) return '已交站长'
  return null
}

export function draftEditable(draft: SubmissionState): boolean {
  return !draft.submitted_at
}

export function withdrawBlockedReason(draft: SubmissionState): string | null {
  if (draft.review_draft_id !== null && draft.review_draft_id !== undefined) {
    return '站长已接收，无法撤回；这不代表已公开发布。'
  }
  if (!draft.submitted_at) return '这份草稿还没提交复核。'
  return null
}

export function submitBlockedReason(input: { submitted: boolean; dirty: boolean; confirmChecked: boolean }): string | null {
  if (input.submitted) return '已提交，等待站长接收。'
  if (input.dirty) return '草稿有未保存的修改，先保存再提交。'
  if (!input.confirmChecked) return '请先勾选同意交给站长复核'
  return null
}

export function metadataGaps(meta: ExtractMeta): string[] {
  const gaps: string[] = []
  if (meta.license === null) gaps.push('授权许可未知：仍可整理草稿，但严格校验会拦住入库')
  if (meta.permission_evidence.trim() === '') gaps.push('还没写授权依据，入库前必须补上')
  if (meta.year === null) gaps.push('还没选年份')
  if (!PAPER_PATTERN.test(meta.paper)) gaps.push('卷种代号用小写字母或数字，多段用 - 连接，例如 new-2')
  if (!revisionValid(meta.revision)) gaps.push('修订号需为字母或数字开头的短串，例如 20261127153000')
  return gaps
}

export function normalizeIntakeUrl(value: string): string | null {
  return safeWebUrl(value)
}

export interface ReasoningPayloadInput {
  model: string
  hasThinkingToggle: boolean
  effortSelectable: boolean
  reasoningEnabled: boolean
  reasoningEffort: string
}

export interface ReasoningPayload {
  model?: string
  reasoning_enabled?: boolean
  reasoning_effort?: string
}

export function reasoningPayload(input: ReasoningPayloadInput): ReasoningPayload {
  const payload: ReasoningPayload = {}
  const model = input.model.trim()
  if (model !== '') payload.model = model
  if (input.hasThinkingToggle) payload.reasoning_enabled = input.reasoningEnabled
  const effort = input.reasoningEffort.trim()
  if (input.effortSelectable && effort !== '' && (input.reasoningEnabled || !input.hasThinkingToggle)) {
    payload.reasoning_effort = effort
  }
  return payload
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return '（空）'
  if (typeof value === 'string') return value.trim() === '' ? '（空）' : value.slice(0, 160)
  try {
    return JSON.stringify(value).slice(0, 160)
  } catch {
    return String(value).slice(0, 160)
  }
}

export interface AiTargetMeta {
  goal: string
  year: number | null
  paper: string
  license: string | null
}

export function buildAiRequest(meta: AiTargetMeta): string {
  const goal = meta.goal.trim() === '' ? '找高考数学真题，优先补答案、解析或图形有缺口的题' : meta.goal.trim()
  const year = meta.year === null ? '不限' : String(meta.year)
  const paper = meta.paper.trim() === '' ? '不限' : meta.paper.trim()
  const license = meta.license === null ? '未知，先只整理草稿并写清来源' : meta.license
  return [
    '请帮我在公开网页里找高考数学真题，整理成题库候选草稿。',
    `目标：${goal}`,
    `年份：${year}`,
    `卷种：${paper}`,
    `授权许可：${license}`,
    '要求：每题保留来源链接和授权依据；答案、分值、难度没有依据就留空；缺图就标待补；不要直接写入公共题库，只生成候选草稿并回给我草稿链接。',
  ].join('\n')
}

export function buildIntakeContextContent(meta: AiTargetMeta): string {
  const year = meta.year === null ? '不限' : String(meta.year)
  const paper = meta.paper.trim() === '' ? '不限' : meta.paper.trim()
  const license = meta.license === null ? '未知（只能整理草稿，入库前要补授权）' : meta.license
  const content = [
    '数学题库扩充工作台。流程：抓取来源 → 整理候选草稿 → 校验看差异 → 站长确认写入（仍待复核）。',
    '契约要点：四种题型（单选、多选、填空、解答）；每题记录来源与授权依据；不知道的答案、分值、难度一律留空；估算难度要写依据，不算官方；缺图标待补，转载图要授权，必要时用 MathLab 重绘并记录；写入前有校验预览和逐题差异，改过要重新校验。',
    `本次目标：${meta.goal.trim() === '' ? '找高考数学真题，优先补有缺口的题' : meta.goal.trim()}`,
    `年份：${year}；卷种：${paper}；授权许可：${license}`,
    '你可以抓取网页、下载附件并整理题目，产出候选草稿后给我 ?draftId= 的工作台链接，我在网页里核对。',
  ].join('\n')
  return content.length > 2000 ? `${content.slice(0, 1980)}\n（内容过长，已截断。）` : content
}

export interface ValuePreview {
  short: string
  full: string
  truncated: boolean
}

export interface AnswerLine {
  label: string
  text: string
}

export interface RecordAnswerView {
  kind: string
  lines: AnswerLine[]
  raw: string
}

export interface RecordExplanationView {
  text: string | null
  solutionLatex: string | null
  raw: string
}

export interface RecordSourceView {
  url: string | null
  urlHref: string | null
  license: string | null
  permissionEvidence: string | null
  repo: string | null
  repoCommit: string | null
  revision: string | null
  upstream: string | null
  file: string | null
  raw: string
}

export interface EditorFingerprintParts {
  title: string
  revision: string
  notes: string
  recordsText: string
  captureIds: number[]
}

export interface SaveSnapshot {
  epoch: number
  draftId: number
  fingerprint: string
}

export const CAPTURE_SELECT_MAX = 3
export const UPLOAD_MAX_BYTES = 8 * 1024 * 1024

function safeJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2) ?? String(value)
  } catch {
    return String(value)
  }
}

function textOr(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback
}

export function normalizeMathSource(value: string): string {
  const text = value.trim()
  if (text === '') return text
  if (/\\\(|\\\[|\$/.test(text)) return text
  const normalized = text.replace(/\\varnothing\b/g, '\\emptyset')
  if (/\\(?:mathbb|mathbf|mathrm|mathcal|emptyset|frac|sqrt)\b/.test(normalized)) return `\\(${normalized}\\)`
  return text
}

function stringsOf(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
}

export function valuePreview(value: unknown, max = 80): ValuePreview {
  let full: string
  if (value === null || value === undefined) full = '（空）'
  else if (typeof value === 'string') full = value.trim() === '' ? '（空）' : value
  else full = safeJson(value)
  const short = full.length > max ? `${full.slice(0, max)}…` : full
  return { short, full, truncated: short !== full }
}

export function recordAnswerView(record: RawQuestionRecord): RecordAnswerView | null {
  const answer = record.answer
  if (!isRecord(answer)) return null
  const kind = textOr(answer.kind, 'unknown')
  const lines: AnswerLine[] = []
  if (kind === 'single') {
    const value = textOr(answer.value).trim()
    if (value !== '') lines.push({ label: '答案', text: value })
  } else if (kind === 'multiple') {
    const values = stringsOf(answer.values)
    if (values.length > 0) lines.push({ label: '答案', text: values.join('、') })
  } else if (kind === 'fill') {
    const groups = Array.isArray(answer.blanks) ? answer.blanks : []
    groups.forEach((group, index) => {
      const items = stringsOf(group)
      if (items.length > 0) lines.push({ label: `第 ${index + 1} 空`, text: items.join(' 或 ') })
    })
  } else if (kind === 'solution') {
    const subs = Array.isArray(answer.subanswers) ? answer.subanswers : []
    for (const sub of subs) {
      if (isRecord(sub) && typeof sub.label === 'string' && typeof sub.text === 'string') {
        lines.push({ label: `（${sub.label}）`, text: sub.text })
      }
    }
    const final = textOr(answer.final).trim()
    if (final !== '') lines.push({ label: '最终结果', text: final })
  }
  const mention = textOr(answer.final_answer_mention).trim()
  if (mention !== '') lines.push({ label: '解析提及', text: mention })
  return { kind, lines, raw: safeJson(answer) }
}

export function recordExplanationView(record: RawQuestionRecord): RecordExplanationView | null {
  const explanation = record.explanation
  if (!isRecord(explanation)) return null
  const text = textOr(explanation.text).trim()
  const solutionLatex = textOr(explanation.solution_latex).trim()
  return {
    text: text === '' ? null : text,
    solutionLatex: solutionLatex === '' ? null : solutionLatex,
    raw: safeJson(explanation),
  }
}

export function recordSourceView(record: RawQuestionRecord): RecordSourceView {
  const stem = isRecord(record.stem) ? record.stem : null
  const source = stem !== null && isRecord(stem.source) ? stem.source : null
  const pick = (key: string): string | null => {
    if (source === null) return null
    const value = textOr(source[key]).trim()
    return value === '' ? null : value
  }
  const url = pick('url')
  return {
    url,
    urlHref: url === null ? null : normalizeIntakeUrl(url),
    license: pick('license'),
    permissionEvidence: pick('permission_evidence'),
    repo: pick('repo'),
    repoCommit: pick('repo_commit'),
    revision: pick('revision'),
    upstream: pick('upstream'),
    file: pick('file'),
    raw: source === null ? '{}' : safeJson(source),
  }
}

export function recordDifficultyBasis(record: RawQuestionRecord): string | null {
  const stem = isRecord(record.stem) ? record.stem : null
  const value = stem === null ? null : textOr(stem.difficulty_source).trim()
  return value === null || value === '' ? null : value
}

export function applySourceLicense(
  records: RawQuestionRecord[],
  input: { license: string; permission_evidence: string },
): RawQuestionRecord[] {
  const evidence = input.permission_evidence.trim()
  return records.map((record) => {
    const stem = record.stem
    if (!isRecord(stem)) return record
    const source = isRecord(stem.source) ? { ...stem.source } : {}
    source.license = input.license
    source.permission_evidence = evidence === '' ? null : evidence
    return { ...record, stem: { ...stem, source } } as RawQuestionRecord
  })
}

export function upsertById<T extends { id: number }>(items: T[], item: T): T[] {
  const index = items.findIndex((existing) => existing.id === item.id)
  if (index < 0) return [item, ...items]
  const next = items.slice()
  next[index] = item
  return next
}

export function captureSelectionIssue(count: number): string | null {
  if (count === 0) return '先勾选至少一个来源快照。'
  if (count > CAPTURE_SELECT_MAX) return `整理最多带 ${CAPTURE_SELECT_MAX} 个快照，现在选了 ${count} 个，先取消多余的。`
  return null
}

export function uploadSizeIssue(name: string, sizeBytes: number): string | null {
  if (sizeBytes <= UPLOAD_MAX_BYTES) return null
  return `${name} 超过 8 MiB 上限（${(sizeBytes / 1024 / 1024).toFixed(1)} MiB），请压缩或拆分后再传。`
}

export interface OcrErrorState {
  capture_id: number | null
  message: string
}

export const OCR_ERROR_NONE: OcrErrorState = { capture_id: null, message: '' }

export function ocrErrorSet(captureId: number, message: string): OcrErrorState {
  const text = message.trim()
  return text === '' ? OCR_ERROR_NONE : { capture_id: captureId, message: text }
}

export function ocrErrorClear(state: OcrErrorState, captureId: number): OcrErrorState {
  return state.capture_id === captureId ? OCR_ERROR_NONE : state
}

export function ocrErrorFor(state: OcrErrorState, captureId: number): string | null {
  return state.capture_id === captureId && state.message !== '' ? state.message : null
}

export function editorFingerprint(parts: EditorFingerprintParts): string {
  return JSON.stringify([
    parts.title,
    parts.revision,
    parts.notes,
    parts.recordsText,
    [...parts.captureIds].sort((a, b) => a - b),
  ])
}

export function canOverwriteEditor(snapshot: SaveSnapshot, state: SaveSnapshot): boolean {
  return snapshot.epoch === state.epoch && snapshot.draftId === state.draftId && snapshot.fingerprint === state.fingerprint
}
