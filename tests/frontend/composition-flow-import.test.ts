import assert from 'node:assert/strict'
import test from 'node:test'
import {
  applyFlowAdopt,
  applyFlowImport,
  createFlowDoc,
  emptyFlowPara,
  flowModeConversionIssue,
  FLOW_PARA_MAX,
  FLOW_PARA_TEXT_MAX,
  FLOW_SLOT_TEXT_MAX,
  flowAssemble,
  flowParaBody,
  flowStepReady,
  flowTransitionBlockers,
  normalizeFlowDoc,
  paraModeConversionIssue,
  setParaMode,
  splitArticleParagraphs,
  splitFlowImportItem,
  TRANSITION_SLOTS,
  type FlowImportItem,
} from '../../src/views/chinese/compositionFlow.js'
import type { WenshuFlowPara } from '../../src/views/chinese/wenshuTypes.js'
import { SLOTS } from '../../src/views/chinese/wenshuEngine.js'

function item(id: string, text: string, dest: FlowImportItem['dest'] = 'body', mode: FlowImportItem['mode'] = 'text'): FlowImportItem {
  return { id, text, dest, mode }
}

const emptyBody = { intro: '', paras: [] as WenshuFlowPara[], outro: '' }

test('splitArticleParagraphs 处理中文缩进与手动分段', () => {
  const indented = splitArticleParagraphs('　　第一段。　　\n　　第二段。')
  assert.deepEqual(indented, ['第一段。', '第二段。'])

  const spaced = splitArticleParagraphs('    第一段。\n    第二段。')
  assert.deepEqual(spaced, ['第一段。', '第二段。'])

  const wrapped = splitArticleParagraphs('第一行没有缩进\n第二行接着写。')
  assert.deepEqual(wrapped, ['第一行没有缩进\n第二行接着写。'])

  const blankSplit = splitArticleParagraphs('甲\n\n乙\n\n丙')
  assert.deepEqual(blankSplit, ['甲', '乙', '丙'])

  const fullWidthBlank = splitArticleParagraphs('甲\n　　\n乙')
  assert.deepEqual(fullWidthBlank, ['甲', '乙'])

  const manual = splitArticleParagraphs('甲\n——————\n乙\n======\n丙\n※※\n丁')
  assert.deepEqual(manual, ['甲', '乙', '丙', '丁'])

  const trimmed = splitArticleParagraphs('　　甲段内容　　')
  assert.deepEqual(trimmed, ['甲段内容'])

  const multiline = splitArticleParagraphs('　　缩进开头的一段\n后面没缩进的接行。')
  assert.deepEqual(multiline, ['缩进开头的一段\n后面没缩进的接行。'])

  assert.deepEqual(splitArticleParagraphs('   \n　　\n'), [])
  assert.deepEqual(splitArticleParagraphs(''), [])
})

test('applyFlowImport 分别导入开头/主体/结尾并保留全文', () => {
  const result = applyFlowImport(emptyBody, [
    item('a', '　　开头一句。', 'intro'),
    item('b', '主体整段。'),
    item('c', '观点。事例。分析。', 'body', 'slots'),
    item('d', '从上文转到下文。', 'body', 'transition'),
    item('e', '结尾一句。', 'outro'),
  ])
  assert.equal(result.ok, true)
  assert.ok(result.body)
  assert.equal(result.body.intro, '开头一句。')
  assert.equal(result.body.outro, '结尾一句。')
  assert.equal(result.body.paras.length, 3)
  assert.deepEqual(result.paraIds, ['p1', 'p2', 'p3'])
  assert.equal(result.body.paras[0]!.mode, 'text')
  assert.equal(result.body.paras[0]!.text, '主体整段。')
  assert.equal(result.body.paras[1]!.mode, 'slots')
  assert.equal(result.body.paras[1]!.slots['观点句'], '观点。')
  assert.equal(result.body.paras[2]!.mode, 'transition')
  assert.equal(result.body.paras[2]!.slots['过渡句'], '从上文转到下文。')
  assert.deepEqual(Object.keys(result.body.paras[2]!.slots), [...TRANSITION_SLOTS])
  const assembled = flowAssemble(result.body)
  for (const chunk of ['开头一句。', '主体整段。', '观点。', '从上文转到下文。', '结尾一句。']) {
    assert.ok(assembled.includes(chunk), `丢内容：${chunk}`)
  }
})

test('applyFlowImport 不静默覆盖、不静默丢段', () => {
  const base = { intro: '已有开头', paras: [emptyFlowPara('p1')], outro: '已有结尾' }
  base.paras[0]!.text = '已有主体'

  const introHit = applyFlowImport(base, [item('a', '新开头', 'intro'), item('b', '新结尾', 'outro')])
  assert.equal(introHit.ok, false)
  assert.equal(introHit.code, 'intro_occupied')

  const introOver = applyFlowImport(base, [item('a', '新开头', 'intro'), item('b', '新结尾', 'outro')], { overwriteIntro: true })
  assert.equal(introOver.ok, false)
  assert.equal(introOver.code, 'outro_occupied')

  const both = applyFlowImport(base, [item('a', '新开头', 'intro'), item('b', '新结尾', 'outro')], { overwriteIntro: true, overwriteOutro: true })
  assert.equal(both.ok, true)
  assert.equal(both.body?.intro, '新开头')
  assert.equal(both.body?.outro, '新结尾')
  assert.equal(both.body?.paras[0]!.text, '已有主体')

  const dupIntro = applyFlowImport(emptyBody, [item('a', '开头一', 'intro'), item('b', '开头二', 'intro')])
  assert.equal(dupIntro.ok, false)
  assert.equal(dupIntro.code, 'intro_duplicate')

  const dupOutro = applyFlowImport(emptyBody, [item('a', '结尾一', 'outro'), item('b', '结尾二', 'outro')])
  assert.equal(dupOutro.ok, false)
  assert.equal(dupOutro.code, 'outro_duplicate')

  let full = emptyBody
  for (let i = 0; i < FLOW_PARA_MAX - 1; i++) {
    const para = emptyFlowPara(`p${i + 1}`)
    para.text = `旧${i + 1}`
    full = { ...full, paras: [...full.paras, para] }
  }
  const overflow = applyFlowImport(full, [item('a', '新一段'), item('b', '新二段')])
  assert.equal(overflow.ok, false)
  assert.equal(overflow.code, 'para_overflow')
  assert.ok((overflow.reason ?? '').includes('13'))

  const tooLong = applyFlowImport(emptyBody, [item('a', 'x'.repeat(FLOW_PARA_TEXT_MAX + 1))])
  assert.equal(tooLong.ok, false)
  assert.equal(tooLong.code, 'text_too_long')

  assert.equal(applyFlowImport(emptyBody, [item('a', '   ')]).code, 'empty')
})

test('过渡模板：过渡句是正文，上下论点是元数据', () => {
  const para = emptyFlowPara('p1', 'transition')
  assert.deepEqual(Object.keys(para.slots), [...TRANSITION_SLOTS])
  para.slots['上文论点'] = '上文观点。'
  para.slots['下文论点'] = '下文观点。'
  para.slots['过渡句'] = '承上启下的一句。'
  assert.equal(flowParaBody(para), '承上启下的一句。')
  assert.equal(flowAssemble({ intro: '', paras: [para], outro: '' }), '承上启下的一句。')
})

test('setParaMode 三种写法互切都保稿', () => {
  const textPara: WenshuFlowPara = { id: 'p1', mode: 'text', text: '过渡句内容。', slots: {} }
  const transition = setParaMode(textPara, 'transition')
  assert.equal(transition.mode, 'transition')
  assert.equal(transition.slots['过渡句'], '过渡句内容。')
  assert.equal(transition.text, '过渡句内容。')

  const slotted = setParaMode(transition, 'slots')
  assert.equal(slotted.mode, 'slots')
  assert.equal(slotted.slots['观点句'], '过渡句内容。')
  assert.equal(slotted.slots['过渡句'], '过渡句内容。')

  const back = setParaMode(slotted, 'transition')
  assert.equal(back.slots['观点句'], '过渡句内容。')
  assert.equal(flowParaBody(back), '过渡句内容。')

  const metaPara = emptyFlowPara('p2', 'transition')
  metaPara.slots['上文论点'] = '上文。'
  metaPara.slots['下文论点'] = '下文。'
  metaPara.slots['过渡句'] = '过渡。'
  const toText = setParaMode(metaPara, 'text')
  assert.equal(toText.text, '过渡。')
  assert.equal(toText.slots['上文论点'], '上文。')
  const again = setParaMode(toText, 'transition')
  assert.equal(again.slots['过渡句'], '过渡。')
  assert.equal(again.slots['下文论点'], '下文。')
})

test('normalizeFlowDoc 兼容旧稿并保住过渡元数据', () => {
  const oldDoc = normalizeFlowDoc({
    questionId: 'q1',
    paras: [
      { id: 'p1', mode: 'slots', text: '整段旧稿', slots: { 观点句: '旧观点。', 过渡句: '旧过渡。', 非法: '丢' } },
      { id: 'p2', mode: 'bogus', text: '普通段', slots: {} },
      { id: 'p3', mode: 'transition', text: '', slots: { 上文论点: '上。', 下文论点: '下。', 过渡句: '渡。', 观点句: '六格草稿。' } },
    ],
  })
  assert.equal(oldDoc.paras[0]!.mode, 'slots')
  assert.equal(oldDoc.paras[0]!.slots['观点句'], '旧观点。')
  assert.equal(oldDoc.paras[0]!.slots['过渡句'], '旧过渡。')
  assert.equal(oldDoc.paras[0]!.text, '整段旧稿')
  assert.equal(oldDoc.paras[1]!.mode, 'text')
  assert.equal(oldDoc.paras[2]!.mode, 'transition')
  assert.equal(oldDoc.paras[2]!.slots['上文论点'], '上。')
  assert.equal(oldDoc.paras[2]!.slots['下文论点'], '下。')
  assert.equal(flowParaBody(oldDoc.paras[2]!), '渡。')
  assert.equal(oldDoc.paras[2]!.slots['观点句'], '六格草稿。')

  const legacy = normalizeFlowDoc({ paras: [{ id: 'p1', text: '旧纯文本' }] })
  assert.equal(legacy.paras[0]!.mode, 'text')
  assert.deepEqual(Object.keys(legacy.paras[0]!.slots), [...SLOTS])
})

test('过渡句必填：写作完成与点评入口都被挡', () => {
  const broken = emptyFlowPara('p1', 'transition')
  broken.slots['上文论点'] = '上文。'
  broken.slots['下文论点'] = '下文。'
  const doc = { ...createFlowDoc('q1'), topicText: '题面', paras: [broken] }
  assert.deepEqual(flowTransitionBlockers(doc), [1])
  assert.equal(flowStepReady(doc).write, false)

  broken.slots['过渡句'] = 'x'.repeat(40)
  const fixed = { ...doc, paras: [broken] }
  assert.deepEqual(flowTransitionBlockers(fixed), [])
  assert.equal(flowStepReady(fixed).write, true)

  const placeholder = emptyFlowPara('p2', 'transition')
  assert.deepEqual(flowTransitionBlockers({ ...emptyBody, paras: [placeholder] }), [1])
  assert.deepEqual(flowTransitionBlockers({ ...emptyBody, paras: [emptyFlowPara('p3', 'text')] }), [])
})

test('模式转换按容量拒绝，绝不静默截断', () => {
  const longTransition = '过'.repeat(FLOW_SLOT_TEXT_MAX + 500)
  const hit = applyFlowImport(emptyBody, [item('a', longTransition, 'body', 'transition')])
  assert.equal(hit.ok, false)
  assert.equal(hit.code, 'mode_capacity')
  assert.ok((hit.reason ?? '').includes('过渡句'))
  assert.equal(hit.body, undefined)

  const giantSentence = 'x'.repeat(FLOW_SLOT_TEXT_MAX + 100) + '。第二句。'
  const slotHit = applyFlowImport(emptyBody, [item('a', giantSentence, 'body', 'slots')])
  assert.equal(slotHit.ok, false)
  assert.equal(slotHit.code, 'mode_capacity')

  const okTransition = applyFlowImport(emptyBody, [item('a', '过'.repeat(FLOW_SLOT_TEXT_MAX), 'body', 'transition')])
  assert.equal(okTransition.ok, true)
  assert.equal(okTransition.body?.paras[0]!.text.length, FLOW_SLOT_TEXT_MAX)
  assert.equal(flowParaBody(okTransition.body!.paras[0]!).length, FLOW_SLOT_TEXT_MAX)

  const textPara = { id: 'p1', mode: 'text' as const, text: 'x'.repeat(FLOW_SLOT_TEXT_MAX + 500), slots: {} }
  assert.ok(paraModeConversionIssue(textPara, 'transition'))
  assert.equal(paraModeConversionIssue({ ...textPara, text: 'x'.repeat(FLOW_SLOT_TEXT_MAX - 1) }, 'transition'), null)
  assert.ok(paraModeConversionIssue({ ...textPara, text: giantSentence }, 'slots'))
  assert.equal(paraModeConversionIssue(textPara, 'text'), null)
  assert.equal(flowModeConversionIssue('', 'transition'), null)

  const over = setParaMode({ id: 'p1', mode: 'text', text: longTransition, slots: {} }, 'transition')
  assert.equal(over.slots['过渡句']!.length, FLOW_SLOT_TEXT_MAX + 500)
  assert.equal(over.text.length, FLOW_SLOT_TEXT_MAX + 500)

  const blankFirst = applyFlowImport({ ...emptyBody, paras: Array.from({ length: FLOW_PARA_MAX - 1 }, (_, i) => emptyFlowPara(`p${i + 1}`)) }, [
    item('a', '   '),
    item('b', '有效段'),
  ])
  assert.equal(blankFirst.ok, true)
  assert.equal(blankFirst.paraIds?.length, 1)
})

test('切回整段输入按实际拼装结果把关，已有整段草稿不误伤', () => {
  const slotsPara = emptyFlowPara('p1', 'slots')
  slotsPara.slots['观点句'] = 'x'.repeat(FLOW_SLOT_TEXT_MAX)
  slotsPara.slots['阐释句'] = 'y'.repeat(FLOW_SLOT_TEXT_MAX)
  slotsPara.slots['事例句'] = 'z'.repeat(FLOW_SLOT_TEXT_MAX)
  assert.equal(flowParaBody(slotsPara).length, FLOW_SLOT_TEXT_MAX * 3)
  const issue = paraModeConversionIssue(slotsPara, 'text')
  assert.ok(issue)
  assert.ok(issue!.includes(String(FLOW_SLOT_TEXT_MAX * 3)))
  assert.equal(flowParaBody(slotsPara).length, FLOW_SLOT_TEXT_MAX * 3)

  const small = emptyFlowPara('p2', 'slots')
  small.slots['观点句'] = 'x'.repeat(300)
  assert.equal(paraModeConversionIssue(small, 'text'), null)

  const withTextDraft: WenshuFlowPara = { ...slotsPara, id: 'p3', text: '已有整段草稿。' }
  assert.equal(paraModeConversionIssue(withTextDraft, 'text'), null)

  const slotsDraft: WenshuFlowPara = {
    id: 'p4',
    mode: 'text',
    text: 'x'.repeat(FLOW_PARA_TEXT_MAX - 10),
    slots: Object.fromEntries(SLOTS.map((slot, i) => [slot, i === 0 ? '六格草稿。' : ''])),
  }
  assert.equal(paraModeConversionIssue(slotsDraft, 'slots'), null)

  const emptySlotsTarget: WenshuFlowPara = {
    id: 'p5',
    mode: 'text',
    text: 'x'.repeat(FLOW_SLOT_TEXT_MAX + 100) + '。后面一句。',
    slots: {},
  }
  assert.ok(paraModeConversionIssue(emptySlotsTarget, 'slots'))
})

test('空过渡句整批拒绝：不落正文、一行不丢、原数据不动', () => {
  const rows = [
    item('a', '　　开头。', 'intro'),
    item('b', '主体一段。'),
    item('c', '', 'body', 'transition'),
    item('d', '结尾。', 'outro'),
  ]
  const snapshot = rows.map((x) => ({ ...x }))
  const result = applyFlowImport(emptyBody, rows)
  assert.equal(result.ok, false)
  assert.equal(result.code, 'transition_required')
  assert.ok((result.reason ?? '').includes('第 3 段'))
  assert.ok((result.reason ?? '').includes('过渡句'))
  assert.ok((result.reason ?? '').includes('必填'))
  assert.ok((result.reason ?? '').includes('不能为空'))
  assert.equal(result.body, undefined)
  assert.equal(result.paraIds, undefined)
  assert.deepEqual(rows, snapshot)

  const onlyEmpty = applyFlowImport(emptyBody, [item('a', '　　', 'body', 'transition')])
  assert.equal(onlyEmpty.ok, false)
  assert.equal(onlyEmpty.code, 'transition_required')
  assert.equal(onlyEmpty.itemIndex, 0)

  const secondEmpty = applyFlowImport(emptyBody, [
    item('a', '主体一段。'),
    item('b', '   ', 'body', 'transition'),
  ])
  assert.equal(secondEmpty.ok, false)
  assert.equal(secondEmpty.itemIndex, 1)

  const validMix = applyFlowImport(emptyBody, [
    item('a', ''),
    item('b', '主体一段。'),
    item('c', '过渡句内容。', 'body', 'transition'),
  ])
  assert.equal(validMix.ok, true)
  assert.equal(validMix.paraIds?.length, 2)
  assert.equal(validMix.body?.paras[1]!.slots['过渡句'], '过渡句内容。')
})

test('六格转换往返不截断，拆分保留写法', () => {
  const sentences = Array.from({ length: 5 }, (_, i) => `${i}字`.repeat(400) + '。')
  const text = sentences.join('')
  assert.ok(text.length > FLOW_SLOT_TEXT_MAX)
  assert.equal(paraModeConversionIssue({ id: 'p1', mode: 'text', text, slots: {} }, 'slots'), null)
  const slotted = setParaMode({ id: 'p1', mode: 'text', text, slots: {} }, 'slots')
  assert.equal(slotted.slots['观点句'], sentences[0])
  assert.equal(slotted.slots['辩证句'], sentences[4])
  assert.equal(flowParaBody(slotted), text)
  assert.equal(setParaMode({ ...slotted, text: '' }, 'text').text, text)

  const source: FlowImportItem = { id: 'i1', text: '前半段。后半段。', dest: 'body', mode: 'transition' }
  const parts = splitFlowImportItem(source, 5)
  assert.equal(parts.length, 2)
  assert.equal(parts[0]!.mode, 'transition')
  assert.equal(parts[1]!.mode, 'transition')
  assert.equal(parts[0]!.dest, 'body')
  assert.equal(parts.map((p) => p.text).join(''), source.text)
  assert.notEqual(parts[0]!.id, parts[1]!.id)
  assert.equal(splitFlowImportItem(source, 0).length, 1)
  assert.equal(splitFlowImportItem(source, source.text.length).length, 1)
  assert.equal(splitFlowImportItem({ ...source, text: '　前。　' }, 3).length, 1)
})

test('applyFlowAdopt 按目标段落采纳，可退回', () => {
  const p1 = emptyFlowPara('p1', 'slots')
  p1.slots['观点句'] = '六格草稿。'
  p1.text = '旧整段。'
  const p2 = emptyFlowPara('p2')
  p2.text = '第二段旧。'
  const base = { intro: '开头', paras: [p1, p2], outro: '结尾' }

  const single = applyFlowAdopt(base, { scope: 'single', paraIds: ['p1'], text: '　　新的第一段。' })
  assert.equal(single.ok, true)
  assert.equal(single.body?.paras[0]!.text, '新的第一段。')
  assert.equal(single.body?.paras[0]!.slots['观点句'], '六格草稿。')
  assert.equal(single.body?.paras[1]!.text, '第二段旧。')
  assert.equal(single.body?.intro, '开头')
  assert.equal(single.body?.outro, '结尾')

  const joined = applyFlowAdopt(base, { scope: 'single', paraIds: ['p1'], text: '上半句。\n\n下半句。' })
  assert.equal(joined.body?.paras[0]!.text, '上半句。\n下半句。')

  const missing = applyFlowAdopt(base, { scope: 'single', paraIds: ['p9'], text: '新段。' })
  assert.equal(missing.ok, false)
  assert.equal(missing.code, 'para_missing')

  const mismatch = applyFlowAdopt(base, { scope: 'multi', paraIds: ['p1', 'p2'], text: '只有一段。' })
  assert.equal(mismatch.ok, false)
  assert.equal(mismatch.code, 'para_count_mismatch')
  assert.equal(mismatch.body, undefined)

  const multi = applyFlowAdopt(base, { scope: 'multi', paraIds: ['p2', 'p1'], text: '第一候选。\n\n第二候选。' })
  assert.equal(multi.ok, true)
  assert.equal(multi.body?.paras[0]!.text, '第二候选。')
  assert.equal(multi.body?.paras[1]!.text, '第一候选。')

  const full = applyFlowAdopt(base, { scope: 'full', paraIds: [], text: '新开头\n\n主体一\n\n主体二\n\n新结尾' })
  assert.equal(full.ok, true)
  assert.equal(full.body?.intro, '新开头')
  assert.equal(full.body?.outro, '新结尾')
  assert.deepEqual(full.body?.paras.map((p) => p.text), ['主体一', '主体二'])
  assert.deepEqual(full.body?.paras.map((p) => p.id), ['p1', 'p2'])

  const huge = applyFlowAdopt(base, {
    scope: 'full',
    paraIds: [],
    text: Array.from({ length: FLOW_PARA_MAX + 3 }, (_, i) => `第${i + 1}段`).join('\n\n'),
  })
  assert.equal(huge.ok, false)
  assert.equal(huge.code, 'para_overflow')

  assert.equal(applyFlowAdopt(base, { scope: 'single', paraIds: ['p1'], text: '   ' }).code, 'empty')
})
