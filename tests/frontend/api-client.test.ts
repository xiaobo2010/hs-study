import assert from 'node:assert/strict'
import test from 'node:test'
import {
  ApiError,
  FORBIDDEN_MESSAGE,
  GATEWAY_MESSAGE,
  INVALID_RESPONSE_MESSAGE,
  NETWORK_MESSAGE,
  UNAUTHORIZED_MESSAGE,
  cacheFallbackReason,
  isAuthError,
  isJsonResponse,
  isSessionExpired,
  parseApiError,
  requestJson,
} from '../../src/api/client.js'

const originalFetch = globalThis.fetch

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  })
}

function htmlResponse(html = '<!doctype html><title>登录</title>', redirected = false): Response {
  const response = new Response(html, {
    status: 200,
    headers: { 'content-type': 'text/html; charset=utf-8' },
  })
  if (redirected) Object.defineProperty(response, 'redirected', { value: true })
  return response
}

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>): void {
  globalThis.fetch = handler as typeof fetch
}

test.afterEach(() => {
  globalThis.fetch = originalFetch
})

test('requestJson returns parsed JSON for a JSON 200', async () => {
  stubFetch(async () => jsonResponse({ ok: true }))
  assert.deepEqual(await requestJson<{ ok: boolean }>('/api/v1/english/words/queue'), { ok: true })
})

test('requestJson maps a 401 JSON body to a readable login message', async () => {
  stubFetch(async () =>
    jsonResponse({ error: { code: 'missing_session', message: 'missing session', request_id: 'r1' } }, 401),
  )
  await assert.rejects(requestJson('/api/v1/english/words/queue'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 401)
    assert.equal(error.code, 'missing_session')
    assert.equal(error.message, UNAUTHORIZED_MESSAGE)
    assert.equal(error.requestId, 'r1')
    return true
  })
})

test('requestJson maps a 403 JSON body to a readable permission message', async () => {
  stubFetch(async () => jsonResponse({ error: { code: 'owner_required' } }, 403))
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 403)
    assert.equal(error.code, 'owner_required')
    assert.equal(error.message, FORBIDDEN_MESSAGE)
    return true
  })
})

test('requestJson treats a followed SSO redirect as an auth failure, not a JSON parse crash', async () => {
  stubFetch(async () => htmlResponse(undefined, true))
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'auth_redirect')
    assert.equal(error.status, 401)
    assert.equal(error.message, UNAUTHORIZED_MESSAGE)
    return true
  })
})

test('requestJson asks fetch for manual redirects so SSO 302 stays observable', async () => {
  let seen: RequestInit | undefined
  stubFetch(async (_input, init) => {
    seen = init
    return jsonResponse({ ok: true })
  })
  await requestJson('/api/v1/math/daily', { headers: { 'X-Test': '1' } })
  assert.equal(seen?.redirect, 'manual')
  assert.equal(seen?.credentials, 'include')
  assert.equal(new Headers(seen?.headers).get('X-Test'), '1')
})

test('parseApiError maps an opaque manual redirect (status 0) to auth_redirect', async () => {
  const opaque = {
    ok: false,
    status: 0,
    type: 'opaqueredirect',
    redirected: false,
    headers: new Headers(),
    text: async () => '',
  } as unknown as Response
  const error = await parseApiError(opaque)
  assert.equal(error.code, 'auth_redirect')
  assert.equal(error.status, 401)
  assert.equal(error.message, UNAUTHORIZED_MESSAGE)
})

test('parseApiError maps a readable 302 to auth_redirect', async () => {
  const response = new Response('', { status: 302, headers: { location: 'https://sso.example/start' } })
  const error = await parseApiError(response)
  assert.equal(error.code, 'auth_redirect')
  assert.equal(error.status, 401)
})

test('requestJson rejects a non-JSON 200 shell page with a clear message', async () => {
  stubFetch(async () => htmlResponse())
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'invalid_response')
    assert.equal(error.status, 502)
    assert.equal(error.message, INVALID_RESPONSE_MESSAGE)
    return true
  })
})

test('requestJson maps fetch TypeError to network_error instead of leaking Failed to fetch', async () => {
  stubFetch(async () => {
    throw new TypeError('Failed to fetch')
  })
  await assert.rejects(requestJson('/api/v1/english/words/queue'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'network_error')
    assert.equal(error.status, 0)
    assert.equal(error.message, NETWORK_MESSAGE)
    return true
  })
})

test('requestJson preserves AbortError so callers can cancel silently', async () => {
  const abort = new DOMException('aborted', 'AbortError')
  stubFetch(async () => {
    throw abort
  })
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => error === abort)
})

test('requestJson maps malformed JSON body to invalid_response', async () => {
  stubFetch(
    async () =>
      new Response('{broken', { status: 200, headers: { 'content-type': 'application/json' } }),
  )
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'invalid_response')
    return true
  })
})

test('requestJson maps gateway 502 to a retryable message', async () => {
  stubFetch(async () => new Response('bad gateway', { status: 502, headers: { 'content-type': 'text/plain' } }))
  await assert.rejects(requestJson('/api/v1/math/daily'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'gateway_unavailable')
    assert.equal(error.status, 502)
    assert.equal(error.message, GATEWAY_MESSAGE)
    return true
  })
})

test('parseApiError preserves documented service failures and masks unrecognized gateway details', async () => {
  for (const code of ['idempotency_store_unavailable', 'rating_storage_unavailable', 'AI_QUOTA_UNAVAILABLE']) {
    const error = await parseApiError(jsonResponse({ error: { code, message: 'internal details', request_id: 'r2' } }, 503))
    assert.equal(error.code, code)
    assert.equal(error.requestId, 'r2')
    assert.notEqual(error.message, 'internal details')
    assert.notEqual(error.message, GATEWAY_MESSAGE)
  }
  const unknown = await parseApiError(jsonResponse({ error: { code: 'internal', message: 'internal details' } }, 503))
  assert.equal(unknown.code, 'gateway_unavailable')
  assert.equal(unknown.message, GATEWAY_MESSAGE)
})

test('parseApiError reports rating eligibility without treating it as an expired session', async () => {
  const error = await parseApiError(jsonResponse({ error: { code: 'rating_successful_usage_required' } }, 403))
  assert.equal(error.code, 'rating_successful_usage_required')
  assert.equal(error.message, '成功使用这个渠道模型后才能评价。')
  assert.equal(isSessionExpired(error), false)
})

test('parseApiError distinguishes a request in progress and job admission failures', async () => {
  for (const [code, status] of [['idempotency_in_progress', 409], ['job_queue_full', 429], ['job_submit_rate_limited', 429]] as const) {
    const error = await parseApiError(jsonResponse({ error: { code, message: '请稍后重试' } }, status))
    assert.equal(error.code, code)
    assert.equal(error.message, '请稍后重试')
  }
})

test('parseApiError keeps backend JSON error details for non-auth failures', async () => {
  const response = jsonResponse({ error: { code: 'validation_error', message: 'bad input' } }, 422)
  const error = await parseApiError(response)
  assert.equal(error.code, 'validation_error')
  assert.equal(error.message, 'bad input')
  assert.equal(error.status, 422)
})

test('isJsonResponse only accepts JSON media types', () => {
  assert.equal(isJsonResponse(jsonResponse({})), true)
  assert.equal(isJsonResponse(new Response('{}', { headers: { 'content-type': 'application/problem+json' } })), true)
  assert.equal(isJsonResponse(htmlResponse()), false)
})

test('isSessionExpired only covers missing/expired sessions, not ordinary 403 permissions', () => {
  assert.equal(isSessionExpired(new ApiError('unauthorized', 'x', 401)), true)
  assert.equal(isSessionExpired(new ApiError('auth_redirect', 'x', 401)), true)
  assert.equal(isSessionExpired(new ApiError('forbidden', FORBIDDEN_MESSAGE, 403)), false)
  assert.equal(isSessionExpired(new ApiError('owner_required', 'owner required', 403)), false)
  // Cache bypass stays broader: any auth/permission failure must not serve stale private data.
  assert.equal(isAuthError(new ApiError('forbidden', FORBIDDEN_MESSAGE, 403)), true)
  assert.equal(isAuthError(new ApiError('owner_required', 'owner required', 403)), true)
})

function setOnline(value: boolean): void {
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { onLine: value },
  })
}

test.afterEach(() => {
  Reflect.deleteProperty(globalThis, 'navigator')
})

test('cacheFallbackReason never lets auth or HTML-shell failures reuse cached private data', () => {
  assert.equal(cacheFallbackReason(new ApiError('auth_redirect', 'x', 401)), null)
  assert.equal(cacheFallbackReason(new ApiError('unauthorized', 'x', 401)), null)
  assert.equal(cacheFallbackReason(new ApiError('forbidden', 'x', 403)), null)
  assert.equal(cacheFallbackReason(new ApiError('invalid_response', 'x', 502)), null)
  assert.equal(cacheFallbackReason(new ApiError('gateway_unavailable', 'x', 502)), null)
})

test('cacheFallbackReason allows stale local data only when the browser is explicitly offline', () => {
  setOnline(true)
  assert.equal(cacheFallbackReason(new ApiError('network_error', NETWORK_MESSAGE, 0)), null)
  setOnline(false)
  assert.equal(cacheFallbackReason(new ApiError('network_error', NETWORK_MESSAGE, 0)), 'offline')
})
