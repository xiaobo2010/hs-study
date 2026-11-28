import assert from 'node:assert/strict'
import test from 'node:test'
import {
  DEFAULT_DAILY_NEW_WORDS,
  DEFAULT_WORD_BOOK_ID,
  REVIEW_ROUND_FALLBACK,
  buildMeaningChoices,
  entryKind,
  fisherYates,
  kindCounts,
  normalizeSpelling,
  orderWordIds,
  parseWordPlan,
  queueLimitForPlan,
  spellingAccepts,
  spellingTarget,
  visibleWordIds,
} from '../../src/lib/wordStudy.js'

function lcg(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state * 1664525 + 1013904223) >>> 0
    return state / 0x100000000
  }
}

test('normalizeSpelling folds case, full-width forms and repeated whitespace', () => {
  assert.equal(normalizeSpelling('  Hide   AND \u3000Seek '), 'hide and seek')
  assert.equal(normalizeSpelling('ＬＯＯＫ FORWARD to'), 'look forward to')
  assert.equal(normalizeSpelling('\tWake\u00a0up\n'), 'wake up')
})

test('entryKind keeps real multi-word entries as phrases', () => {
  const phrases: [string, string][] = [
    ['hide and seek', '捉迷藏'],
    ['a can opener', '开罐器'],
    ['according to', 'ad. 按照，根据'],
    ['chain store', '连锁店【空格符号】'],
    ['Lost & Found', '失物招领处'],
    ['Christmas card', '圣诞卡'],
    ['the butterfly', '蝶泳'],
    ['from mouth to mouth', 'ad. 口口相传；人传人地'],
    ['look forward to', '盼望；期待'],
    ['take into account', '考虑到；把……计算在内'],
  ]
  for (const [word, meaning] of phrases) {
    assert.equal(entryKind(word, meaning), 'phrase', `${word} should be phrase`)
  }
})

test('entryKind classifies variant listings and alias rows as words', () => {
  const single: [string, string][] = [
    ['distinguish', '区分；辨别'],
    ['exam = examination', 'n. 考试，测试'],
    ['grey / gray', 'a. 灰色的'],
    ['come came come', 'vi. 来，来到 【一般现在 过去式 过去分词】'],
    ['criterion criteria', 'n. 标准，准则，原则【单数 复数】'],
    ['good better best', 'a. 好；良好【比较级 最高级】'],
    ['shall should', 'v. aux. 【一般现在 过去式 过去分词】'],
    ['wake woke woken', 'v. 醒来,叫醒'],
    ['teach taught taught', 'v. 教书,教'],
    ['ambassador ambassadress', 'n. 大使'],
    ['could modal', 'v. （can的过去式）可以…'],
    ['turning n', '. 拐弯处，拐角处'],
  ]
  for (const [word, meaning] of single) {
    assert.equal(entryKind(word, meaning), 'word', `${word} should be word`)
  }
})

test('spelling demands the full phrase but accepts variant listings by base form', () => {
  assert.equal(spellingAccepts('  Hide   AND seek ', 'hide and seek', '捉迷藏'), true)
  assert.equal(spellingAccepts('LOOK FORWARD TO', 'look forward to', '盼望'), true)
  assert.equal(spellingAccepts('hide and', 'hide and seek', '捉迷藏'), false)
  assert.equal(spellingAccepts('hide seek', 'hide and seek', '捉迷藏'), false)

  assert.equal(spellingTarget('wake woke woken', 'v. 醒来'), 'wake')
  assert.equal(spellingAccepts('wake', 'wake woke woken', 'v. 醒来'), true)
  assert.equal(spellingAccepts('Wake  woke woken', 'wake woke woken', 'v. 醒来'), true)
  assert.equal(spellingAccepts('woke', 'wake woke woken', 'v. 醒来'), false)

  assert.equal(spellingAccepts('exam', 'exam = examination', 'n. 考试'), true)
  assert.equal(spellingAccepts('exam = examination', 'exam = examination', 'n. 考试'), true)
  assert.equal(spellingAccepts('', 'hide and seek', '捉迷藏'), false)
})

test('fisherYates returns a permutation without mutating its input', () => {
  const input = ['a', 'b', 'c', 'd', 'e', 'f']
  const frozen = [...input]
  const shuffled = fisherYates(input, lcg(7))
  assert.deepEqual(input, frozen)
  assert.equal(shuffled.length, input.length)
  assert.deepEqual([...shuffled].sort(), [...input].sort())
  assert.notDeepEqual(shuffled, input)
  assert.deepEqual(fisherYates(input, lcg(7)), shuffled)
})

test('orderWordIds supports queue, dictionary and stable random orders', () => {
  const items = [
    { id: '1', word: 'Zoo', meaning: '动物园' },
    { id: '2', word: 'apple', meaning: '苹果' },
    { id: '3', word: 'Banana', meaning: '香蕉' },
    { id: '4', word: 'apple', meaning: '苹果（重复义）' },
  ]
  assert.deepEqual(orderWordIds(items, 'queue'), ['1', '2', '3', '4'])
  assert.deepEqual(orderWordIds(items, 'alpha'), ['2', '4', '3', '1'])

  const randomOrder = orderWordIds(items, 'random', lcg(42))
  assert.deepEqual([...randomOrder].sort(), ['1', '2', '3', '4'])
  assert.deepEqual(orderWordIds(items, 'random', lcg(42)), randomOrder)
})

test('visibleWordIds keeps the stored round order stable across renders', () => {
  const items = [
    { id: '1', word: 'hide and seek', meaning: '捉迷藏' },
    { id: '2', word: 'apple', meaning: '苹果' },
    { id: '3', word: 'look forward to', meaning: '盼望' },
    { id: '4', word: 'wake woke woken', meaning: 'v. 醒来' },
  ]
  const stored = ['3', '4', '1', '2']
  assert.deepEqual(visibleWordIds(items, stored, 'all'), ['3', '4', '1', '2'])
  assert.deepEqual(visibleWordIds(items, stored, 'phrase'), ['3', '1'])
  assert.deepEqual(visibleWordIds(items, stored, 'word'), ['4', '2'])
  assert.deepEqual(stored, ['3', '4', '1', '2'])
  assert.deepEqual(kindCounts(items), { all: 4, word: 2, phrase: 2 })
})

test('buildMeaningChoices always includes exactly one correct meaning', () => {
  const items = [{ meaning: 'a' }, { meaning: 'b' }, { meaning: 'a' }, { meaning: 'c' }, { meaning: 'd' }]
  const first = buildMeaningChoices(items, 0)
  assert.equal(first.length, 4)
  assert.equal(first.filter((choice) => choice.correct).length, 1)
  assert.equal(first.find((choice) => choice.correct)?.text, 'a')

  const rotated = buildMeaningChoices(items, 2)
  assert.equal(rotated.filter((choice) => choice.correct).length, 1)
  assert.equal(rotated.find((choice) => choice.correct)?.text, 'a')
  assert.deepEqual(buildMeaningChoices([], 0), [])
  assert.deepEqual(buildMeaningChoices(items, 99), [])
})

test('parseWordPlan reads stored scopes and never invents broken values', () => {
  assert.deepEqual(parseWordPlan(null), { bookId: DEFAULT_WORD_BOOK_ID, dailyNewWords: DEFAULT_DAILY_NEW_WORDS })
  assert.deepEqual(parseWordPlan({}), { bookId: DEFAULT_WORD_BOOK_ID, dailyNewWords: DEFAULT_DAILY_NEW_WORDS })
  assert.deepEqual(parseWordPlan({ english: { wordBook: 'cet-6', dailyNewWords: 0 } }), {
    bookId: 'cet-6',
    dailyNewWords: 0,
  })
  assert.equal(parseWordPlan({ english: { dailyNewWords: -3 } }).dailyNewWords, DEFAULT_DAILY_NEW_WORDS)
  assert.equal(parseWordPlan({ english: { dailyNewWords: 2.5 } }).dailyNewWords, DEFAULT_DAILY_NEW_WORDS)
  assert.equal(parseWordPlan({ english: { dailyNewWords: '30' } }).dailyNewWords, DEFAULT_DAILY_NEW_WORDS)
  assert.equal(parseWordPlan({ english: { dailyNewWords: 250 } }).dailyNewWords, 100)
  assert.equal(parseWordPlan({ english: { wordBook: '' } }).bookId, DEFAULT_WORD_BOOK_ID)
})

test('queueLimitForPlan maps the plan to a bounded queue page', () => {
  assert.equal(queueLimitForPlan(0), REVIEW_ROUND_FALLBACK)
  assert.equal(queueLimitForPlan(-5), REVIEW_ROUND_FALLBACK)
  assert.equal(queueLimitForPlan(50), 50)
  assert.equal(queueLimitForPlan(250), 100)
  assert.equal(queueLimitForPlan(Number.NaN), REVIEW_ROUND_FALLBACK)
})
