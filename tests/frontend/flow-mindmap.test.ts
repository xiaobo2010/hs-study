import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildFlowMindmapSource,
  COMPACT_MAX_LINES,
  COMPACT_WRAP_WIDTH,
  estMapBox,
  fitMapScale,
  FULL_MAX_LINES,
  FULL_WRAP_WIDTH,
  mapEdges,
  mapEntries,
  MAP_MAX_ZOOM,
  MAP_MIN_ZOOM,
  mapStats,
  mapStructureKey,
  planMapLayout,
} from '../../src/views/chinese/flowMindmap.js'
import { addChild, createDoc, flattenText, isSafeMindmapSource, type MindmapDoc } from '../../src/views/chinese/outlineMindmap.js'

function smallDoc(): MindmapDoc {
  let doc = createDoc({ thesis: '中心论点' })
  const a = addChild(doc, doc.root.id, '分论点一内容')
  assert.ok(a)
  doc = a.doc
  const b = addChild(doc, doc.root.id, '分论点二内容')
  assert.ok(b)
  return b.doc
}

function longDoc(branches = 6): MindmapDoc {
  let doc = createDoc({ thesis: '中心论点' })
  for (let i = 0; i < branches; i++) {
    const branch = addChild(doc, doc.root.id, `分论点一`.repeat(5))
    assert.ok(branch)
    doc = branch.doc
    for (let j = 0; j < 2; j++) {
      const leaf = addChild(doc, branch.node.id, `子节点内容`.repeat(4))
      assert.ok(leaf)
      doc = leaf.doc
    }
  }
  return doc
}

test('mapStats 数节点、分支、层级', () => {
  const stats = mapStats(smallDoc())
  assert.equal(stats.nodes, 3)
  assert.equal(stats.branches, 2)
  assert.equal(stats.depth, 1)
  assert.equal(stats.widestLevel, 2)
  assert.ok(stats.chars > 0)
})

test('planMapLayout 小纲用全图，长纲收紧凑', () => {
  const full = planMapLayout(smallDoc(), 1080, 560)
  assert.equal(full.compact, false)
  assert.equal(full.wrapWidth, FULL_WRAP_WIDTH)
  assert.equal(full.maxLines, FULL_MAX_LINES)

  const compact = planMapLayout(longDoc(), 1080, 560)
  assert.equal(compact.compact, true)
  assert.equal(compact.wrapWidth, COMPACT_WRAP_WIDTH)
  assert.equal(compact.maxLines, COMPACT_MAX_LINES)
})

test('planMapLayout 按容器比例选方向：宽扁用 TB，瘦高用 LR', () => {
  assert.equal(planMapLayout(longDoc(), 2000, 200).direction, 'TB')
  assert.equal(planMapLayout(longDoc(), 400, 1200).direction, 'LR')
})

test('estMapBox 两种方向换算宽高', () => {
  const doc = longDoc()
  const lr = estMapBox(doc, { compact: true, direction: 'LR', wrapWidth: COMPACT_WRAP_WIDTH, maxLines: COMPACT_MAX_LINES })
  const tb = estMapBox(doc, { compact: true, direction: 'TB', wrapWidth: COMPACT_WRAP_WIDTH, maxLines: COMPACT_MAX_LINES })
  assert.ok(lr.h > tb.h)
  assert.ok(tb.w > lr.w)
})

test('mapEntries / mapEdges：紧凑模式并入子节点', () => {
  const doc = longDoc(2)
  const full = { compact: false, direction: 'LR' as const, wrapWidth: FULL_WRAP_WIDTH, maxLines: FULL_MAX_LINES }
  const compact = { compact: true, direction: 'LR' as const, wrapWidth: COMPACT_WRAP_WIDTH, maxLines: COMPACT_MAX_LINES }
  assert.equal(mapEntries(doc, full).length, 1 + 2 + 4)
  assert.equal(mapEdges(doc, full).length, 2 + 4)

  const entries = mapEntries(doc, compact)
  assert.equal(entries.length, 3)
  assert.equal(entries[0]!.text, '中心论点')
  assert.equal(entries[1]!.text, flattenText(doc.root.children[0]!))
  assert.ok(entries[1]!.text.includes('子节点内容'))
  assert.deepEqual(mapEdges(doc, compact), [
    { from: 'n0', to: 'n1' },
    { from: 'n0', to: 'n4' },
  ])
})

test('buildFlowMindmapSource 产物通过安全校验', () => {
  const doc = longDoc()
  const tones = { n0: 'good', n1: 'warn' } as const
  for (const plan of planMapLayoutSet(doc)) {
    const source = buildFlowMindmapSource(doc, tones as never, plan)
    assert.ok(source.startsWith(`flowchart ${plan.direction}`))
    assert.equal(isSafeMindmapSource(source), true, `plan ${JSON.stringify(plan)} 未通过安全校验`)
    assert.ok(source.includes('classDef a-good'))
    assert.ok(/class n0 a-good/.test(source))
    assert.ok(/class n1 a-warn/.test(source))
  }
})

test('buildFlowMindmapSource 小纲走全图语法', () => {
  const source = buildFlowMindmapSource(smallDoc())
  assert.ok(source.startsWith('flowchart '))
  assert.equal(isSafeMindmapSource(source), true)
  assert.ok(source.includes('n0["'))
  assert.ok(source.includes('n0 --> n1'))
})

test('buildFlowMindmapSource 拒绝不安全编号', () => {
  const doc = smallDoc()
  doc.root.children[0]!.id = 'bad id'
  assert.throws(() => buildFlowMindmapSource(doc), /不安全/)
})

test('fitMapScale 按宽高取小并夹紧', () => {
  assert.equal(fitMapScale(1000, 500, 1000, 500), 1)
  assert.equal(fitMapScale(2000, 500, 1000, 500), 0.5)
  assert.equal(fitMapScale(1000, 2000, 1000, 500), 0.25)
  assert.equal(fitMapScale(100, 50, 1000, 500), MAP_MAX_ZOOM)
  assert.equal(fitMapScale(100000, 50, 500, 500), MAP_MIN_ZOOM)
  assert.equal(fitMapScale(0, 500, 1000, 500), 1)
  assert.equal(fitMapScale(1000, 500, -1, 500), 1)
})

test('mapStructureKey 随结构变化', () => {
  const doc = smallDoc()
  const plan = planMapLayout(doc)
  const key = mapStructureKey(doc, plan)
  assert.equal(mapStructureKey({ ...doc }, plan), key)
  const grown = addChild(doc, doc.root.id, '新分支')
  assert.ok(grown)
  assert.notEqual(mapStructureKey(grown.doc, plan), key)
})

function planMapLayoutSet(doc: MindmapDoc) {
  return [
    { compact: false, direction: 'LR' as const, wrapWidth: FULL_WRAP_WIDTH, maxLines: FULL_MAX_LINES },
    { compact: false, direction: 'TB' as const, wrapWidth: FULL_WRAP_WIDTH, maxLines: FULL_MAX_LINES },
    { compact: true, direction: 'LR' as const, wrapWidth: COMPACT_WRAP_WIDTH, maxLines: COMPACT_MAX_LINES },
    { compact: true, direction: 'TB' as const, wrapWidth: COMPACT_WRAP_WIDTH, maxLines: COMPACT_MAX_LINES },
  ]
}
