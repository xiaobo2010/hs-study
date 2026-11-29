import assert from 'node:assert/strict'
import test from 'node:test'
import {
  addOutlineItem,
  autofillFlowFromOutline,
  docFromOutlineDraft,
  docFromOutlineSections,
  feedbackForOutline,
  outlineFrameworkInput,
  outlineItems,
  OUTLINE_ITEM_TEXT_MAX,
  removeOutlineItem,
  updateOutlineItemText,
  updateOutlineItemType,
  moveOutlineItem,
} from '../../src/views/chinese/flowOutline.js'
import { addChild, createDoc } from '../../src/views/chinese/outlineMindmap.js'
import { createFlowDoc, emptyFlowPara, FLOW_PARA_MAX } from '../../src/views/chinese/compositionFlow.js'
import type { MindmapDoc } from '../../src/views/chinese/outlineMindmap.js'
import type { WenshuFlowDoc } from '../../src/views/chinese/wenshuTypes.js'

function legacyDoc(): MindmapDoc {
  let doc = createDoc({ thesis: '守界是为了安顿自我' })
  const a = addChild(doc, doc.root.id, '分论点一：先守住时间')
  assert.ok(a)
  doc = a.doc
  const b = addChild(doc, doc.root.id, '总结：守界不是画地为牢')
  assert.ok(b)
  return b.doc
}

test('outlineItems 承接旧提纲：中心论点在前，旧文本不改写', () => {
  const doc = legacyDoc()
  const items = outlineItems(doc)
  assert.equal(items.length, 3)
  assert.equal(items[0]!.type, '中心论点')
  assert.equal(items[0]!.text, '守界是为了安顿自我')
  assert.equal(items[1]!.type, '分论点')
  assert.equal(items[1]!.text, '分论点一：先守住时间')
  assert.equal(items[1]!.marked, false)
  assert.equal(items[2]!.type, '总结')
  assert.equal(items[2]!.text, '总结：守界不是画地为牢')
})

test('新增四类条目；中心论点固定第一条且不覆盖已有内容', () => {
  let doc = createDoc()
  for (const type of ['分论点', '方法论', '总结'] as const) {
    const added = addOutlineItem(doc, type)
    assert.equal(added.changed, true)
    doc = added.doc
  }
  assert.equal(outlineItems(doc).filter((item) => !item.root).length, 3)
  assert.equal(outlineItems(doc)[1]!.type, '分论点')
  assert.equal(outlineItems(doc)[2]!.type, '方法论')
  assert.equal(outlineItems(doc)[3]!.type, '总结')

  const center = addOutlineItem(doc, '中心论点')
  assert.equal(center.changed, false)
  assert.equal(center.id, doc.root.id)
  const wrote = updateOutlineItemText(center.doc, doc.root.id, '中心判断')
  assert.equal(wrote.changed, true)
  doc = wrote.doc
  const blocked = addOutlineItem(doc, '中心论点')
  assert.ok(blocked.error)
  assert.equal(outlineItems(doc)[0]!.text, '中心判断')
})

test('编辑类型标记可往返，旧条目编辑不额外改写正文', () => {
  let doc = legacyDoc()
  const legacyId = doc.root.children[0]!.id
  const edited = updateOutlineItemText(doc, legacyId, '先守住时间，再谈其他')
  assert.equal(edited.changed, true)
  doc = edited.doc
  assert.equal(outlineItems(doc)[1]!.text, '先守住时间，再谈其他')
  assert.equal(doc.root.children[0]!.text, '先守住时间，再谈其他')

  const typed = updateOutlineItemType(doc, legacyId, '方法论')
  assert.equal(typed.changed, true)
  doc = typed.doc
  assert.equal(outlineItems(doc)[1]!.type, '方法论')
  assert.equal(outlineItems(doc)[1]!.text, '先守住时间，再谈其他')
  assert.equal(doc.root.children[0]!.text, '【方法论】先守住时间，再谈其他')

  const textAgain = updateOutlineItemText(doc, legacyId, '用时间边界推进')
  assert.equal(textAgain.changed, true)
  doc = textAgain.doc
  assert.equal(doc.root.children[0]!.text, '【方法论】用时间边界推进')
  assert.equal(outlineItems(doc)[1]!.text, '用时间边界推进')
})

test('上下移动、删除与旧版子节点保留', () => {
  let doc = legacyDoc()
  const nested = addChild(doc, doc.root.children[0]!.id, '旧子节点')
  assert.ok(nested)
  doc = nested.doc
  assert.equal(outlineItems(doc)[1]!.childCount, 1)

  const firstId = doc.root.children[0]!.id
  const secondId = doc.root.children[1]!.id
  const moved = moveOutlineItem(doc, secondId, -1)
  assert.equal(moved.changed, true)
  doc = moved.doc
  assert.deepEqual(doc.root.children.map((child) => child.id), [secondId, firstId])

  const removed = removeOutlineItem(doc, secondId)
  assert.equal(removed.changed, true)
  doc = removed.doc
  assert.deepEqual(doc.root.children.map((child) => child.id), [firstId])
  assert.equal(doc.root.children[0]!.children[0]!.text, '旧子节点')

  const rootCleared = removeOutlineItem(doc, doc.root.id)
  assert.equal(rootCleared.changed, true)
  assert.equal(rootCleared.doc.root.text, '')
  assert.equal(rootCleared.doc.root.children.length, 1)
})

test('草稿整理超限时拒绝替换，不静默截断', () => {
  const tooMany = Array.from({ length: 61 }, (_, i) => `第${i + 1}条`).join('\n')
  const rejected = docFromOutlineDraft(tooMany)
  assert.equal(rejected.changed, false)
  assert.ok(rejected.error)

  const tooLong = `中心\n${'字'.repeat(OUTLINE_ITEM_TEXT_MAX + 1)}`
  const longLine = docFromOutlineDraft(tooLong)
  assert.equal(longLine.changed, false)
  assert.ok(longLine.error)

  const built = docFromOutlineDraft('中心\n分论点一\n总结一', '标题')
  assert.equal(built.changed, true)
  assert.equal(built.doc.root.text, '中心')
  assert.deepEqual(built.doc.root.children.map((node) => node.text), ['分论点一', '总结一'])
  assert.equal(outlineItems(built.doc)[2]!.type, '总结')
})

test('超长条目拒绝写入，不静默截断', () => {
  const doc = legacyDoc()
  const id = doc.root.children[1]!.id
  const tooLong = '字'.repeat(OUTLINE_ITEM_TEXT_MAX + 1)
  const result = updateOutlineItemText(doc, id, tooLong)
  assert.equal(result.changed, false)
  assert.ok(result.error)
  assert.equal(doc.root.children[1]!.text, '总结：守界不是画地为牢')
})

test('写作步自动补空白：保留正文、类型映射、重复调用幂等', () => {
  const tree = legacyDoc()
  const doc: WenshuFlowDoc = {
    ...createFlowDoc('q1'),
    topicText: '题面',
    claim: '',
    intro: '我已有的开头。',
    paras: [{ ...emptyFlowPara('p1'), text: '我已有的主体段。' }],
    outro: '',
    outline: tree,
  }
  const first = autofillFlowFromOutline(doc)
  assert.equal(first.filled, 3)
  assert.equal(first.skipped.length, 0)
  assert.equal(first.doc.claim, '守界是为了安顿自我')
  assert.equal(first.doc.intro, '我已有的开头。')
  assert.equal(first.doc.paras[0]!.text, '我已有的主体段。')
  assert.equal(first.doc.paras[1]!.text, '分论点一：先守住时间')
  assert.equal(first.doc.outro, '总结：守界不是画地为牢')

  const second = autofillFlowFromOutline(first.doc)
  assert.equal(second.filled, 0)
  assert.deepEqual(second.doc.paras.map((para) => para.text), first.doc.paras.map((para) => para.text))
  assert.equal(second.doc.outro, first.doc.outro)
})

test('写作步自动补不覆盖六格/过渡草稿，主体段满时明确跳过', () => {
  const outline = legacyDoc()
  const slots = emptyFlowPara('p1', 'slots')
  slots.slots['观点句'] = '格子里的草稿'
  const body: WenshuFlowDoc = {
    ...createFlowDoc('q1'),
    claim: '已有立意',
    paras: [slots],
    outline,
  }
  const filled = autofillFlowFromOutline(body)
  assert.equal(filled.doc.paras[0]!.mode, 'slots')
  assert.equal(filled.doc.paras[0]!.slots['观点句'], '格子里的草稿')
  assert.equal(filled.doc.paras[1]!.text, '分论点一：先守住时间')
  assert.equal(filled.doc.claim, '已有立意')
  assert.equal(filled.doc.outro, '总结：守界不是画地为牢')

  let full = createFlowDoc('q1')
  for (let i = 0; i < FLOW_PARA_MAX; i++) {
    const para = emptyFlowPara(`p${i + 1}`)
    para.text = `已有段落${i + 1}`
    full = { ...full, paras: [...full.paras, para] }
  }
  full = { ...full, outline }
  const capped = autofillFlowFromOutline(full)
  assert.equal(capped.filled, 2)
  assert.equal(capped.skipped.length, 1)
  assert.equal(capped.doc.paras.length, FLOW_PARA_MAX)
})

test('AI 大纲段落转为条目并保留内容', () => {
  const doc = docFromOutlineSections('标题', [
    { stage: '引论', content: '由现实情境切入，亮出中心论点：守界是为了安顿自我。' },
    { stage: '分论点一 · 是什么', content: '守时间之界。' },
    { stage: '分论点二 · 怎么办', content: '用方法论拆开行动。' },
    { stage: '总结', content: '守界不是画地为牢。' },
  ])
  assert.equal(doc.root.text, '守界是为了安顿自我。')
  const items = outlineItems(doc)
  assert.deepEqual(items.map((item) => item.type), ['中心论点', '分论点', '方法论', '总结'])
  assert.deepEqual(items.map((item) => item.text), ['守界是为了安顿自我。', '守时间之界。', '用方法论拆开行动。', '守界不是画地为牢。'])
  assert.equal(doc.title, '标题')
})

test('框架输入去掉类型标记并带上旧子节点；过期点评进 unmatched', () => {
  let doc = legacyDoc()
  const typed = updateOutlineItemType(doc, doc.root.children[0]!.id, '方法论')
  doc = typed.doc
  const nested = addChild(doc, doc.root.children[0]!.id, '旧子节点')
  assert.ok(nested)
  doc = nested.doc
  const input = outlineFrameworkInput(doc)
  assert.equal(input.thesis, '守界是为了安顿自我')
  assert.equal(input.points[0], '分论点一：先守住时间；旧子节点')

  const feedback = { overall: 'ok', entries: [{ nodeId: doc.root.id, anchor: '旧的锚点', scope: 'thesis' as const, verdict: '亮点', comment: 'c' }] }
  const match = feedbackForOutline(doc, feedback)
  assert.equal(Object.keys(match.matched).length, 0)
  assert.equal(match.unmatched.length, 1)
})
