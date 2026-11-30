import assert from 'node:assert/strict'
import test from 'node:test'
import { rateCoachModel, withdrawCoachModelRating } from '../../src/api/coach.js'
import { ApiError } from '../../src/api/client.js'

const originalFetch = globalThis.fetch

test.afterEach(() => {
  globalThis.fetch = originalFetch
})

test('rating writes the immutable target and only the selected value', async () => {
  let url = ''
  let options: RequestInit | undefined
  const result = { targetId: 42, myRating: 'like', likes: 1, dislikes: 0, sample: 1 }
  globalThis.fetch = async (input, init) => {
    url = String(input)
    options = init
    return new Response(JSON.stringify(result), { headers: { 'content-type': 'application/json' } })
  }
  assert.deepEqual(await rateCoachModel(42, 'like'), result)
  assert.equal(url, '/api/v1/ai/rating-targets/42/rating')
  assert.equal(options?.method, 'PUT')
  assert.deepEqual(JSON.parse(String(options?.body)), { value: 'like' })
  assert.equal(options?.credentials, 'include')
})

test('withdrawal accepts an empty 204 response', async () => {
  let method: string | undefined
  globalThis.fetch = async (_input, init) => {
    method = init?.method
    return new Response(null, { status: 204 })
  }
  assert.equal(await withdrawCoachModelRating(42), undefined)
  assert.equal(method, 'DELETE')
})

test('rating does not treat missing eligibility as success', async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({
    error: { code: 'rating_successful_usage_required', message: 'successful usage required' },
  }), { status: 403, headers: { 'content-type': 'application/json' } })
  await assert.rejects(rateCoachModel(42, 'dislike'), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'rating_successful_usage_required')
    return true
  })
})

test('invalid target ids never reach the network', () => {
  let calls = 0
  globalThis.fetch = async () => {
    calls += 1
    return new Response(null, { status: 204 })
  }
  for (const id of [0, -1, Number.NaN, Number.MAX_SAFE_INTEGER + 1, 1.5]) {
    assert.throws(() => rateCoachModel(id, 'like'), RangeError)
    assert.throws(() => withdrawCoachModelRating(id), RangeError)
  }
  assert.equal(calls, 0)
})
