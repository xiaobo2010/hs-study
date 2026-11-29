import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { spaceViews } from '../../src/views/library/writingSpaces.js'

function locate(rel: string): string {
  for (const start of [process.cwd(), __dirname]) {
    let dir = start
    for (let i = 0; i < 10; i++) {
      const candidate = path.join(dir, rel)
      if (fs.existsSync(candidate)) return candidate
      const parent = path.dirname(dir)
      if (parent === dir) break
      dir = parent
    }
  }
  throw new Error(`找不到源文件：${rel}`)
}

function read(rel: string): string {
  return fs.readFileSync(locate(rel), 'utf8')
}

test('ChinesePracticesView 复用 PersonalSpaceView 的中文变体', () => {
  const src = read('src/views/chinese/ChinesePracticesView.vue')
  assert.ok(src.includes("import PersonalSpaceView from '@/views/library/PersonalSpaceView.vue'"))
  assert.ok(src.includes('<PersonalSpaceView variant="chinese"'))
})

test('中文个人空间只保留语文写作分类，仍能搜索、编辑、删除和续写', () => {
  const src = read('src/views/library/PersonalSpaceView.vue')
  assert.ok(src.includes("variant?: 'global' | 'chinese'"))
  assert.ok(src.includes('CHINESE_VIEW_KEYS'))
  for (const key of ['practice', 'work', 'language', 'imitation', 'paragraph', 'outline', 'collection']) {
    assert.ok(src.includes(`'${key}'`), `中文分类缺：${key}`)
    assert.ok(spaceViews.some((view) => view.key === key), `全局分类表缺：${key}`)
  }
  assert.ok(src.includes('v-for="view in availableViews"'))
  assert.ok(src.includes('onSearchInput'))
  assert.ok(src.includes('openEditor'))
  assert.ok(src.includes('removeSelected'))
  assert.ok(src.includes("isChinese.value ? 'edit' : 'item'"), '中文用 edit 查询参数，全局仍用 item')
  assert.ok(src.includes('route.query.edit'))
  assert.ok(src.includes('route.query.item'))
  assert.ok(src.includes(":variant=\"isChinese ? 'chinese' : 'global'\""))
})

test('中文加载使用 ChineseOvenLoader，全局仍用原有骨架屏', () => {
  const space = read('src/views/library/PersonalSpaceView.vue')
  assert.ok(space.includes("import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'"))
  assert.ok(space.includes('loading && isChinese'))
  assert.ok(space.includes('<Skeleton v-else-if="loading"'))
  assert.ok(space.includes('detailLoading && isChinese'))
  assert.ok(space.includes('loadingMore && isChinese'))

  const editor = read('src/components/library/LibraryItemEditor.vue')
  assert.ok(editor.includes("variant?: 'global' | 'chinese'"))
  assert.ok(editor.includes("import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'"))
  assert.ok(editor.includes('isChineseVariant'))
  assert.ok(editor.includes('<ChineseOvenLoader />'))
  assert.ok(editor.includes('<Skeleton :lines="5"'))
})

test('作文流程回退链接改到 /chinese/practices?edit=', () => {
  const src = read('src/views/chinese/WenshuPractice.vue')
  assert.ok(src.includes('restoreFallbackHref'))
  assert.ok(src.includes('/chinese/practices?edit=${encodeURIComponent(id)}'))
  assert.ok(!src.includes('/library?tab=practice'))
  assert.ok(src.includes('去已保存练习'))
})
