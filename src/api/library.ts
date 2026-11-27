import { parseApiError, requestJson } from './client'
import type { CoursewareMeta, CoursewarePage } from './courseware'
import type { InkDocument } from '@/lib/ink'

const LIBRARY_PATH = '/api/v1/me/library'

export type LibraryKind =
  | 'courseware'
  | 'function_plot'
  | 'calculation'
  | 'asset'
  | 'writing_material'
  | 'writing_work'
  | 'writing_practice'
  | 'math_note'
  | 'memory'
  | 'coach_session'
  | 'web_capture'
  | 'math_bank_draft'

export interface LibraryStorage {
  plan: string
  usedBytes: number
  limitBytes: number
  assets: { count: number; bytes: number }
  texts: { bytes: number }
  library?: { count: number; bytes: number }
}

export interface LibraryItem {
  id: string
  kind: LibraryKind
  title: string
  summary: string
  status: string
  sizeBytes: number
  createdAt: string
  updatedAt: string
  href: string
  downloadUrl: string | null
  deletable: boolean
  downloadable: boolean
  renamable?: boolean
  purpose?: string | null
}

export interface LibraryList {
  items: LibraryItem[]
  nextCursor: string | null
  storage: LibraryStorage
}

export interface LibraryCoursewareDetail {
  sourceType?: string | null
  payload?: Record<string, unknown> | null
  courseware?: CoursewareMeta
  pages?: CoursewarePage[]
  asset?: {
    mime: string
    sizeBytes: number
    sha256: string
    originalName: string | null
    ocrStatus: string
    ocrEngine: string | null
    ocrText: string | null
    ocrAt: string | null
  }
  material?: Record<string, unknown>
  work?: Record<string, unknown>
  note?: Record<string, unknown>
  memory?: Record<string, unknown>
  session?: Record<string, unknown>
}

export type LibraryDetail = LibraryItem & LibraryCoursewareDetail

export interface FunctionPlotStatePayload {
  functions: Array<{ expression: string; color?: string | null; visible?: boolean }>
  xRange: [number, number]
  yRange: [number, number]
  annotation?: InkDocument | null
}

export interface FunctionPlotPayload {
  functions: string[]
  xRange: [number, number]
  yRange: [number, number]
  svg?: string | null
  state?: FunctionPlotStatePayload | null
}

export interface CalculationHistoryItem {
  expression: string
  result: string | number
  angleMode?: 'deg' | 'rad'
}

export interface CalculationPayload {
  expression: string
  result: string | number
  angleMode: 'deg' | 'rad'
  history?: CalculationHistoryItem[]
}

export interface LibraryCreateInput {
  kind: 'function_plot' | 'calculation' | 'writing_practice'
  title: string
  payload: FunctionPlotPayload | CalculationPayload | WritingPracticePayload
}

export type WritingPracticeKind = 'outline' | 'ai_revision' | 'paragraph' | 'imitation' | 'language' | 'collection'

export interface WritingPracticePayload {
  kind: WritingPracticeKind
  content: string
  source?: string
  metadata?: Record<string, unknown>
}

export function updateLibraryItem(id: string, input: {
  title?: string
  payload?: WritingPracticePayload
  updatedAt?: string
  content?: string
  themes?: string[]
  angles?: string[]
  source?: string | null
  note?: string | null
}): Promise<LibraryDetail> {
  return requestJson<LibraryDetail>(`${LIBRARY_PATH}/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function fetchLibrary(params: {
  kind?: LibraryKind
  q?: string
  cursor?: string | null
  limit?: number
} = {}): Promise<LibraryList> {
  const search = new URLSearchParams()
  if (params.kind) search.set('kind', params.kind)
  if (params.q) search.set('q', params.q)
  if (params.cursor) search.set('cursor', params.cursor)
  if (params.limit) search.set('limit', String(params.limit))
  const query = search.size > 0 ? `?${search.toString()}` : ''
  return requestJson<LibraryList>(`${LIBRARY_PATH}${query}`)
}

export function fetchLibraryItem(id: string): Promise<LibraryDetail> {
  return requestJson<LibraryDetail>(`${LIBRARY_PATH}/${encodeURIComponent(id)}`)
}

export function renameLibraryItem(id: string, title: string): Promise<LibraryDetail> {
  return requestJson<LibraryDetail>(`${LIBRARY_PATH}/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}

export function deleteLibraryItem(id: string): Promise<void> {
  return requestJson<void>(`${LIBRARY_PATH}/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export function libraryDownloadUrl(id: string): string {
  return `${LIBRARY_PATH}/${encodeURIComponent(id)}/download`
}

export async function downloadLibraryItem(id: string, url?: string | null): Promise<Blob> {
  const response = await fetch(url ?? libraryDownloadUrl(id), { credentials: 'include' })
  if (!response.ok) throw await parseApiError(response)
  return response.blob()
}

export function saveLibraryResource(
  input: LibraryCreateInput,
  options: { idempotencyKey?: string } = {},
): Promise<LibraryDetail> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
  return requestJson<LibraryDetail>(LIBRARY_PATH, {
    method: 'POST',
    headers,
    body: JSON.stringify(input),
  })
}

export function createFunctionPlot(
  title: string,
  payload: FunctionPlotPayload,
  options: { idempotencyKey?: string } = {},
): Promise<LibraryDetail> {
  return saveLibraryResource({ kind: 'function_plot', title, payload }, options)
}

export function createCalculation(
  title: string,
  payload: CalculationPayload,
  options: { idempotencyKey?: string } = {},
): Promise<LibraryDetail> {
  return saveLibraryResource({ kind: 'calculation', title, payload }, options)
}
