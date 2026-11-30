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

export const UNAUTHORIZED_MESSAGE = '登录状态已失效，请重新登录后再试'
export const FORBIDDEN_MESSAGE = '当前账号无权访问该内容'
export const NETWORK_MESSAGE = '网络连接失败，请检查网络后重试'
export const GATEWAY_MESSAGE = '服务暂时不可用，请稍后重试'
export const INVALID_RESPONSE_MESSAGE = '返回异常，请重新登录或重试'

const SERVICE_ERROR_MESSAGES = new Map([
  ['idempotency_store_unavailable', '暂时无法确认请求结果。请稍后检查是否已生效，再用原请求重试。'],
  ['rating_storage_unavailable', '评价服务暂不可用，请稍后重试。'],
  ['AI_QUOTA_UNAVAILABLE', '暂时无法确认 AI 额度，请稍后重试。'],
])

export function notWiredError(feature: string): ApiError {
  return new ApiError('not_wired', `${feature}尚未接入真实后端`, 0)
}

function responseContentType(response: Response): string {
  return (response.headers.get('content-type') ?? '').toLowerCase()
}

export function isJsonResponse(response: Response): boolean {
  const type = responseContentType(response)
  return type.includes('application/json') || type.includes('+json')
}

export function isAbortError(error: unknown): boolean {
  return typeof DOMException !== 'undefined' && error instanceof DOMException && error.name === 'AbortError'
}

export function isAuthError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 401 ||
      error.status === 403 ||
      error.code === 'auth_redirect' ||
      error.code === 'unauthorized' ||
      error.code === 'forbidden')
  )
}

/** Only a missing/expired session deserves the "重新登录" action. */
export function isSessionExpired(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 401 || error.code === 'auth_redirect' || error.code === 'unauthorized')
  )
}

export function isOffline(): boolean {
  return typeof navigator !== 'undefined' && navigator.onLine === false
}

/** Full-page navigation lets the ingress redirect an expired session to SSO. */
export function loginAgain(): void {
  if (typeof window === 'undefined') return
  const returnTo = `${window.location.pathname}${window.location.search}${window.location.hash}`
  window.location.assign(returnTo)
}

export function cacheFallbackReason(error: unknown): 'offline' | null {
  if (isAbortError(error)) return null
  if (!(error instanceof ApiError)) return null
  // Never serve cached private data past an auth failure or an unexpected
  // HTML shell that may be the SSO login page. Only a confirmed offline
  // browser may reuse its own local copy.
  if (isAuthError(error) || error.code === 'invalid_response' || error.code === 'network_error') {
    return error.code === 'network_error' && isOffline() ? 'offline' : null
  }
  return null
}

export async function parseApiError(response: Response, rawText?: string): Promise<ApiError> {
  // fetch(..., { redirect: 'manual' }) surfaces a cross-origin SSO redirect as
  // an opaque response: status 0, type "opaqueredirect", no readable headers.
  if (response.type === 'opaqueredirect' || (response.status >= 300 && response.status < 400)) {
    return new ApiError('auth_redirect', UNAUTHORIZED_MESSAGE, 401)
  }
  let text = rawText
  if (text === undefined) {
    try {
      text = await response.text()
    } catch {
      text = undefined
    }
  }
  let parsed: ApiErrorBody | null = null
  try {
    parsed = text && text.trim() !== '' ? (JSON.parse(text) as ApiErrorBody) : null
  } catch {
    parsed = null
  }
  const err = parsed?.error
  let code = `http_${response.status}`
  let message = `请求失败（HTTP ${response.status}）`
  let requestId: string | undefined
  if (err && typeof err === 'object') {
    if (typeof err.code === 'string' && err.code !== '') code = err.code
    if (typeof err.message === 'string' && err.message !== '') message = err.message
    if (typeof err.request_id === 'string' && err.request_id !== '') requestId = err.request_id
  }

  // 认证被代理层拦截时常见的是 302 到 SSO 或 HTML 登录页，而不是后端 JSON。
  // 这里统一给出明确的登录失效提示，避免把浏览器原生 "Failed to fetch" 直接展示给用户。
  if (response.status === 401) {
    return new ApiError(code === 'http_401' ? 'unauthorized' : code, UNAUTHORIZED_MESSAGE, 401, requestId)
  }
  if (response.status === 403) {
    if (code === 'rating_successful_usage_required') {
      return new ApiError(code, '成功使用这个渠道模型后才能评价。', 403, requestId)
    }
    return new ApiError(code === 'http_403' ? 'forbidden' : code, FORBIDDEN_MESSAGE, 403, requestId)
  }
  if (!response.ok) {
    if (response.status === 0) {
      return new ApiError('network_error', NETWORK_MESSAGE, 0, requestId)
    }
    if (response.status === 502 || response.status === 503 || response.status === 504) {
      const serviceMessage = response.status === 503 ? SERVICE_ERROR_MESSAGES.get(code) : undefined
      if (serviceMessage) return new ApiError(code, serviceMessage, response.status, requestId)
      return new ApiError('gateway_unavailable', GATEWAY_MESSAGE, response.status, requestId)
    }
    return new ApiError(code, message, response.status, requestId)
  }
  if (response.redirected) {
    return new ApiError('auth_redirect', UNAUTHORIZED_MESSAGE, 401)
  }
  return new ApiError('invalid_response', INVALID_RESPONSE_MESSAGE, 502)
}

import {
  DEFAULT_MAX_AGE_MS,
  cacheScopeStatus,
  captureCacheScope,
  localCacheKeyFor,
  readLocalCacheAt,
  writeLocalCacheAt,
  type CacheScopeToken,
} from '../lib/local-cache'

export interface LocalCachePolicy {
  ttlMs: number
  maxAgeMs?: number
  fallbackToCache?: boolean
  key?: string
  /** Called only when a confirmed-offline browser reuses its local copy. */
  onCacheFallback?: (info: { storedAt: number; reason: 'offline' }) => void
}

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { credentials: 'include', redirect: 'manual', ...init })
  } catch (error) {
    if (isAbortError(error)) throw error
    // fetch 抛 TypeError 通常来自断网、CORS 或跨域 SSO 跳转；统一给出可读提示。
    throw new ApiError('network_error', NETWORK_MESSAGE, 0)
  }
  if (!response.ok) throw await parseApiError(response)
  if (response.status === 204) return undefined as T
  const text = await response.text()
  if (text.trim() === '') return undefined as T
  if (!isJsonResponse(response)) throw await parseApiError(response, text)
  try {
    return JSON.parse(text) as T
  } catch {
    throw new ApiError('invalid_response', INVALID_RESPONSE_MESSAGE, 502)
  }
}

const sharedGets = new Map<string, Promise<unknown>>()

function cacheScopeChangedError(): DOMException {
  return new DOMException('账号已切换，已丢弃过期响应', 'AbortError')
}

function canShareGet(init?: RequestInit): boolean {
  if (!init) return true
  for (const key of Object.keys(init)) {
    if (key !== 'method' && key !== 'credentials' && key !== 'redirect' && key !== 'headers') return false
  }
  if ((init.method ?? 'GET').toUpperCase() !== 'GET') return false
  if (init.credentials !== undefined && init.credentials !== 'include') return false
  if (init.redirect !== undefined && init.redirect !== 'manual') return false
  if (init.headers !== undefined) {
    let hasCustom = false
    new Headers(init.headers).forEach(() => {
      hasCustom = true
    })
    if (hasCustom) return false
  }
  return true
}

const MAX_PROMOTION_RETRIES = 2

function loadSharedGet<T>(
  token: CacheScopeToken,
  path: string,
  init: RequestInit | undefined,
  keyPath: string,
): Promise<T> {
  const cacheKey = localCacheKeyFor(token.scope, keyPath)
  const dedupeKey = `${token.generation}:${cacheKey}:${path}`
  const existing = sharedGets.get(dedupeKey) as Promise<T> | undefined
  if (existing) return existing
  let shared: Promise<T>
  shared = (async () => {
    const value = await requestJson<T>(path, init)
    const status = cacheScopeStatus(token)
    if (status === 'stale') throw cacheScopeChangedError()
    if (status === 'current') await writeLocalCacheAt(cacheKey, value, token)
    return value
  })().finally(() => {
    if (sharedGets.get(dedupeKey) === shared) sharedGets.delete(dedupeKey)
  })
  sharedGets.set(dedupeKey, shared)
  return shared
}

interface ScopedRequest {
  token: CacheScopeToken
}

async function fetchScoped<T>(
  ref: ScopedRequest,
  path: string,
  init: RequestInit | undefined,
  keyPath: string,
): Promise<T> {
  const shareable = canShareGet(init)
  let current = ref.token
  let promotions = 0
  for (;;) {
    ref.token = current
    let value: T
    try {
      value = shareable
        ? await loadSharedGet<T>(current, path, init, keyPath)
        : await requestJson<T>(path, init)
    } catch (error) {
      const status = cacheScopeStatus(current)
      if (status === 'promoted' && promotions < MAX_PROMOTION_RETRIES) {
        promotions += 1
        current = captureCacheScope()
        continue
      }
      if (status === 'stale') throw cacheScopeChangedError()
      throw error
    }
    const status = cacheScopeStatus(current)
    if (status === 'current') {
      if (!shareable) {
        await writeLocalCacheAt(localCacheKeyFor(current.scope, keyPath), value, current)
        if (cacheScopeStatus(current) !== 'current') throw cacheScopeChangedError()
      }
      return value
    }
    if (status === 'promoted' && promotions < MAX_PROMOTION_RETRIES) {
      promotions += 1
      current = captureCacheScope()
      continue
    }
    throw cacheScopeChangedError()
  }
}

export async function requestJsonCached<T>(
  path: string,
  policy: LocalCachePolicy,
  init?: RequestInit,
): Promise<T> {
  const method = (init?.method ?? 'GET').toUpperCase()
  if (method !== 'GET') return requestJson<T>(path, init)

  const keyPath = policy.key ?? path
  const readOptions = { maxAgeMs: policy.maxAgeMs ?? DEFAULT_MAX_AGE_MS }
  const ref: ScopedRequest = { token: captureCacheScope() }
  let entryToken = ref.token
  let entry = await readLocalCacheAt<T>(localCacheKeyFor(ref.token.scope, keyPath), readOptions)
  let status = cacheScopeStatus(ref.token)
  if (status === 'promoted') {
    ref.token = captureCacheScope()
    entryToken = ref.token
    entry = await readLocalCacheAt<T>(localCacheKeyFor(ref.token.scope, keyPath), readOptions)
    status = cacheScopeStatus(ref.token)
  }
  if (status === 'stale') throw cacheScopeChangedError()
  if (entry && status === 'current' && Date.now() - entry.storedAt < policy.ttlMs) return entry.value

  try {
    return await fetchScoped<T>(ref, path, init, keyPath)
  } catch (error) {
    status = cacheScopeStatus(ref.token)
    if (status === 'stale') throw cacheScopeChangedError()
    const sameEntryScope =
      entryToken.scope === ref.token.scope && entryToken.generation === ref.token.generation
    const reason = cacheFallbackReason(error)
    if (policy.fallbackToCache && entry && sameEntryScope && reason !== null && status === 'current') {
      policy.onCacheFallback?.({ storedAt: entry.storedAt, reason })
      return entry.value
    }
    throw error
  }
}
