import assert from 'node:assert/strict'
import test from 'node:test'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { compositionActiveKey, compositionRailGroups } from '../../src/layouts/compositionRail.js'
import {
  essayFlowRedirect,
  findWenshuDirItem,
  outlineStepRedirect,
  wenshuDirectory,
} from '../../src/views/chinese/wenshuNav.js'

function fakeRoute(path: string, query: Record<string, string> = {}) {
  return { path, query } as unknown as RouteLocationNormalizedLoaded
}

test('作文目录只有一个完整写作入口，outline 独立项与 essay 批改项都已合并进统一流程', () => {
  const keys = wenshuDirectory.flatMap((g) => g.items.map((i) => i.key))
  assert.equal(new Set(keys).size, keys.length, '目录 key 不应重复')
  assert.ok(!keys.includes('outline'))
  assert.ok(!keys.includes('essay'))
  const essayItems = wenshuDirectory.flatMap((g) => g.items).filter((i) => i.path === '/chinese/composition/essay')
  assert.equal(essayItems.length, 1)
  assert.deepEqual(essayItems[0].query, { tab: 'history' })
  const practice = findWenshuDirItem('practice')
  assert.ok(practice)
  assert.equal(practice.item.query?.w, 'practice')
})

test('旧 outline 链接重定向到统一流程并带 step=outline，原 query 透传不丢', () => {
  const out = outlineStepRedirect({ query: { practice: 'q42' } })
  assert.equal(out.path, '/chinese/composition')
  assert.deepEqual(out.query, { practice: 'q42', w: 'practice', step: 'outline' })
})

test('旧 essay 链接重定向到统一流程，交接 query 全部透传', () => {
  const out = essayFlowRedirect({ query: { practice: 'q7', from: 'parse' } })
  assert.equal(out.path, '/chinese/composition')
  assert.deepEqual(out.query, { practice: 'q7', from: 'parse', w: 'practice' })
  const empty = essayFlowRedirect({ query: {} })
  assert.deepEqual(empty.query, { w: 'practice' })
})

test('高亮判定覆盖工作台各入口与习作库', () => {
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition')), 'home')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'practice' })), 'practice')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition/essay', { tab: 'history' })), 'history')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/materials')), 'materials')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/materials/new')), 'materials')
  assert.equal(compositionActiveKey(fakeRoute('/library', { tab: 'practice' })), 'mine')
  assert.equal(compositionActiveKey(fakeRoute('/math/lab')), '')
})

test('收起 rail 与展开菜单共用同一份目录数据，条目都能导航', () => {
  assert.equal(compositionRailGroups.length, wenshuDirectory.length)
  for (const [index, group] of compositionRailGroups.entries()) {
    assert.equal(group.items.length, wenshuDirectory[index].items.length)
    for (const item of group.items) {
      assert.ok(item.title)
      assert.ok(item.to.startsWith('/'))
    }
  }
})
