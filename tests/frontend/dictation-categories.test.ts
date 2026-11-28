import assert from 'node:assert/strict'
import test from 'node:test'
import {
  EXTENSION_VOLUME,
  FALLBACK_VOLUME,
  catalogVolumes,
  demoCategoryOfSource,
  demoDictationCatalog,
  filterCatalogEntries,
  genreClassLabel,
  groupCatalogEntries,
  hasCompositeEntry,
  lessonGroupLabel,
  namedCatalogPieces,
  placementLabel,
  volumeRank,
  type DictationCatalogEntry,
  type DictationGenreClass,
} from '../../src/lib/dictationCategories'

const entry = (
  piece: string,
  volume: string,
  unit: string,
  lesson: string,
  genreClass: DictationGenreClass,
  author = '',
): DictationCatalogEntry => ({ piece, author, volume, module: volume, unit, lesson, genreClass })

test('体裁标签为古文 / 古诗词 / 综合篇目', () => {
  assert.equal(genreClassLabel('prose'), '古文')
  assert.equal(genreClassLabel('poetry'), '古诗词')
  assert.equal(genreClassLabel('composite'), '综合篇目')
})

test('册次排序：五册按教材顺序，拓展随后，综合最后', () => {
  const volumes = ['综合', EXTENSION_VOLUME, '选择性必修中册', '必修上册', '未知来源']
  const sorted = [...volumes].sort((a, b) => volumeRank(a) - volumeRank(b))
  assert.deepEqual(sorted, ['必修上册', '选择性必修中册', EXTENSION_VOLUME, '未知来源', FALLBACK_VOLUME])
})

test('册次 / 单元 / 课次标签，诵读与拓展省略空段', () => {
  assert.equal(placementLabel({ volume: '必修上册', unit: '第6单元', lesson: '第10课' }), '必修上册 · 第6单元 · 第10课')
  assert.equal(placementLabel({ volume: '必修上册', unit: '古诗词诵读', lesson: '' }), '必修上册 · 古诗词诵读')
  assert.equal(placementLabel({ volume: EXTENSION_VOLUME, unit: '', lesson: '' }), EXTENSION_VOLUME)
  assert.equal(placementLabel({}), '')
  assert.equal(lessonGroupLabel({ unit: '第3单元', lesson: '第7课' }), '第3单元 · 第7课')
  assert.equal(lessonGroupLabel({ unit: '古诗词诵读', lesson: '' }), '古诗词诵读')
})

test('目录分组按册次与课次归组，组内保持册内篇序', () => {
  const entries = [
    entry('短歌行', '必修上册', '第3单元', '第7课', 'poetry'),
    entry('归园田居（其一）', '必修上册', '第3单元', '第7课', 'poetry'),
    entry('劝学', '必修上册', '第6单元', '第10课', 'prose'),
    entry('虞美人·春花秋月何时了', '必修上册', '古诗词诵读', '', 'poetry'),
    entry('离骚', '选择性必修下册', '第1单元', '第1课', 'poetry'),
  ]
  const groups = groupCatalogEntries(entries)
  assert.deepEqual(groups.map((g) => g.volume), ['必修上册', '选择性必修下册'])
  assert.deepEqual(
    groups[0].lessons.map((l) => lessonGroupLabel(l)),
    ['第3单元 · 第7课', '第6单元 · 第10课', '古诗词诵读'],
  )
  assert.deepEqual(groups[0].lessons[0].entries.map((e) => e.piece), ['短歌行', '归园田居（其一）'])
  assert.deepEqual(groups[0].lessons[2].entries.map((e) => e.piece), ['虞美人·春花秋月何时了'])
  assert.deepEqual(catalogVolumes(entries), ['必修上册', '选择性必修下册'])
})

test('册次 × 体裁双筛选', () => {
  const entries = [
    entry('短歌行', '必修上册', '第3单元', '第7课', 'poetry'),
    entry('劝学', '必修上册', '第6单元', '第10课', 'prose'),
    entry('将进酒', '选择性必修上册', '古诗词诵读', '', 'poetry'),
    entry('', FALLBACK_VOLUME, '', '', 'composite'),
  ]
  assert.deepEqual(
    filterCatalogEntries(entries, { volume: '必修上册', genre: 'poetry' }).map((e) => e.piece),
    ['短歌行'],
  )
  assert.deepEqual(
    filterCatalogEntries(entries, { volume: '选择性必修上册', genre: 'poetry' }).map((e) => e.piece),
    ['将进酒'],
  )
  assert.deepEqual(
    filterCatalogEntries(entries, { genre: 'prose' }).map((e) => e.piece),
    ['劝学'],
  )
  assert.equal(filterCatalogEntries(entries, { volume: '必修上册', genre: 'prose' }).length, 1)
  assert.equal(filterCatalogEntries(entries, {}).length, 4)
  assert.deepEqual(namedCatalogPieces(entries).map((e) => e.piece), ['短歌行', '劝学', '将进酒'])
  assert.equal(hasCompositeEntry(entries), true)
})

test('mock 目录与实 API 册次映射一致且诵读排册末', () => {
  const catalog = demoDictationCatalog('context')
  assert.deepEqual(catalog.map((e) => e.piece), ['劝学', '赤壁赋', '虞美人·春花秋月何时了', '离骚'])
  const quanxue = catalog[0]
  assert.deepEqual(
    {
      volume: quanxue.volume,
      module: quanxue.module,
      unit: quanxue.unit,
      lesson: quanxue.lesson,
      genreClass: quanxue.genreClass,
    },
    { volume: '必修上册', module: '必修上册', unit: '第6单元', lesson: '第10课', genreClass: 'prose' },
  )
  const yumeiren = catalog[2]
  assert.deepEqual(
    { volume: yumeiren.volume, unit: yumeiren.unit, lesson: yumeiren.lesson, genreClass: yumeiren.genreClass },
    { volume: '必修上册', unit: '古诗词诵读', lesson: '', genreClass: 'poetry' },
  )
  const lishao = catalog[3]
  assert.equal(lishao.volume, '选择性必修下册')
  assert.deepEqual(
    demoDictationCatalog('word_meaning').map((e) => e.piece),
    ['劝学', '离骚'],
  )
  assert.equal(demoCategoryOfSource('《劝学》荀子')?.piece, '劝学')
  assert.equal(demoCategoryOfSource('《我心归处是敦煌》'), null)
})
