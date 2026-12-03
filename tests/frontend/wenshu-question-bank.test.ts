import assert from 'node:assert/strict'
import test from 'node:test'
import {
  filterQuestionBank,
  normalizeQuestionText,
  questionIdFromQuery,
  questionMatchesKeyword,
  questionPreviewExcerpt,
  questionPromptExcerpt,
  type QuestionBankItem,
} from '../../src/views/chinese/wenshuQuestionBank'

const base: QuestionBankItem = {
  id: 'q1',
  year: '2025',
  region: '浙江卷',
  type: '真题',
  material: '阅读下面的材料，根据要求写作。\n\n在快与慢之间，找到自己的节奏。',
  keywords: ['节奏', '快慢'],
  angles: ['以慢制快'],
  tips: '不要只写速度',
  mother: '成长',
}

test('题面摘要压缩空白、截断并以空题兜底', () => {
  assert.equal(normalizeQuestionText(' 快\n\n 与  慢 '), '快 与 慢')
  assert.equal(questionPromptExcerpt(base, 12), '阅读下面的材料，根据要求……')
  assert.equal(questionPromptExcerpt({ ...base, material: '' }), '未命名题目')
  assert.match(questionPreviewExcerpt(base), /在快与慢之间/)
  assert.equal(questionPreviewExcerpt({ ...base, material: '' }), '（还没有材料）')
})

test('关键词搜索覆盖年份、地区、材料、关键词、角度、要点和母题', () => {
  for (const keyword of ['2025', '浙江', '材料', '节奏', '以慢制快', '速度', '成长']) {
    assert.equal(questionMatchesKeyword(base, keyword), true, keyword)
  }
  assert.equal(questionMatchesKeyword(base, '  节奏  '), true)
  assert.equal(questionMatchesKeyword(base, '不存在'), false)
  assert.equal(questionMatchesKeyword(base, ''), true)
})

test('题库筛选保留来源与年份条件，并支持本地关键词', () => {
  const other: QuestionBankItem = {
    ...base,
    id: 'q2',
    year: '2024',
    region: '江苏卷',
    type: '模拟题',
    material: '关于边界的材料',
    keywords: ['边界'],
  }
  const items = [base, other]
  assert.deepEqual(
    filterQuestionBank(items, { group: '真题' }).map((q) => q.id),
    ['q1'],
  )
  assert.deepEqual(
    filterQuestionBank(items, { year: '2024' }).map((q) => q.id),
    ['q2'],
  )
  assert.deepEqual(
    filterQuestionBank(items, { keyword: '边界' }).map((q) => q.id),
    ['q2'],
  )
  assert.deepEqual(
    filterQuestionBank(items, { group: '真题', year: '2024', keyword: '边界' }).map((q) => q.id),
    [],
  )
})

test('深链题目不被筛选隐藏，且不会重复插入', () => {
  const items = [base, { ...base, id: 'q2', type: '模拟题', material: '另一道题' }]
  assert.deepEqual(
    filterQuestionBank(items, { group: '真题' }, { pinnedId: 'q2' }).map((q) => q.id),
    ['q2', 'q1'],
  )
  assert.deepEqual(
    filterQuestionBank(items, { group: '真题' }, { pinnedId: 'q1' }).map((q) => q.id),
    ['q1'],
  )
  assert.deepEqual(
    filterQuestionBank(items, { group: '真题' }, { pinnedId: 'missing' }).map((q) => q.id),
    ['q1'],
  )
})

test('只接受字符串深链 id', () => {
  assert.equal(questionIdFromQuery(' q1 '), 'q1')
  assert.equal(questionIdFromQuery(['q1', 'q2']), '')
  assert.equal(questionIdFromQuery(undefined), '')
})
