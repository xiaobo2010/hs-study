import assert from 'node:assert/strict'
import test from 'node:test'
import type { RouteLocationNormalizedLoaded, Router } from 'vue-router'
import { compositionActiveKey, compositionRailGroups } from '../../src/layouts/compositionRail.js'
import {
  essayFlowRedirect,
  findWenshuDirItem,
  goW,
  normalizeWenshuView,
  outlineStepRedirect,
  wenshuDirectory,
} from '../../src/views/chinese/wenshuNav.js'

function fakeRoute(path: string, query: Record<string, string> = {}) {
  return { path, query } as unknown as RouteLocationNormalizedLoaded
}

function fakeRouter() {
  const pushes: unknown[] = []
  const router = { push: (to: unknown) => { pushes.push(to); return Promise.resolve() } } as unknown as Router
  return { router, pushes }
}

test('作文目录只有一个完整写作入口，写作练习下是「写作复盘」，素材库入口已删', () => {
  const keys = wenshuDirectory.flatMap((g) => g.items.map((i) => i.key))
  assert.equal(new Set(keys).size, keys.length, '目录 key 不应重复')
  assert.ok(!keys.includes('outline'))
  assert.ok(!keys.includes('essay'))
  assert.ok(!keys.includes('materials'), '素材库入口应从作文目录删除')
  assert.ok(!keys.includes('rewrite'), '片段修改已并入写作复盘')
  assert.ok(!keys.includes('parse'), '结构分析已并入写作复盘')
  const essayItems = wenshuDirectory.flatMap((g) => g.items).filter((i) => i.path === '/chinese/composition/essay')
  assert.equal(essayItems.length, 1)
  assert.deepEqual(essayItems[0].query, { tab: 'history' })
  const practice = findWenshuDirItem('practice')
  assert.ok(practice)
  assert.equal(practice.item.query?.w, 'practice')
  const recap = findWenshuDirItem('recap')
  assert.ok(recap)
  assert.equal(recap.group, '写作练习')
  assert.equal(recap.item.title, '写作复盘')
  assert.equal(recap.item.query?.w, 'recap')
})

test('旧 rewrite/parse 名称归一到 recap，未知名称不猜', () => {
  assert.equal(normalizeWenshuView('rewrite'), 'recap')
  assert.equal(normalizeWenshuView('parse'), 'recap')
  assert.equal(normalizeWenshuView('recap'), 'recap')
  assert.equal(normalizeWenshuView('cards'), 'cards')
  assert.equal(normalizeWenshuView('home'), 'home')
  assert.equal(normalizeWenshuView('bogus'), null)
  assert.equal(normalizeWenshuView(''), null)
  assert.equal(normalizeWenshuView(undefined), null)
})

test('goW 对旧名称也落到 recap，透传 query 不丢', () => {
  const { router, pushes } = fakeRouter()
  goW(router, 'parse', { from: 'question:q1' })
  goW(router, 'rewrite')
  goW(router, 'recap', { from: 'pass:p1' })
  assert.deepEqual(pushes, [
    { path: '/chinese/composition', query: { w: 'recap', from: 'question:q1' } },
    { path: '/chinese/composition', query: { w: 'recap' } },
    { path: '/chinese/composition', query: { w: 'recap', from: 'pass:p1' } },
  ])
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

test('高亮判定覆盖工作台各入口与习作库，旧 w 值高亮到写作复盘', () => {
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition')), 'home')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'practice' })), 'practice')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'recap' })), 'recap')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'rewrite' })), 'recap')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'parse' })), 'recap')
  assert.equal(compositionActiveKey(fakeRoute('/chinese/composition', { w: 'bogus' })), '')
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
