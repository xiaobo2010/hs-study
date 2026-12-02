import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'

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

test('公开素材卡只保留右上角五角星管理收藏，不再有重复的存库按钮', () => {
  const source = read('src/views/chinese/WenshuCardsBook.vue')
  assert.ok(!source.includes('存到个人素材库'), '旧的重复操作应删除')
  assert.ok(!source.includes('saveToMine'), '旧的 saveToMine 应删除')
  assert.ok(!source.includes('BookmarkPlus'), '旧的存库图标应删除')
  assert.ok(source.includes("from '@/api/chinese'"))
  assert.ok(source.includes('collectWritingMaterial'))
  assert.ok(source.includes('uncollectWritingMaterial'))
  assert.ok(source.includes('fetchCollectedWritingMaterials'))
  assert.ok(source.includes('MaterialCompactCard'))
  assert.match(source, /:star-label="isCollected\(m\.id\) \? '取消收藏/)
  assert.match(source, /@star="toggleFav\(m\)"/)
  assert.match(source, /favOnly = ref\(false\)/)
  assert.match(source, /isCollected\(m\.id\)/)
})

test('公开素材列表改为纵向紧凑卡片，点击展开且可收起', () => {
  const source = read('src/views/chinese/WenshuCardsBook.vue')
  assert.match(source, /<FilterResults class="space-y-2">/)
  assert.ok(!source.includes('sm:grid-cols-2 xl:grid-cols-3'))
  assert.ok(source.includes(':quote="wenshuCardQuote(m)"'))
  assert.ok(source.includes(':expanded="previewId === m.id"'))
  assert.ok(source.includes('@toggle="togglePreview(m.id)"'))
  assert.ok(source.includes('@collapse="collapsePreview(m.id)"'))
  assert.ok(source.includes('function togglePreview'))
  assert.ok(source.includes('function collapsePreview'))
  assert.ok(source.includes('previewId.value = id'))
})

test('紧凑卡片组件默认收起一条金句，星星在右上角并提供收起按钮', () => {
  const source = read('src/views/chinese/MaterialCompactCard.vue')
  assert.ok(source.includes('material-card-quote'))
  assert.ok(source.includes('material-card-star'))
  assert.ok(source.includes('material-card-collapse'))
  assert.ok(source.includes('aria-pressed="starred"'))
  assert.ok(source.includes('v-if="quote"'))
  assert.ok(source.includes('v-if="expanded"'))
  assert.ok(source.includes('material-expand-enter-active'))
})

test('个人素材列表复用紧凑卡片并保留编辑、深链、筛选、生成和核实', () => {
  const source = read('src/views/chinese/MaterialsView.vue')
  assert.ok(source.includes("import MaterialCompactCard from './MaterialCompactCard.vue'"))
  assert.ok(source.includes('personalMaterialQuote'))
  assert.ok(source.includes(':expanded="expandedId === m.id || editingId === m.id"'))
  assert.ok(source.includes('@collapse="collapseMaterial(m)"'))
  assert.ok(source.includes('function toggleMaterial'))
  assert.ok(source.includes('generateWritingMaterial'))
  assert.ok(source.includes('verifyWritingMaterial'))
  assert.ok(source.includes('updateWritingMaterial'))
  assert.ok(source.includes('deleteWritingMaterial'))
  assert.ok(source.includes('detailId'))
  assert.ok(source.includes("item: String(m.id)"))
  assert.ok(source.includes('themeFilter'))
  assert.ok(source.includes('kindFilter'))
})

test('旧版详情页深链与返回个人素材仍可用，并显示收藏来源', () => {
  const detail = read('src/views/chinese/ChineseMaterialDetail.vue')
  assert.ok(detail.includes('fetchLibraryItem(`writing_material:${id}`)'))
  assert.ok(detail.includes('/chinese/materials?tab=mine'))
  const panel = read('src/views/library/MaterialItemPanel.vue')
  assert.ok(panel.includes('来自公开素材'))
  const spaces = read('src/views/library/writingSpaces.ts')
  assert.ok(spaces.includes('wenshuCardId'))
})

test('收藏 API 使用服务端素材端点并兼容旧版 fav', () => {
  const api = read('src/api/chinese.ts')
  assert.ok(api.includes("`${MATERIALS_PATH}/collected`"))
  assert.ok(api.includes("`${MATERIALS_PATH}/collect`"))
  assert.ok(api.includes("`${MATERIALS_PATH}/collect/${encodeURIComponent(cardId)}`"))
  const cards = read('src/views/chinese/materialCards.ts')
  assert.ok(cards.includes('collectedCardIds'))
  assert.ok(cards.includes('fav'))
})
