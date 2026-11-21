import { useMock } from '@/lib/mode'
import type { CursorPage } from '@/types/admin'
import type {
  AdminResource, AuditFilters, AuditLog, CursorParams, ImportResult,
  ResourceDetails, ResourceFilters, ResourcePatches, ResourceRows,
} from '@/types/adminResources'
import { ApiError, notWiredError, parseApiError, requestJson } from './client'

const BASE = '/api/v1/admin'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

function requireBackend(feature: string) {
  if (useMock) throw notWiredError(`演示模式下的${feature}`)
}

function withQuery(path: string, params: object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const query = search.toString()
  return query ? `${path}?${query}` : path
}

function filterParams(resource: AdminResource, filters: ResourceFilters[AdminResource]): object {
  const { q } = filters
  if (resource === 'library') {
    const { subject, kind, verification } = filters as ResourceFilters['library']
    return { q, subject, kind, verification }
  }
  if (resource === 'words') return { q, level: (filters as ResourceFilters['words']).level }
  return { q, subject: (filters as ResourceFilters['knowledge-points']).subject }
}

export async function fetchAdminResources<K extends AdminResource>(
  resource: K, query: ResourceFilters[K] & CursorParams = {},
): Promise<CursorPage<ResourceRows[K]>> {
  requireBackend('公共资源库')
  const { cursor, limit } = query
  return requestJson(withQuery(`${BASE}/${resource}`, { ...filterParams(resource, query), cursor, limit }))
}

export async function fetchAdminResource<K extends AdminResource>(resource: K, id: number): Promise<ResourceDetails[K]> {
  requireBackend('公共资源库')
  return requestJson(`${BASE}/${resource}/${id}`)
}

export async function updateAdminResource<K extends AdminResource>(
  resource: K, id: number, patch: ResourcePatches[K],
): Promise<ResourceDetails[K]> {
  requireBackend('公共资源库')
  return requestJson(`${BASE}/${resource}/${id}`, {
    method: 'PATCH', headers: JSON_HEADERS, body: JSON.stringify(patch),
  })
}

export async function exportAdminResources<K extends AdminResource>(resource: K, filters: ResourceFilters[K] = {}): Promise<Blob> {
  requireBackend('公共资源导出')
  const response = await fetch(withQuery(`${BASE}/${resource}/export`, filterParams(resource, filters)), {
    credentials: 'include',
  })
  if (!response.ok) throw await parseApiError(response)
  if (!response.headers.get('Content-Type')?.toLowerCase().includes('application/json')) {
    throw new ApiError('resource_export_invalid_response', '服务未返回 JSON 附件，请确认登录状态后重试。', response.status)
  }
  return response.blob()
}

export class AdminResourceImportError extends ApiError {
  constructor(error: ApiError, readonly result: ImportResult) {
    super(error.code, error.message, error.status, error.requestId)
    this.name = 'AdminResourceImportError'
  }
}

async function parseImportResult(response: Response): Promise<ImportResult | null> {
  const result = await response.json().catch(() => null) as Partial<ImportResult> | null
  if (typeof result?.created !== 'number' || typeof result.updated !== 'number'
    || typeof result.skipped !== 'number' || !Array.isArray(result.errors)
    || !result.errors.every((issue) => typeof issue?.code === 'string')) return null
  return { created: result.created, updated: result.updated, skipped: result.skipped, errors: result.errors }
}

export async function importAdminResources(resource: AdminResource, items: unknown[], dryRun = true): Promise<ImportResult> {
  requireBackend('公共资源导入')
  const response = await fetch(`${BASE}/${resource}/import`, {
    credentials: 'include', method: 'POST', headers: JSON_HEADERS, body: JSON.stringify({ items, dryRun }),
  })
  if (response.ok) {
    const result = await parseImportResult(response)
    if (!result) throw new ApiError('resource_import_invalid_response', '服务未返回导入结果，请检查登录状态或重新预演。', response.status)
    return result
  }
  const resultBody = response.status === 409 || response.status === 422 ? response.clone() : null
  const error = await parseApiError(response)
  if (resultBody) {
    const result = await parseImportResult(resultBody)
    if (result) throw new AdminResourceImportError(error, result)
  }
  throw error
}

export async function fetchAdminAuditLogs(query: AuditFilters & CursorParams = {}): Promise<CursorPage<AuditLog>> {
  requireBackend('审计日志')
  return requestJson(withQuery(`${BASE}/audit-logs`, query))
}
