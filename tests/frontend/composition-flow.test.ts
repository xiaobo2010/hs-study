import assert from 'node:assert/strict'
import test from 'node:test'
import {
  addFlowPara,
  adoptLegacyFlowDoc,
  createFlowDoc,
  emptyFlowPara,
  FLOW_CLAIM_MAX,
  FLOW_DOC_KEYS_MAX,
  FLOW_PARA_MAX,
  FLOW_PARA_TEXT_MAX,
  FLOW_STEPS,
  FLOW_TITLE_MAX,
  flowArchivePayload,
  flowAssemble,
  flowFullText,
  flowParaBody,
  flowParasFromText,
  flowSlotsText,
  flowStepReady,
  flowReviewContentKey,
  flowWordCount,
  isFlowStep,
  mergeFlowDoc,
  mergeFlowDocs,
  nextParaId,
  normalizeFlowDoc,
  normalizeFlowDocs,
  adoptLegacyFlowDoc as adopt,
  removeFlowPara,
  replaceFlowPara,
  restoreFlowFromSaved,
  setParaMode,
} from '../../src/views/chinese/compositionFlow.js'
import { addChild, createDoc, MINDMAP_MAX_NODES, type MindmapDoc } from '../../src/views/chinese/outlineMindmap.js'
import type { WenshuFlowDoc, WenshuFlowPara } from '../../src/views/chinese/wenshuTypes.js'

function treeDoc(): MindmapDoc {
  let doc = createDoc({ thesis: '中心论点' })
  const a = addChild(doc, doc.root.id, '分论点一')
  assert.ok(a)
  doc = a.doc
  const b = addChild(doc, doc.root.id, '分论点二')
  assert.ok(b)
  return b.doc
}

test('isFlowStep 认五个步骤，全文预览在点评前', () => {
  assert.deepEqual([...FLOW_STEPS], ['topic', 'outline', 'write', 'fulltext', 'review'])
  assert.equal(isFlowStep('topic'), true)
  assert.equal(isFlowStep('outline'), true)
  assert.equal(isFlowStep('write'), true)
  assert.equal(isFlowStep('fulltext'), true)
  assert.equal(isFlowStep('review'), true)
  assert.equal(isFlowStep('nope'), false)
  assert.equal(isFlowStep(undefined), false)
})

test('normalizeFlowDoc 兜底与字段上限', () => {
  const fallback = normalizeFlowDoc(null, 'q9')
  assert.equal(fallback.questionId, 'q9')
  assert.equal(fallback.paras.length, 0)
  assert.equal(fallback.outline.root.id, 'n0')
  assert.equal(fallback.outlineFeedback, null)

  const paras = Array.from({ length: 20 }, (_, i) => ({
    id: `p${i + 1}`,
    mode: i % 2 ? 'slots' : 'bogus',
    text: 'x'.repeat(FLOW_PARA_TEXT_MAX + 500),
    slots: { 观点句: 'y'.repeat(FLOW_SLOT_OVER), 非法槽位: 'drop-me' },
  }))
  const doc = normalizeFlowDoc({
    questionId: 'q1',
    topicText: 't'.repeat(30000),
    title: '标题'.repeat(200),
    claim: 'c'.repeat(2000),
    outlineDraft: 'd'.repeat(20000),
    outline: { bad: true },
    outlineFeedback: { nope: 1 },
    intro: 'intro',
    paras,
    outro: 'outro',
  })
  assert.equal(doc.paras.length, FLOW_PARA_MAX)
  assert.equal(doc.paras[0]!.mode, 'text')
  assert.equal(doc.paras[1]!.mode, 'slots')
  assert.equal(doc.paras[0]!.text.length, FLOW_PARA_TEXT_MAX)
  assert.equal(doc.title.length, FLOW_TITLE_MAX)
  assert.equal(doc.claim.length, FLOW_CLAIM_MAX)
  assert.ok(doc.outlineDraft.length <= 6000)
  assert.equal(doc.outline.root.children.length, 0)
  assert.equal(doc.outlineFeedback, null)
  assert.deepEqual(Object.keys(doc.paras[1]!.slots), ['观点句', '阐释句', '事例句', '分析句', '辩证句', '总结句'])
})

const FLOW_SLOT_OVER = 4000

test('normalizeFlowDoc 接受合法提纲与点评', () => {
  const outline = treeDoc()
  const feedback = { overall: 'ok', entries: [{ nodeId: 'n0', anchor: 'a', scope: 'thesis', verdict: '亮点', comment: 'c' }] }
  const doc = normalizeFlowDoc({ questionId: 'q1', outline, outlineFeedback: feedback })
  assert.equal(doc.outline.root.children.length, 2)
  assert.equal(doc.outlineFeedback?.entries.length, 1)
})

test('normalizeFlowDocs 限制键数并补 fallback', () => {
  const raw: Record<string, unknown> = {}
  for (let i = 0; i < FLOW_DOC_KEYS_MAX + 50; i++) raw[`q${i}`] = { title: `t${i}` }
  const docs = normalizeFlowDocs(raw)
  assert.equal(Object.keys(docs).length, FLOW_DOC_KEYS_MAX)
  assert.equal(docs.q0!.questionId, 'q0')
})

test('adoptLegacyFlowDoc 承接旧六格稿与立意', () => {
  const doc = adoptLegacyFlowDoc(createFlowDoc('q1'), {
    blocks: { 观点句: '旧观点', 分析句: '旧分析', 无关格: '忽略' },
    claim: '旧立意',
  })
  assert.equal(doc.claim, '旧立意')
  assert.equal(doc.outline.root.text, '旧立意')
  assert.equal(doc.paras.length, 1)
  assert.equal(doc.paras[0]!.mode, 'slots')
  assert.equal(doc.paras[0]!.slots['观点句'], '旧观点')
  assert.equal(doc.paras[0]!.slots['分析句'], '旧分析')

  const kept = adopt({ ...doc, claim: '新立意' }, { blocks: { 观点句: 'x' }, claim: '更旧' })
  assert.equal(kept.claim, '新立意')
  assert.equal(kept.paras.length, 1)
  assert.equal(kept.paras[0]!.slots['观点句'], '旧观点')

  const empty = adoptLegacyFlowDoc(createFlowDoc('q1'), {})
  assert.equal(empty.paras.length, 0)
  assert.equal(empty.claim, '')
  assert.equal(adopt, adoptLegacyFlowDoc)
})

test('setParaMode 两种写法互切都保稿', () => {
  const textPara: WenshuFlowPara = { id: 'p1', mode: 'text', text: '第一句。第二句。第三句。', slots: {} }
  const slotted = setParaMode(textPara, 'slots')
  assert.equal(slotted.mode, 'slots')
  assert.equal(slotted.text, '第一句。第二句。第三句。')
  assert.equal(slotted.slots['观点句'], '第一句。')
  assert.equal(slotted.slots['阐释句'], '第二句。')
  assert.equal(slotted.slots['事例句'], '第三句。')

  const back = setParaMode(slotted, 'text')
  assert.equal(back.mode, 'text')
  assert.equal(back.text, '第一句。第二句。第三句。')

  const slotsPara = emptyFlowPara('p2', 'slots')
  slotsPara.slots['观点句'] = '观点。'
  slotsPara.slots['总结句'] = '收束。'
  const joined = setParaMode(slotsPara, 'text')
  assert.equal(joined.text, '观点。收束。')
  assert.equal(joined.slots['观点句'], '观点。')

  const same = setParaMode(textPara, 'text')
  assert.equal(same, textPara)

  const busySlots: WenshuFlowPara = { id: 'p3', mode: 'text', text: '整段稿。', slots: { 观点句: '已有观点。' } }
  const keptSlots = setParaMode(busySlots, 'slots')
  assert.equal(keptSlots.slots['观点句'], '已有观点。')
  assert.equal(keptSlots.text, '整段稿。')

  const busyText: WenshuFlowPara = { id: 'p4', mode: 'slots', text: '已有整段。', slots: { 观点句: '观点。' } }
  const keptText = setParaMode(busyText, 'text')
  assert.equal(keptText.text, '已有整段。')
  assert.equal(keptText.slots['观点句'], '观点。')
})

test('段落增删与编号', () => {
  assert.equal(nextParaId([]), 'p1')
  assert.equal(nextParaId([emptyFlowPara('p2'), emptyFlowPara('p5')]), 'p6')
  const doc = createFlowDoc('q1')
  const first = addFlowPara(doc)
  assert.ok(first)
  assert.equal(first.para.id, 'p1')
  const second = addFlowPara(first.doc, 'slots')
  assert.ok(second)
  assert.equal(second.para.id, 'p2')
  assert.equal(second.doc.paras.length, 2)
  const removed = removeFlowPara(second.doc, 'p1')
  assert.deepEqual(removed.paras.map((p) => p.id), ['p2'])
  const third = addFlowPara(removed)
  assert.ok(third)
  assert.equal(third.para.id, 'p3')

  const replaced = replaceFlowPara(second.doc, 'p2', { ...second.para, text: '改过' })
  assert.equal(replaced.paras[1]!.text, '改过')
  assert.equal(replaceFlowPara(second.doc, 'zz', second.para), second.doc)

  let full = createFlowDoc('q1')
  for (let i = 0; i < FLOW_PARA_MAX; i++) {
    const added = addFlowPara(full)
    assert.ok(added)
    full = added.doc
  }
  assert.equal(addFlowPara(full), null)
})

test('全文拼装与字数', () => {
  const para: WenshuFlowPara = { id: 'p1', mode: 'slots', text: '', slots: { 观点句: '观点。', 分析句: '分析。' } }
  assert.equal(flowParaBody(para), '观点。分析。')
  assert.equal(flowSlotsText(para.slots), '观点。分析。')
  const doc: WenshuFlowDoc = {
    ...createFlowDoc('q1'),
    title: '题目',
    intro: '开头一段',
    paras: [para],
    outro: '结尾',
  }
  assert.equal(flowFullText(doc), '开头一段\n\n观点。分析。\n\n结尾')
  assert.equal(flowAssemble({ intro: '', paras: [para], outro: '' }), '观点。分析。')
  assert.equal(flowWordCount(doc), '开头一段观点。分析。结尾'.length)
})

test('flowParasFromText 分段承接不静默截断', () => {
  const normal = flowParasFromText('一\n\n二\n\n三')
  assert.equal(normal.rejected, false)
  assert.equal(normal.merged, false)
  assert.deepEqual(normal.paras.map((p) => p.text), ['一', '二', '三'])

  const single = flowParasFromText('只有一段')
  assert.deepEqual(single.paras.map((p) => p.text), ['只有一段'])

  const many = flowParasFromText(Array.from({ length: 15 }, (_, i) => `第${i + 1}段`).join('\n\n'))
  assert.equal(many.paras.length, FLOW_PARA_MAX)
  assert.equal(many.merged, true)
  assert.equal(many.rejected, false)
  assert.equal(many.paras[10]!.text, '第11段')
  assert.equal(many.paras[11]!.text, '第12段\n第13段\n第14段\n第15段')

  const huge = flowParasFromText('x'.repeat(FLOW_PARA_TEXT_MAX + 1))
  assert.equal(huge.rejected, true)
  assert.equal(huge.paras.length, 0)

  assert.deepEqual(flowParasFromText('   ').paras, [])
})

test('flowStepReady 标记可走的步骤', () => {
  const doc = createFlowDoc('q1')
  assert.deepEqual(flowStepReady(doc), { topic: false, outline: false, write: false, fulltext: false, review: false })
  const readyDoc: WenshuFlowDoc = {
    ...doc,
    topicText: '题面',
    claim: '立意',
    paras: [{ id: 'p1', mode: 'text', text: 'x'.repeat(40), slots: {} }],
  }
  const ready = flowStepReady(readyDoc)
  assert.equal(ready.topic, true)
  assert.equal(ready.outline, true)
  assert.equal(ready.write, true)
  assert.equal(ready.fulltext, true)
  assert.equal(ready.review, false)
})

test('mergeFlowDoc 非空本地优先，空则回落', () => {
  const base = normalizeFlowDoc({ questionId: 'q1', topicText: '题面A', title: '旧标题', paras: [{ id: 'p1', mode: 'text', text: '旧段' }] })
  const extra = normalizeFlowDoc({ questionId: 'q1', title: '新标题', outline: treeDoc() })
  const merged = mergeFlowDoc(base, extra)
  assert.equal(merged.topicText, '题面A')
  assert.equal(merged.title, '新标题')
  assert.equal(merged.paras.length, 1)
  assert.equal(merged.paras[0]!.text, '旧段')
  assert.equal(merged.outline.root.children.length, 2)
  assert.equal(mergeFlowDoc(base, createFlowDoc('q1')).outline.root.children.length, 0)
})

test('mergeFlowDocs 合并两侧键', () => {
  const server = normalizeFlowDocs({ q1: { topicText: 's1' }, q2: { topicText: 's2' } })
  const local = normalizeFlowDocs({ q2: { title: 'l2' }, q3: { title: 'l3' } })
  const merged = mergeFlowDocs(server, local)
  assert.deepEqual(Object.keys(merged).sort(), ['q1', 'q2', 'q3'])
  assert.equal(merged.q2!.topicText, 's2')
  assert.equal(merged.q2!.title, 'l2')
})

type RestoreOk = Extract<NonNullable<ReturnType<typeof restoreFlowFromSaved>>, { status: 'ok' }>

function okOf(result: ReturnType<typeof restoreFlowFromSaved>): RestoreOk {
  if (!result || result.status !== 'ok') assert.fail(`期望 ok，实际 ${JSON.stringify(result)}`)
  return result
}

test('restoreFlowFromSaved 承接旧大纲与流程存档', () => {
  const outline = treeDoc()
  const feedback = { overall: 'ok', entries: [] }
  const fromOutline = okOf(restoreFlowFromSaved({
    kind: 'outline',
    title: '《门内有定守》',
    content: 'x',
    metadata: { tree: outline, draft: '草稿', feedback, topicText: '题面' },
  }, 'q1'))
  assert.equal(fromOutline.bodySynced, false)
  assert.equal(fromOutline.doc.outline.root.children.length, 2)
  assert.equal(fromOutline.doc.outlineDraft, '草稿')
  assert.equal(fromOutline.doc.outlineFeedback?.overall, 'ok')
  assert.equal(fromOutline.doc.topicText, '题面')
  assert.equal(fromOutline.doc.questionId, 'q1')
  assert.equal(fromOutline.doc.title, '《门内有定守》')

  const fromContent = okOf(restoreFlowFromSaved({ kind: 'outline', title: 't', content: '中心\n分支一', metadata: {} }))
  assert.equal(fromContent.doc.outline.root.text, '中心')
  assert.equal(fromContent.doc.outline.root.children.length, 1)

  const flow = normalizeFlowDoc({ questionId: 'q7', title: '成稿', paras: [{ id: 'p1', mode: 'text', text: '正文' }] })
  const fromFlow = okOf(restoreFlowFromSaved({ kind: 'paragraph', title: '全文习作', content: '正文', metadata: { flow } }, 'q7'))
  assert.equal(fromFlow.bodySynced, false)
  assert.equal(fromFlow.doc.title, '成稿')
  assert.equal(fromFlow.doc.paras[0]!.text, '正文')

  const outlineOnly = restoreFlowFromSaved({
    kind: 'paragraph',
    title: 't',
    content: '',
    metadata: { flow: normalizeFlowDoc({ questionId: 'q1', outline: treeDoc() }) },
  }, 'q1')
  assert.ok(outlineOnly && outlineOnly.status === 'ok')

  assert.equal(restoreFlowFromSaved({ kind: 'paragraph', title: 'x', content: 'y', metadata: {} }), null)
})

test('restoreFlowFromSaved 正文不一致时以 saved.content 权威承接', () => {
  const flow = normalizeFlowDoc({
    questionId: 'q8',
    title: '标题',
    claim: '立意',
    topicText: '题面',
    intro: '旧开头',
    paras: [{ id: 'p1', mode: 'text', text: '旧正文' }],
    outro: '旧结尾',
  })
  const outcome = okOf(restoreFlowFromSaved({
    kind: 'paragraph',
    title: '全文习作 · 标题',
    content: '新开头\n\n新正文一\n\n新正文二\n\n新结尾',
    metadata: { flow, topicText: '题面' },
  }, 'q8'))
  assert.equal(outcome.bodySynced, true)
  assert.equal(outcome.doc.intro, '新开头')
  assert.deepEqual(outcome.doc.paras.map((p) => p.text), ['新正文一', '新正文二'])
  assert.equal(outcome.doc.outro, '新结尾')
  assert.equal(outcome.doc.title, '标题')
  assert.equal(outcome.doc.claim, '立意')
  assert.equal(outcome.doc.topicText, '题面')

  const single = okOf(restoreFlowFromSaved({
    kind: 'paragraph',
    title: 't',
    content: '只有一段的新正文',
    metadata: { flow },
  }, 'q8'))
  assert.equal(single.bodySynced, true)
  assert.equal(single.doc.intro, '')
  assert.deepEqual(single.doc.paras.map((p) => p.text), ['只有一段的新正文'])
  assert.equal(single.doc.outro, '')

  const two = okOf(restoreFlowFromSaved({
    kind: 'paragraph',
    title: 't',
    content: '开头\n\n主体',
    metadata: { flow },
  }, 'q8'))
  assert.equal(two.bodySynced, true)
  assert.equal(two.doc.intro, '开头')
  assert.deepEqual(two.doc.paras.map((p) => p.text), ['主体'])
  assert.equal(two.doc.outro, '')
})

test('restoreFlowFromSaved 超 12 段正文并段承接、全文不丢', () => {
  const flow = normalizeFlowDoc({ questionId: 'q9', title: '标题', intro: '旧开头', paras: [{ id: 'p1', mode: 'text', text: '旧正文' }], outro: '旧结尾' })
  const chunks = Array.from({ length: 15 }, (_, i) => `第${i + 1}段`)
  const outcome = okOf(restoreFlowFromSaved({ kind: 'paragraph', title: 't', content: chunks.join('\n\n'), metadata: { flow } }, 'q9'))
  assert.equal(outcome.bodySynced, true)
  assert.equal(outcome.doc.paras.length, FLOW_PARA_MAX)
  assert.equal(outcome.doc.intro, '第1段')
  assert.equal(outcome.doc.outro, '第15段')
  assert.equal(outcome.doc.paras[0]!.text, '第2段')
  assert.equal(outcome.doc.paras[10]!.text, '第12段')
  assert.equal(outcome.doc.paras[11]!.text, '第13段\n第14段')
  const assembled = [outcome.doc.intro, ...outcome.doc.paras.map((p) => p.text), outcome.doc.outro].join('\n\n')
  for (const chunk of chunks) assert.ok(assembled.includes(chunk), `丢段：${chunk}`)
})

test('restoreFlowFromSaved 超容量拒收、绝不截断装入', () => {
  const flow = normalizeFlowDoc({ questionId: 'q10', title: 't' })
  const hugeBody = restoreFlowFromSaved({
    kind: 'paragraph',
    title: 't',
    content: `开头\n\n${'x'.repeat(FLOW_PARA_TEXT_MAX + 1)}\n\n结尾`,
    metadata: { flow },
  }, 'q10')
  assert.deepEqual(hugeBody, { status: 'too_long', scope: 'body' })

  const hugeIntro = restoreFlowFromSaved({
    kind: 'paragraph',
    title: 't',
    content: `${'y'.repeat(FLOW_PARA_TEXT_MAX + 1)}\n\n主体`,
    metadata: { flow },
  }, 'q10')
  assert.deepEqual(hugeIntro, { status: 'too_long', scope: 'body' })

  const hugeOutline = restoreFlowFromSaved({
    kind: 'outline',
    title: 't',
    content: Array.from({ length: MINDMAP_MAX_NODES + 1 }, (_, i) => `分支${i}`).join('\n'),
    metadata: {},
  }, 'q10')
  assert.deepEqual(hugeOutline, { status: 'too_long', scope: 'outline' })
})

test('flowReviewContentKey 把题面纳入评析/归档快照', () => {
  const base: WenshuFlowDoc = {
    ...createFlowDoc('q1'),
    topicText: '原题面',
    title: '题目',
    intro: '开头',
  }
  const key = flowReviewContentKey(base)
  assert.equal(flowReviewContentKey({ ...base }), key)
  assert.equal(flowReviewContentKey({ ...base, topicText: '原题面  ' }), key)
  assert.notEqual(flowReviewContentKey({ ...base, topicText: '改过的题面' }), key)
  assert.notEqual(flowReviewContentKey({ ...base, title: '换标题' }), key)
  assert.notEqual(flowReviewContentKey({ ...base, intro: '换开头' }), key)
  assert.notEqual(flowReviewContentKey({ ...base, questionId: 'q2' }), key)
})

test('flowArchivePayload 归档载荷', () => {
  const doc: WenshuFlowDoc = { ...createFlowDoc('q3'), topicText: '归档题面', intro: '开头', outro: '结尾' }
  const payload = flowArchivePayload(doc)
  assert.equal(payload.title, '未命名习作')
  assert.equal(payload.content, '开头\n\n结尾')
  assert.equal(payload.metadata.sourceType, 'question')
  assert.equal(payload.metadata.sourceId, 'q3')
  assert.equal(payload.metadata.topicText, '归档题面')
  const custom = flowArchivePayload({ ...createFlowDoc(''), intro: 'x' })
  assert.equal(custom.metadata.sourceType, 'custom')
})
