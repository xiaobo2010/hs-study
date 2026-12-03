import assert from 'node:assert/strict'
import test from 'node:test'
import {
  RECAP_TASKS,
  findRecapTask,
  normalizeRecapTask,
  recapBackTarget,
  recapEntryHref,
  recapTaskFromQuery,
  recapTaskHref,
  recapTaskTitle,
} from '../../src/views/chinese/recapTasks.js'

test('复盘任务清单固定且 key 唯一，首页按顺序列出', () => {
  assert.deepEqual(RECAP_TASKS.map((task) => task.key), [
    'review',
    'language',
    'structure',
    'materials',
    'save',
  ])
  assert.equal(new Set(RECAP_TASKS.map((task) => task.key)).size, RECAP_TASKS.length)
  for (const task of RECAP_TASKS) {
    assert.ok(task.title)
    assert.ok(task.desc)
  }
})

test('?w=recap 的 task 解析：规范名、别名与未知值', () => {
  assert.equal(recapTaskFromQuery({ w: 'recap', task: 'review' }), 'review')
  assert.equal(recapTaskFromQuery({ w: 'recap', task: 'language' }), 'language')
  assert.equal(recapTaskFromQuery({ w: 'recap', task: 'structure' }), 'structure')
  assert.equal(recapTaskFromQuery({ w: 'recap', task: 'materials' }), 'materials')
  assert.equal(recapTaskFromQuery({ w: 'recap', task: 'save' }), 'save')

  assert.equal(normalizeRecapTask('OUTLINE'), 'structure')
  assert.equal(normalizeRecapTask('diagnosis'), 'language')
  assert.equal(normalizeRecapTask('quotes'), 'save')
  assert.equal(normalizeRecapTask('rewrite'), 'language')
  assert.equal(normalizeRecapTask('parse'), 'structure')
  assert.equal(normalizeRecapTask('bogus'), null)
  assert.equal(normalizeRecapTask(''), null)
  assert.equal(normalizeRecapTask(undefined), null)
  assert.equal(recapTaskFromQuery({ w: 'recap', task: ['review', 'save'] }), null)
})

test('任务深链保留 from，并覆盖旧 task；首页深链去掉 task', () => {
  assert.deepEqual(recapTaskHref('structure', { w: 'recap', from: 'pass:p1', task: 'review' }), {
    path: '/chinese/composition',
    query: { w: 'recap', from: 'pass:p1', task: 'structure' },
  })
  assert.deepEqual(recapEntryHref({ w: 'recap', from: 'question:q9', task: 'finish' }), {
    path: '/chinese/composition',
    query: { w: 'recap', from: 'question:q9' },
  })
  assert.deepEqual(recapTaskHref('review'), {
    path: '/chinese/composition',
    query: { w: 'recap', task: 'review' },
  })
})

test('返回复盘入口只去掉 task，保留 w=recap 与来源', () => {
  assert.deepEqual(recapBackTarget({ w: 'recap', task: 'language', from: 'pass:p1' }), {
    path: '/chinese/composition',
    query: { w: 'recap', from: 'pass:p1' },
  })
  assert.deepEqual(recapBackTarget({ w: 'recap', from: 'practice:q3' }), {
    path: '/chinese/composition',
    query: { w: 'recap', from: 'practice:q3' },
  })
})

test('任务标题可回退，未知任务不伪造标题', () => {
  assert.equal(findRecapTask('language')?.title, '语言诊断')
  assert.equal(findRecapTask('bogus'), null)
  assert.equal(recapTaskTitle('save'), '摘句与入库')
  assert.equal(recapTaskTitle('bogus'), '写作复盘')
})
