import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { entryKind } from '../../src/lib/wordStudy.js'
import { mockWordBooks, words as mockWords } from '../../src/mock/english.js'

function source(path: string): string {
  return readFileSync(path, 'utf8')
}

const api = source('src/api/english.ts')
const wordsView = source('src/views/english/WordsView.vue')
const goalMeter = source('src/components/words/WordGoalMeter.vue')

test('word queue requests stay on the queue endpoint with an explicit bounded limit', () => {
  assert.match(api, /WORDS_QUEUE_PATH = '\/api\/v1\/english\/words\/queue'/)
  assert.match(api, /\?limit=\$\{limit\}/)
  assert.match(api, /Math\.min\(Math\.max\(Math\.round\(options\.limit\), 1\), 100\)/)
})

test('study plan saves through the words book endpoint instead of overwriting the profile', () => {
  assert.match(api, /WORDS_BOOK_PATH = '\/api\/v1\/english\/words\/book'/)
  assert.match(api, /WORDS_BOOKS_PATH = '\/api\/v1\/english\/words\/books'/)
  assert.match(api, /export async function updateWordPlan[\s\S]{0,600}?method: 'PUT'/)
  assert.match(api, /JSON\.stringify\(\{ bookId: input\.bookId, dailyNewWords: input\.dailyNewWords \}\)/)
  assert.match(api, /export async function fetchWordPlan[\s\S]{0,400}?fetchProfile\(\)/)
  assert.ok(!/updateProfile\(/.test(api))
  assert.ok(!/method: 'PATCH'/.test(api))
})

test('mock mode persists the plan locally without pretending there is a server', () => {
  assert.match(api, /export async function updateWordPlan[\s\S]{0,900}?localStorage\.setItem\(/)
  assert.match(api, /WORD_PLAN_STORAGE_KEY = 'hs-word-plan'/)
})

test('mock word list covers phrases and variant listings for both orderings', () => {
  assert.equal(mockWordBooks[0]?.id, 'gaokao-3500')
  const ids = new Set(mockWords.map((item) => item.id))
  assert.equal(ids.size, mockWords.length)
  const phrases = mockWords.filter((item) => entryKind(item.word, item.meaning) === 'phrase')
  const variants = mockWords.filter(
    (item) => item.word.includes(' ') && entryKind(item.word, item.meaning) === 'word',
  )
  assert.ok(phrases.length >= 2, 'mock words should include phrase entries')
  assert.ok(variants.length >= 1, 'mock words should include a variant listing')
  assert.ok(phrases.every((item) => item.word.trim().split(/\s+/).length >= 2))
})

test('spelling checks accept full phrases through the shared comparator', () => {
  assert.match(wordsView, /spellingAccepts\(/)
  assert.match(goalMeter, /本轮词单/)
  assert.match(goalMeter, /每日计划/)
})

test('saving a plan never silently reloads the live round', () => {
  const body = wordsView.slice(
    wordsView.indexOf('async function savePlan'),
    wordsView.indexOf('async function refreshTodayProgress'),
  )
  assert.ok(body.length > 0)
  assert.ok(!/load\(\)/.test(body))
  assert.ok(!/resetAll\(\)/.test(body))
  assert.match(body, /本轮词单不变/)
})
