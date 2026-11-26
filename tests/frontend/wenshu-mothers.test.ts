import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import {
  filterByMother,
  matchesMother,
  motherIdsOfThemes,
  themeMothers,
  wenshuMothers,
} from '../../src/views/chinese/wenshuMothers.js'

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
  throw new Error(`找不到数据文件：${rel}`)
}

interface SeedMaterial {
  id: string
  title: string
  themes?: string[]
}

interface SeedMother {
  id: string
  name: string
  short: string
  desc: string
}

const materials = JSON.parse(fs.readFileSync(locate('data/seeds/chinese/wenshu/materials.json'), 'utf8')) as SeedMaterial[]
const mothersSeed = JSON.parse(fs.readFileSync(locate('data/seeds/chinese/wenshu/mothers.json'), 'utf8')) as SeedMother[]

test('六母题与 mothers.json 一一对应，id、简称、释义完全一致', () => {
  assert.equal(wenshuMothers.length, 6)
  assert.equal(wenshuMothers.length, mothersSeed.length)
  for (const seed of mothersSeed) {
    const found = wenshuMothers.find((m) => m.id === seed.id)
    assert.ok(found, `缺少母题 ${seed.id}`)
    assert.deepEqual(
      { name: found.name, short: found.short, desc: found.desc },
      { name: seed.name, short: seed.short, desc: seed.desc },
    )
  }
})

test('theme→mothers 显式分类：每个话题至少归一个合法母题，允许跨分类', () => {
  const ids = new Set(wenshuMothers.map((m) => m.id))
  const themes = Object.keys(themeMothers)
  assert.ok(themes.length > 0)
  for (const [theme, mothers] of Object.entries(themeMothers)) {
    assert.ok(mothers.length > 0, `话题「${theme}」没有归类`)
    for (const id of mothers) assert.ok(ids.has(id), `话题「${theme}」归到了不存在的母题 ${id}`)
    assert.equal(new Set(mothers).size, mothers.length, `话题「${theme}」有重复归类`)
  }
  const cross = Object.entries(themeMothers).filter(([, mothers]) => mothers.length > 1)
  assert.ok(cross.length > 0, '应存在跨分类话题')
})

test('素材话题全覆盖：materials.json 的每个话题都有显式归类', () => {
  for (const material of materials) {
    for (const theme of material.themes ?? []) {
      assert.ok(theme in themeMothers, `素材「${material.title}」的话题「${theme}」未归类`)
    }
  }
})

test('每条素材都能落到至少一个母题（不强制各母题计数相加等于素材总数）', () => {
  const unmapped = materials.filter((m) => motherIdsOfThemes(m.themes).length === 0)
  assert.deepEqual(unmapped.map((m) => m.title), [])
})

test('筛选只看显式归类，跨分类话题在多个母题下都可见', () => {
  const self = filterByMother(materials, '人与自我')
  const tech = filterByMother(materials, '人与科技')
  assert.ok(self.length > 0)
  assert.ok(tech.length > 0)
  for (const material of self) assert.ok(matchesMother(material, '人与自我'))
  const shared = materials.filter((m) => (m.themes ?? []).includes('幸福'))
  assert.ok(shared.length > 0)
  for (const material of shared) {
    assert.ok(self.includes(material), `「${material.title}」应出现在人与自我`)
    assert.ok(tech.includes(material), `「${material.title}」应出现在人与科技`)
  }
})

test('空集合与边界：未知母题、空列表、空话题都安全返回', () => {
  assert.deepEqual(filterByMother(materials, '不存在的母题'), [])
  assert.deepEqual(filterByMother([], '人与自我'), [])
  assert.deepEqual(motherIdsOfThemes([]), [])
  assert.deepEqual(motherIdsOfThemes(undefined), [])
  assert.deepEqual(motherIdsOfThemes(null), [])
  assert.deepEqual(motherIdsOfThemes(['没归类过的话题']), [])
  assert.equal(filterByMother(materials, '').length, materials.length)
  for (const card of [{ themes: [] }, { title: '没话题' }, {}]) {
    for (const mother of wenshuMothers) assert.equal(matchesMother(card, mother.id), false)
  }
})
