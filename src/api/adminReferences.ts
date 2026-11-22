import { useMock } from '@/lib/mode'
import type { CursorPage } from '@/types/admin'
import type { JobAcceptedWire } from '@/lib/job'
import { ApiError, notWiredError, parseApiError, requestJson } from './client'

export interface AdminReference {
  id: number
  title: string
  subject: string
  sourceUrl: string | null
  status: string
  reviewStatus: 'pending' | 'retained' | 'removed'
  reviewNote: string | null
  version: number
  contentPreview: string
  hasFile: boolean
  fileName: string | null
  fileSize: number | null
  createdAt: string | null
  updatedAt: string | null
  indexStatus: 'ready' | 'pending' | 'failed' | 'unindexed'
  indexError?: string | null
}

export interface AdminReferenceDetail extends AdminReference {
  content: string
}

export interface AdminReferencesQuery {
  q?: string
  subject?: string
  cursor?: string
  limit?: number
}

export interface AdminReferenceInput {
  title: string
  subject: string
  sourceUrl: string
  content: string
}

export interface AdminReviewInput {
  decision: 'retain' | 'remove'
  note?: string
  expectedVersion?: number
}

const BASE = '/api/v1/admin/references'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

function requireBackend() {
  if (useMock) throw notWiredError('演示模式下的共享资料管理')
}

export async function fetchAdminReferences(query: AdminReferencesQuery = {}): Promise<CursorPage<AdminReference>> {
  requireBackend()
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  return requestJson(`${BASE}${search.size ? `?${search}` : ''}`)
}

export async function fetchAdminReference(id: number): Promise<AdminReferenceDetail> {
  requireBackend()
  return requestJson(`${BASE}/${id}`)
}

export async function createAdminReference(input: AdminReferenceInput): Promise<AdminReferenceDetail> {
  requireBackend()
  return requestJson(BASE, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(input) })
}

export async function updateAdminReference(id: number, input: Partial<AdminReferenceInput> & { expectedVersion: number }): Promise<AdminReferenceDetail> {
  requireBackend()
  return requestJson(`${BASE}/${id}`, { method: 'PATCH', headers: JSON_HEADERS, body: JSON.stringify(input) })
}

export async function reviewAdminReference(id: number, input: AdminReviewInput): Promise<AdminReferenceDetail> {
  requireBackend()
  return requestJson(`${BASE}/${id}/review`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(input) })
}

export async function reindexAdminReference(id: number, expectedVersion: number, signal?: AbortSignal): Promise<JobAcceptedWire> {
  requireBackend()
  return requestJson(`${BASE}/${id}/reindex`, {
    method: 'POST', headers: JSON_HEADERS, body: JSON.stringify({ expectedVersion }), signal,
  })
}

export async function uploadAdminReferenceFile(id: number, file: File, expectedVersion: number): Promise<AdminReferenceDetail> {
  requireBackend()
  const body = new FormData()
  body.append('file', file)
  body.append('expectedVersion', String(expectedVersion))
  return requestJson(`${BASE}/${id}/file`, { method: 'POST', body })
}

export async function fetchAdminReferenceFile(id: number, download = false): Promise<Blob> {
  requireBackend()
  const response = await fetch(`${BASE}/${id}/file?download=${download}`, { credentials: 'include' })
  if (!response.ok) throw await parseApiError(response)
  if (!response.headers.get('Content-Type')?.toLowerCase().includes('application/pdf')) {
    throw new ApiError('reference_file_invalid_response', '服务未返回 PDF 文件，请确认登录状态后重试。', response.status)
  }
  const blob = await response.blob()
  if (!blob.size) throw new ApiError('reference_file_empty', 'PDF 文件为空，请重新上传。', response.status)
  return blob
}
