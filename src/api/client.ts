export function delay(ms = 180): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly requestId?: string

  constructor(code: string, message: string, status: number, requestId?: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.requestId = requestId
  }
}

interface ApiErrorBody {
  error?: { code?: unknown; message?: unknown; request_id?: unknown }
}

export function notWiredError(feature: string): ApiError {
  return new ApiError('not_wired', `${feature}尚未接入真实后端`, 0)
}

export async function parseApiError(response: Response): Promise<ApiError> {
  let code = `http_${response.status}`
  let message = `请求失败（HTTP ${response.status}）`
  let requestId: string | undefined
  try {
    const body = (await response.json()) as ApiErrorBody | null
    const err = body?.error
    if (err && typeof err === 'object') {
      if (typeof err.code === 'string' && err.code !== '') code = err.code
      if (typeof err.message === 'string' && err.message !== '') message = err.message
      if (typeof err.request_id === 'string' && err.request_id !== '') requestId = err.request_id
    }
  } catch {
  }
  return new ApiError(code, message, response.status, requestId)
}

import { readLocalCache, writeLocalCache } from '../lib/local-cache'

export interface LocalCachePolicy {
  ttlMs: number
  fallbackToCache?: boolean
  key?: string
}

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { credentials: 'include', ...init })
  if (!response.ok) throw await parseApiError(response)
  if (response.status === 204) return undefined as T
  const text = await response.text()
  if (text.trim() === '') return undefined as T
  return JSON.parse(text) as T
}

function canFallback(error: unknown): boolean {
  if (error instanceof DOMException && error.name === 'AbortError') return false
  if (error instanceof ApiError) return error.status >= 500
  return true
}

export async function requestJsonCached<T>(
  path: string,
  policy: LocalCachePolicy,
  init?: RequestInit,
): Promise<T> {
  const method = (init?.method ?? 'GET').toUpperCase()
  const cacheable = method === 'GET'
  const cacheKey = policy.key ?? path
  const entry = cacheable ? await readLocalCache<T>(cacheKey) : undefined
  if (entry && Date.now() - entry.storedAt < policy.ttlMs) return entry.value
  try {
    const value = await requestJson<T>(path, init)
    if (cacheable) await writeLocalCache(cacheKey, value)
    return value
  } catch (error) {
    if (cacheable && policy.fallbackToCache && entry && canFallback(error)) return entry.value
    throw error
  }
}
