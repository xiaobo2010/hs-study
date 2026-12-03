import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiError } from '../../src/api/client.js'
import { createCoachRatingController } from '../../src/components/coach/coachModelRating.js'
import type { CoachModelRating, ModelRatingResult } from '../../src/types/coach.js'

function model(targetId = 42, overrides: Partial<CoachModelRating> = {}, available = true) {
  return {
    ratingTargetId: targetId,
    available,
    rating: { likes: 0, dislikes: 0, sample: 0, myRating: null, canRate: true, reason: null, ...overrides } as CoachModelRating,
  }
}

test('the server vote updates aliases for its target and blocks a duplicate in-flight vote', async () => {
  const first = model()
  const alias = model()
  const unrelated = model(43)
  let resolve!: (result: ModelRatingResult) => void
  const controller = createCoachRatingController({
    models: () => [first, alias, unrelated],
    mock: false,
    transport: {
      rate: () => new Promise((done) => { resolve = done }),
      withdraw: async () => assert.fail('unexpected withdrawal'),
    },
  })
  const pending = controller.vote(first, 'like')
  assert.equal(controller.pendingFor(alias), true)
  assert.equal(await controller.vote(alias, 'dislike'), false)
  resolve({ targetId: 42, myRating: 'like', likes: 4, dislikes: 2, sample: 6 })
  assert.equal(await pending, true)
  assert.deepEqual(alias.rating, first.rating)
  assert.equal(alias.rating.myRating, 'like')
  assert.equal(unrelated.rating.myRating, null)
})

test('an ineligible or unavailable model is not votable and an unavailable target allows withdrawal', async () => {
  const unavailable = model(42, { canRate: false, myRating: 'like', likes: 4, sample: 4 }, false)
  const ineligible = model(43, { canRate: false })
  const withdrawn: number[] = []
  const controller = createCoachRatingController({
    models: () => [unavailable, ineligible],
    mock: false,
    transport: {
      rate: async () => assert.fail('unexpected vote'),
      withdraw: async (id) => { withdrawn.push(id) },
    },
  })
  assert.equal(await controller.vote(unavailable, 'dislike'), false)
  assert.equal(await controller.vote(ineligible, 'like'), false)
  assert.equal(await controller.withdraw(unavailable), true)
  assert.deepEqual(withdrawn, [42])
  assert.equal(unavailable.rating.likes, 3)
  assert.equal(unavailable.rating.myRating, null)
})

test('late results from the previous account cannot update the new account rating', async () => {
  const first = model()
  const next = model()
  let current = first
  let generation = 1
  let resolve!: (result: ModelRatingResult) => void
  const controller = createCoachRatingController({
    models: () => [current],
    mock: false,
    token: () => generation,
    isCurrent: (token) => token === generation,
    transport: {
      rate: () => new Promise((done) => { resolve = done }),
      withdraw: async () => assert.fail('unexpected withdrawal'),
    },
  })
  const pending = controller.vote(first, 'like')
  current = next
  generation += 1
  resolve({ targetId: 42, myRating: 'like', likes: 4, dislikes: 2, sample: 6 })
  assert.equal(await pending, false)
  assert.equal(next.rating.myRating, null)
  assert.equal(controller.pendingFor(next), false)
})

test('a failed rating leaves the current vote intact and shows a retryable error', async () => {
  const current = model(42, { myRating: 'like', likes: 1, sample: 1 })
  const controller = createCoachRatingController({
    models: () => [current],
    mock: false,
    transport: {
      rate: async () => { throw new ApiError('rating_rate_limited', '', 429) },
      withdraw: async () => assert.fail('unexpected withdrawal'),
    },
  })
  assert.equal(await controller.vote(current, 'dislike'), false)
  assert.equal(current.rating.myRating, 'like')
  assert.match(controller.errorFor(current), /频繁/)
  assert.equal(controller.pendingFor(current), false)
})
