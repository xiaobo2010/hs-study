import { ApiError, delay, requestJson } from './client'
import { useMock } from '@/lib/mode'
import type { RawQuestionRecord } from '../views/math/mathIntake'

const INTAKE_PATH = '/api/v1/math/intake'
const MAX_TEXT_LIMIT = 20000

export interface CaptureLink {
  url: string
  title: string
}

export interface IntakeCapture {
  id: number
  title: string
  url: string | null
  requested_url: string | null
  mime: string
  sha256: string
  size_bytes: number
  fetched_at: string
  text: string
  truncated: boolean
  extraction_status: 'ready' | 'needs_ocr' | 'unavailable'
  warnings: string[]
  links: CaptureLink[]
  download_url: string
  text_length: number
  offset: number
  next_offset: number | null
}

export type IntakeLicense = 'CC BY 4.0' | 'CC BY-SA 4.0' | 'public-domain' | 'permission-granted'

export type IntakeDraftStatus = 'draft' | 'validated' | 'conflict' | 'applied'

export interface IntakeDraftSummary {
  id: number
  title: string
  status: IntakeDraftStatus
  version: number
  revision: string
  record_count: number
  capture_ids: number[]
  updated_at: string
  submitted_at?: string | null
  review_draft_id?: number | null
}

export interface IntakeSubmission {
  id: number
  title: string
  record_count: number
  revision: string
  submitted_at: string
  review_draft_id: number | null
  submitter_label: string
}

export interface IntakeIssue {
  index: number
  source_key: string | null
  loc: string
  code: string
  message: string
}

export interface IntakeDiffRow {
  field: string
  before: unknown
  after: unknown
}

export interface IntakePlanRow {
  index: number
  source_key: string | null
  action: 'create' | 'update' | 'skip' | 'conflict'
  reason?: string
  current_version: number | null
  diff: IntakeDiffRow[]
}

export interface IntakeReportSummary {
  total: number
  create: number
  update: number
  skip: number
  conflict: number
  invalid: number
  needs_review: number
  unknown_answer: number
  unknown_score: number
  estimated_difficulty: number
  pending_figures: number
}

export interface IntakePreviewReport {
  draft_id: number
  version: number
  revision: string
  valid: boolean
  dry_run: true
  preview_token: string | null
  summary: IntakeReportSummary
  issues: IntakeIssue[]
  plan: IntakePlanRow[]
}

export interface IntakeReceipt {
  draft_id: number
  revision: string
  created: number
  updated: number
  skipped: number
  applied_at: string
  source_keys: string[]
}

export interface IntakeDraftDetail {
  id: number
  title: string
  status: IntakeDraftStatus
  version: number
  revision: string
  records: RawQuestionRecord[]
  capture_ids: number[]
  notes: string | null
  created_at: string
  updated_at: string
  submitted_at: string | null
  review_draft_id: number | null
  preview: IntakePreviewReport | null
  receipt: IntakeReceipt | null
}

export interface IntakeDraftCreate {
  title: string
  revision: string
  records: RawQuestionRecord[]
  capture_ids: number[]
  notes: string | null
  origin: 'manual' | 'ai_candidate'
}

export interface IntakeDraftPatch {
  expected_version: number
  title?: string
  revision?: string
  records?: RawQuestionRecord[]
  capture_ids?: number[]
  notes?: string | null
}

export interface IntakeExtractInput {
  capture_ids: number[]
  title: string
  revision: string
  query: string
  year: number
  paper: string
  paper_name?: string | null
  license: IntakeLicense | null
  permission_evidence: string
  model?: string
  reasoning_enabled?: boolean
  reasoning_effort?: string
}

export function intakeDownloadPath(id: number): string {
  return `${INTAKE_PATH}/captures/${encodeURIComponent(String(id))}/download`
}

export async function fetchIntakeCapture(input: { url: string }): Promise<IntakeCapture> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法抓取网页', 0)
  return requestJson<IntakeCapture>(`${INTAKE_PATH}/fetch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url: input.url }),
  })
}

export async function uploadIntakeCapture(file: File): Promise<IntakeCapture> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法上传文件', 0)
  const body = new FormData()
  body.append('file', file)
  return requestJson<IntakeCapture>(`${INTAKE_PATH}/uploads`, { method: 'POST', body })
}

export async function readIntakeCapture(
  id: number,
  input: { offset: number; limit: number },
): Promise<IntakeCapture> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法读取快照', 0)
  const limit = Math.max(1, Math.min(MAX_TEXT_LIMIT, Math.round(input.limit)))
  const offset = Math.max(0, Math.round(input.offset))
  return requestJson<IntakeCapture>(`${INTAKE_PATH}/captures/${encodeURIComponent(String(id))}?offset=${offset}&limit=${limit}`)
}

export async function listIntakeCaptures(): Promise<{ items: IntakeCapture[] }> {
  if (useMock) {
    await delay()
    return { items: [] }
  }
  return requestJson<{ items: IntakeCapture[] }>(`${INTAKE_PATH}/captures`)
}

export async function ocrIntakeCapture(id: number): Promise<IntakeCapture> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法识别图片文字', 0)
  return requestJson<IntakeCapture>(`${INTAKE_PATH}/captures/${encodeURIComponent(String(id))}/ocr`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
}

export async function listIntakeDrafts(): Promise<{ items: IntakeDraftSummary[] }> {
  if (useMock) {
    await delay()
    return { items: mockStore().map(toSummary) }
  }
  return requestJson<{ items: IntakeDraftSummary[] }>(`${INTAKE_PATH}/drafts`)
}

export async function createIntakeDraft(input: IntakeDraftCreate): Promise<IntakeDraftDetail> {
  if (useMock) {
    await delay()
    const now = new Date().toISOString()
    const draft: IntakeDraftDetail = {
      id: mockNextId++,
      title: input.title,
      status: 'draft',
      version: 1,
      revision: input.revision,
      records: input.records,
      capture_ids: input.capture_ids,
      notes: input.notes,
      created_at: now,
      updated_at: now,
      submitted_at: null,
      review_draft_id: null,
      preview: null,
      receipt: null,
    }
    mockStore().unshift(draft)
    return draft
  }
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/drafts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title: input.title,
      revision: input.revision,
      records: input.records,
      capture_ids: input.capture_ids,
      notes: input.notes ?? null,
      origin: input.origin,
    }),
  })
}

export async function readIntakeDraft(id: number): Promise<IntakeDraftDetail> {
  if (useMock) {
    await delay()
    const draft = mockStore().find((item) => item.id === id)
    if (!draft) throw new ApiError('intake_draft_not_found', '草稿不存在', 404)
    return draft
  }
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}`)
}

export async function updateIntakeDraft(id: number, input: IntakeDraftPatch): Promise<IntakeDraftDetail> {
  if (useMock) {
    await delay()
    const draft = mockStore().find((item) => item.id === id)
    if (!draft) throw new ApiError('intake_draft_not_found', '草稿不存在', 404)
    if (draft.version !== input.expected_version) {
      throw new ApiError('intake_draft_conflict', '草稿已在别处更新', 409)
    }
    draft.version += 1
    if (input.title !== undefined) draft.title = input.title
    if (input.revision !== undefined) draft.revision = input.revision
    if (input.records !== undefined) draft.records = input.records
    if (input.capture_ids !== undefined) draft.capture_ids = input.capture_ids
    if (input.notes !== undefined) draft.notes = input.notes
    draft.updated_at = new Date().toISOString()
    draft.preview = null
    return draft
  }
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function submitIntakeDraft(id: number, input: { expected_version: number }): Promise<IntakeDraftDetail> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法提交复核', 0)
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}/submit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function withdrawIntakeDraft(id: number, input: { expected_version: number }): Promise<IntakeDraftDetail> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法撤回复核', 0)
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}/withdraw`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function listIntakeSubmissions(): Promise<{ items: IntakeSubmission[] }> {
  if (useMock) {
    await delay()
    return { items: [] }
  }
  return requestJson<{ items: IntakeSubmission[] }>(`${INTAKE_PATH}/submissions`)
}

export async function claimIntakeSubmission(id: number): Promise<IntakeDraftDetail> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法接收复核', 0)
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/submissions/${encodeURIComponent(String(id))}/claim`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
}

export async function previewIntakeDraft(id: number): Promise<IntakePreviewReport> {
  if (useMock) {
    await delay()
    const draft = mockStore().find((item) => item.id === id)
    if (!draft) throw new ApiError('intake_draft_not_found', '草稿不存在', 404)
    const report: IntakePreviewReport = {
      draft_id: draft.id,
      version: draft.version,
      revision: draft.revision,
      valid: false,
      dry_run: true,
      preview_token: null,
      summary: {
        total: draft.records.length,
        create: 0,
        update: 0,
        skip: 0,
        conflict: 0,
        invalid: 0,
        needs_review: 0,
        unknown_answer: 0,
        unknown_score: 0,
        estimated_difficulty: 0,
        pending_figures: 0,
      },
      issues: [
        {
          index: -1,
          source_key: null,
          loc: 'records',
          code: 'demo_no_validation',
          message: '演示模式不执行严格校验，也不给出可写入结论；请连服务器后再校验。',
        },
      ],
      plan: [],
    }
    draft.preview = report
    return report
  }
  return requestJson<IntakePreviewReport>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
}

export async function applyIntakeDraft(
  id: number,
  input: { expected_version: number; preview_token: string; confirm_revision: string },
): Promise<IntakeReceipt> {
  if (useMock) throw new ApiError('mock_apply_disabled', '演示模式不写入题库', 0)
  return requestJson<IntakeReceipt>(`${INTAKE_PATH}/drafts/${encodeURIComponent(String(id))}/apply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function extractIntakeDrafts(input: IntakeExtractInput): Promise<IntakeDraftDetail> {
  if (useMock) throw new ApiError('mock_live_disabled', '演示模式不连接服务器，无法整理草稿', 0)
  const body: Record<string, unknown> = {
    capture_ids: input.capture_ids,
    title: input.title,
    revision: input.revision,
    query: input.query,
    year: input.year,
    paper: input.paper,
    paper_name: input.paper_name ?? null,
    license: input.license,
    permission_evidence: input.permission_evidence,
  }
  if (input.model !== undefined) body.model = input.model
  if (input.reasoning_enabled !== undefined) body.reasoning_enabled = input.reasoning_enabled
  if (input.reasoning_effort !== undefined) body.reasoning_effort = input.reasoning_effort
  return requestJson<IntakeDraftDetail>(`${INTAKE_PATH}/extract`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

let mockNextId = 100
let mockDrafts: IntakeDraftDetail[] | null = null

function toSummary(draft: IntakeDraftDetail): IntakeDraftSummary {
  return {
    id: draft.id,
    title: draft.title,
    status: draft.status,
    version: draft.version,
    revision: draft.revision,
    record_count: draft.records.length,
    capture_ids: draft.capture_ids,
    updated_at: draft.updated_at,
    submitted_at: draft.submitted_at,
    review_draft_id: draft.review_draft_id,
  }
}

function mockStore(): IntakeDraftDetail[] {
  if (mockDrafts === null) {
    const now = new Date().toISOString()
    mockDrafts = [
      {
        id: mockNextId++,
        title: '合成示例草稿（演示，不入库）',
        status: 'draft',
        version: 1,
        revision: '20300101000000',
        records: [
          {
            source_key: 'gaokao-math:2030:demo-web:q01',
            subject: 'math',
            kind: 'exercise',
            source_type: 'bank',
            created_by: null,
            difficulty: null,
            verification_status: 'pending',
            verification_approved: false,
            stem: {
              question_format: 'single_choice',
              title: '合成示例 单选 1（演示，不入库）',
              text: '已知 \\(a=1\\)，则 \\(a+1=\\)（\\quad）',
              options: [
                { key: 'A', text: '\\(1\\)', raw_text: '\\(1\\)', figure: null },
                { key: 'B', text: '\\(2\\)', raw_text: '\\(2\\)', figure: null },
                { key: 'C', text: '\\(3\\)', raw_text: '\\(3\\)', figure: null },
                { key: 'D', text: '\\(4\\)', raw_text: '\\(4\\)', figure: null },
              ],
              blank_count: 0,
              subquestion_count: 0,
              figures: [],
              scoring: { max_score: null, strategy: 'all_or_nothing', rule_known: false, rule_source: null },
              difficulty_status: 'unmapped',
              needs_review: true,
              warnings: ['synthetic_demo'],
              source: {
                year: 2030,
                paper: 'demo-web',
                number: 1,
                revision: '20300101000000',
                repo_commit: null,
                url: 'https://example.com/demo',
                license: null,
                permission_evidence: '合成示例，仅演示',
              },
            },
            answer: null,
            explanation: null,
            knowledge_point_ids: [],
          },
        ],
        capture_ids: [],
        notes: '演示数据：仅存在于本页内存，刷新即消失。',
        created_at: now,
        updated_at: now,
        submitted_at: null,
        review_draft_id: null,
        preview: null,
        receipt: null,
      },
    ]
  }
  return mockDrafts
}
