import { ApiError, isSessionExpired, requestJson } from './client'

const WEB_SEARCH_PATH = '/api/v1/web-search'

export const WEB_QUERY_MAX = 500
export const HIT_CONTENT_MAX = 12000
export const EXTRACT_CONTENT_MAX = 20000

export type WebSearchTimeRange = 'day' | 'week' | 'month' | 'year'

export interface WebSearchHit {
  title: string
  url: string
  content: string
  publishedDate: string | null
  score: number | null
  truncated: boolean
}

export interface WebSearchResponse {
  provider: string
  query: string
  searchedAt: string
  requestId?: string
  results: WebSearchHit[]
}

export interface WebExtractResult {
  provider: string
  title: string
  url: string
  content: string
  fetchedAt: string
  truncated: boolean
  requestId?: string
}

export interface WebSearchStatus {
  available: boolean
  provider: string
}

const BLOCKED_HOST = /^(?:localhost|(?:.*\.)?(?:localhost|local|internal|lan|home|corp|intranet))$/i
const PUBLIC_HOST = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))+$/
const IPV4 = /^\d{1,3}(?:\.\d{1,3}){3}$/

export function safeWebUrl(value: unknown): string | null {
  if (typeof value !== 'string' || value.length > 2048) return null
  const raw = value.trim()
  if (raw === '' || /[\u0000-\u001f\u007f\\]/.test(raw)) return null
  let url: URL
  try {
    url = new URL(raw)
  } catch {
    return null
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
  if (url.username !== '' || url.password !== '') return null
  const host = url.hostname.toLowerCase().replace(/\.$/, '')
  if (host === '' || host.length > 253) return null
  if (host.startsWith('[') || IPV4.test(host)) return null
  if (BLOCKED_HOST.test(host) || !PUBLIC_HOST.test(host)) return null
  return url.toString()
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function text(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : ''
}

function parseHit(value: unknown): WebSearchHit | null {
  if (!isRecord(value)) return null
  const url = safeWebUrl(value.url)
  if (url === null) return null
  const title = text(value.title, 300).trim()
  if (title === '') return null
  if (value.truncated !== undefined && typeof value.truncated !== 'boolean') return null
  const contentRaw = typeof value.content === 'string' ? value.content : ''
  return {
    title,
    url,
    content: contentRaw.slice(0, HIT_CONTENT_MAX),
    truncated: value.truncated === true || contentRaw.length > HIT_CONTENT_MAX,
    publishedDate: typeof value.publishedDate === 'string' ? value.publishedDate.slice(0, 40) : null,
    score: typeof value.score === 'number' && Number.isFinite(value.score) ? value.score : null,
  }
}

export function parseWebSearchResponse(value: unknown): WebSearchResponse {
  if (!isRecord(value)) throw new Error('invalid_response')
  if (!Array.isArray(value.results)) throw new Error('invalid_response')
  if (typeof value.query !== 'string' || value.query.trim() === '' || value.query.length > WEB_QUERY_MAX) {
    throw new Error('invalid_response')
  }
  if (typeof value.searchedAt !== 'string' || value.searchedAt === '') throw new Error('invalid_response')
  const results: WebSearchHit[] = []
  for (const raw of value.results.slice(0, 8)) {
    const hit = parseHit(raw)
    if (hit) results.push(hit)
  }
  return {
    provider: text(value.provider, 40) || 'tavily',
    query: value.query.trim(),
    searchedAt: value.searchedAt.slice(0, 40),
    ...(typeof value.requestId === 'string' && value.requestId ? { requestId: value.requestId.slice(0, 80) } : {}),
    results,
  }
}

export function parseWebExtractResult(value: unknown): WebExtractResult {
  if (!isRecord(value)) throw new Error('invalid_response')
  const url = safeWebUrl(value.url)
  if (url === null) throw new Error('invalid_response')
  if (typeof value.fetchedAt !== 'string' || value.fetchedAt === '') throw new Error('invalid_response')
  const contentRaw = typeof value.content === 'string' ? value.content : ''
  const cut = contentRaw.length > EXTRACT_CONTENT_MAX
  return {
    provider: text(value.provider, 40) || 'tavily',
    title: text(value.title, 300).trim(),
    url,
    content: contentRaw.slice(0, EXTRACT_CONTENT_MAX),
    fetchedAt: value.fetchedAt.slice(0, 40),
    truncated: cut || value.truncated === true,
    ...(typeof value.requestId === 'string' && value.requestId ? { requestId: value.requestId.slice(0, 80) } : {}),
  }
}

export function fetchWebSearchStatus(): Promise<WebSearchStatus> {
  return requestJson<WebSearchStatus>(`${WEB_SEARCH_PATH}/status`)
}

export function describeWebSearchError(error: unknown): string {
  if (isSessionExpired(error)) return '请重新登录'
  if (error instanceof ApiError) {
    switch (error.code.toUpperCase()) {
      case 'WEB_SEARCH_UNAVAILABLE': return '搜索未配置'
      case 'WEB_SEARCH_QUOTA_EXCEEDED': return '搜索额度已用完'
      case 'WEB_SEARCH_RATE_LIMITED':
      case 'WEB_SEARCH_UPSTREAM_RATE_LIMITED': return '搜索太频繁，稍后重试'
      case 'WEB_SEARCH_UPSTREAM_TIMEOUT': return '搜索超时'
      case 'WEB_SEARCH_EXTRACT_FAILED': return '抓取失败'
      case 'BAD_URL': return '链接无效'
      case 'NETWORK_ERROR': return '网络异常，稍后重试'
      default: break
    }
  }
  return '搜索失败，稍后重试'
}

export async function runWebSearch(input: {
  query: string
  maxResults?: number
  timeRange?: WebSearchTimeRange
}): Promise<WebSearchResponse> {
  const query = input.query.trim()
  if (query === '' || query.length > WEB_QUERY_MAX) throw new Error('invalid_query')
  const raw = await requestJson<unknown>(WEB_SEARCH_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query,
      maxResults: input.maxResults ?? 5,
      ...(input.timeRange ? { timeRange: input.timeRange } : {}),
    }),
  })
  return parseWebSearchResponse(raw)
}

export async function webExtract(input: { url: string }): Promise<WebExtractResult> {
  const url = safeWebUrl(input.url)
  if (url === null) throw new Error('invalid_url')
  const raw = await requestJson<unknown>(`${WEB_SEARCH_PATH}/extract`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  })
  return parseWebExtractResult(raw)
}
