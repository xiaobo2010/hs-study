import assert from 'node:assert/strict'
import test from 'node:test'
import {
  AI_PROMPT_LIMIT,
  buildLangUpReference,
  buildRecapInstruction,
  buildRecapReference,
  buildReviewInstruction,
  buildRewriteReference,
  composeRecapPrompt,
  composeReviewPrompt,
  extractRevision,
  parseRecapReply,
  planCoachPrompt,
  RECAP_PROMPT_LIMIT,
  shouldPrefillReviewDraft,
  sliceAtBoundary,
  stableReviewKey,
} from '../../src/views/chinese/wenshuAi.js'
import type {
  WenshuDiagnoseResult,
  WenshuLexiconItem,
  WenshuLiteResult,
  WenshuSkeletonResult,
} from '../../src/views/chinese/wenshuTypes.js'

function report(overrides: Partial<WenshuDiagnoseResult> = {}): WenshuDiagnoseResult {
  return {
    words: 180,
    sents: 9,
    avgLen: 20,
    sd: 11,
    rhythm: '长短句交错，节奏合适',
    issues: [
      {
        lv: 'h',
        title: '长句失控 · 2 处',
        detail: '最长一句 68 字，中间没有标点。',
        advice: '在转折词前断句。',
      },
    ],
    hits: { long: ['长句'], oral: [], cliche: [] },
    quotes: 0,
    patterns: ['f01'],
    lenDist: [10, 20, 30],
    theme: [{ key: '成长与自我', score: 2 }],
    ...overrides,
  }
}

function lite(overrides: Partial<WenshuLiteResult> = {}): WenshuLiteResult {
  return {
    text: '整理后的句子。另一句。',
    rows: [],
    notes: ['拆开了 1 处过长句。'],
    stat: { before: 20, after: 16, split: 1, oral: 0, cliche: 0 },
    gaps: ['辩证句'],
    ...overrides,
  }
}

function skel(overrides: Partial<WenshuSkeletonResult> = {}): WenshuSkeletonResult {
  return {
    rows: [
      { slot: '观点句', t: '观点。', filled: true },
      { slot: '阐释句', t: '', filled: false },
    ],
    rest: ['多余句。'],
    gaps: ['阐释句'],
    ...overrides,
  }
}

function lexicon(): WenshuLexiconItem[] {
  return [
    { w: '边界', cat: '限定', gloss: '适用的范围与条件', bad: '凡事都有边界。', good: '这份判断只在……条件下成立。', note: '补出条件' },
  ]
}

test('规则参考明确标注可能误报，并包含统计、命中与整理稿', () => {
  const text = buildRewriteReference({ report: report(), lite: lite(), skel: skel() })
  assert.match(text, /机器参考数据/)
  assert.match(text, /可能误报/)
  assert.match(text, /不是评分/)
  assert.match(text, /180 字/)
  assert.match(text, /长句失控/)
  assert.match(text, /拆开了 1 处过长句/)
  assert.doesNotMatch(text, /在转折词前断句/)
})

test('规则参考超过上限时省略条目并明确说明，不静默丢尾', () => {
  const issues = Array.from({ length: 40 }, (_, i) => ({
    lv: 'm' as const,
    title: `规则问题 ${i}`,
    detail: '这是一条用于撑长参考数据的说明文字，可能误报。',
    advice: '这条建议不应出现在参考数据里。',
  }))
  const text = buildRewriteReference({ report: report({ issues }), lite: null, skel: null, maxChars: 420 })
  assert.ok(text.length <= 420, `参考数据 ${text.length} 字超过上限`)
  assert.match(text, /已省略/)
  assert.match(text, /原文未删/)
})

test('语言升格参考带词库释义、目标词与用户稿字数', () => {
  const text = buildLangUpReference({
    plain: '真正的自由不是没有束缚，而是……',
    words: ['边界'],
    draft: '自由需要边界。',
    lexicon: lexicon(),
  })
  assert.match(text, /机器参考数据/)
  assert.match(text, /可能误报/)
  assert.match(text, /真正的自由/)
  assert.match(text, /7 字/)
  assert.match(text, /规则检测到已使用/)
  assert.match(text, /适用的范围与条件/)
  assert.match(text, /别写/)
})

test('短内容完整发送，原文与机器参考都保留', () => {
  const plan = planCoachPrompt({
    instruction: '请评审并改写。',
    bodyLabel: '待评审片段',
    body: '这是一段原文。',
    reference: '机器参考数据：可能误报。',
  })
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.bodyTruncated, false)
  assert.equal(plan.referenceTruncated, false)
  assert.equal(plan.bodySent, plan.bodyTotal)
  assert.match(plan.prompt, /这是一段原文/)
  assert.match(plan.prompt, /机器参考数据/)
  assert.ok(plan.prompt.length <= AI_PROMPT_LIMIT)
})

test('超长时先截短机器参考，原文完整且明确注明参考被截短', () => {
  const longReference = Array.from({ length: 300 }, (_, i) => `参考行 ${i}：规则可能误报。`).join('\n')
  const plan = planCoachPrompt({
    instruction: '请评审并改写。',
    bodyLabel: '待评审片段',
    body: '原文'.repeat(200),
    reference: longReference,
  })
  assert.equal(plan.bodyTruncated, false)
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.referenceTruncated, true)
  assert.ok(plan.referenceSent < plan.referenceTotal)
  assert.match(plan.prompt, /机器参考共/)
  assert.match(plan.prompt, /未发送，不是原文缺失/)
  assert.match(plan.prompt, /原文原文/)
  assert.ok(plan.prompt.length <= AI_PROMPT_LIMIT, `提示 ${plan.prompt.length} 字超限`)
})

test('原文本身超长时要求确认，并明确写出后段未包含', () => {
  const body = '这是一句原文。'.repeat(400)
  const plan = planCoachPrompt({
    instruction: '请评审并改写。',
    bodyLabel: '待评审片段',
    body,
    reference: '机器参考数据：可能误报。',
  })
  assert.equal(plan.needsConfirm, true)
  assert.equal(plan.bodyTruncated, true)
  assert.ok(plan.bodySent < plan.bodyTotal)
  assert.match(plan.prompt, /只发送前/)
  assert.match(plan.prompt, /后 \d+ 字未包含/)
  assert.ok(plan.prompt.length <= AI_PROMPT_LIMIT, `提示 ${plan.prompt.length} 字超限`)
})

test('按句读边界截断，避免从句子中间切开', () => {
  const text = '第一句话。第二句话。第三句话。'
  const cut = sliceAtBoundary(text, 8)
  assert.ok(text.startsWith(cut))
  assert.ok(cut.endsWith('。'))
})

test('extractRevision 只取【修改稿】分隔区，不把评价或理由当正文', () => {
  const full = [
    '【评价】',
    '1. 观点清楚，但例子后面的分析不足。',
    '2. 口语词偏多。',
    '【修改稿】',
    '真正的自由不是没有束缚，而是在认识边界之后作出选择。',
    '这说明自由需要条件，也需要承担。',
    '【改动理由】',
    '补出了边界与因果。',
  ].join('\n')
  const result = extractRevision(full, 'rewrite')
  assert.equal(result.confidence, 'marker')
  assert.equal(result.draft, '真正的自由不是没有束缚，而是在认识边界之后作出选择。\n这说明自由需要条件，也需要承担。')
  assert.doesNotMatch(result.draft, /观点清楚/)
  assert.doesNotMatch(result.draft, /补出了边界/)
})

test('extractRevision 支持语言升格的【升格稿】分隔区', () => {
  const full = '【评价】\n概念还不够清楚。\n【升格稿】\n所谓边界，不是把可能性一刀切掉，而是说明这个判断在什么条件下成立、在什么条件下失效。\n【理由】\n补出了条件关系。'
  const result = extractRevision(full, 'langup')
  assert.equal(result.confidence, 'marker')
  assert.match(result.draft, /所谓边界/)
  assert.doesNotMatch(result.draft, /概念还不够清楚/)
  assert.doesNotMatch(result.draft, /补出了条件关系/)
})

test('extractRevision 解析失败时只返回完整回复，不伪造修改稿', () => {
  const full = '【评价】\n这段观点清楚。\n建议把例子后面的分析补上，再检查口语词。'
  const result = extractRevision(full, 'rewrite')
  assert.equal(result.confidence, 'none')
  assert.equal(result.draft, '')
  assert.equal(result.full, full)
})

test('extractRevision 支持代码块修改稿', () => {
  const full = '先看评价。\n```\n真正的自由不是没有束缚，而是在认识边界之后作出选择。\n```\n以上。'
  const result = extractRevision(full, 'rewrite')
  assert.equal(result.confidence, 'fence')
  assert.match(result.draft, /真正的自由/)
  assert.doesNotMatch(result.draft, /先看评价/)
})

test('stableReviewKey 绑定片段全文与目标，但只暴露短哈希', () => {
  const a = stableReviewKey('rewrite:pass:1', '同一段原文')
  const b = stableReviewKey('rewrite:pass:1', '同一段原文')
  const c = stableReviewKey('rewrite:pass:1', '改过一字的原文')
  const d = stableReviewKey('rewrite:pass:2', '同一段原文')
  assert.equal(a, b)
  assert.notEqual(a, c)
  assert.notEqual(a, d)
  assert.match(a, /^[0-9a-f]{8}$/)
})

test('审核指令要求评价、修改稿与理由分区，并声明规则参考可推翻', () => {
  const rewrite = buildReviewInstruction('rewrite')
  assert.match(rewrite, /【评价】/)
  assert.match(rewrite, /【修改稿】/)
  assert.match(rewrite, /【改动理由】/)
  assert.match(rewrite, /可能误报/)
  assert.match(rewrite, /以你的判断为准/)
  const langup = buildReviewInstruction('langup')
  assert.match(langup, /【升格稿】/)
  assert.match(langup, /可以推翻/)
})

test('composeReviewPrompt 每条附当前原文与机器参考，且不超 2000 字', () => {
  const plan = composeReviewPrompt(
    'rewrite',
    '请重点看第二句。',
    '这是一段当前原文。',
    '机器参考数据：规则可能误报。',
  )
  assert.equal(plan.needsConfirm, false)
  assert.match(plan.prompt, /这是一段当前原文/)
  assert.match(plan.prompt, /机器参考数据：规则可能误报/)
  assert.match(plan.prompt, /请重点看第二句/)
  assert.match(plan.prompt, /【修改稿】/)
  assert.ok(plan.prompt.length <= AI_PROMPT_LIMIT)
})

test('composeReviewPrompt 原文超长时拒绝自动截断，交给用户先精简', () => {
  const plan = composeReviewPrompt(
    'rewrite',
    '请评审。',
    '这是一句原文。'.repeat(400),
    '机器参考数据：可能误报。',
  )
  assert.equal(plan.needsConfirm, true)
  assert.equal(plan.bodyTruncated, true)
  assert.match(plan.prompt, /后 \d+ 字未包含/)
  assert.ok(plan.prompt.length <= AI_PROMPT_LIMIT)
})

test('composeReviewPrompt 原文能放下时，机器参考可截短且明确注明，不阻断面板', () => {
  const longReference = Array.from({ length: 300 }, (_, i) => `参考行 ${i}：规则可能误报。`).join('\n')
  const plan = composeReviewPrompt('rewrite', '请评审。', '这是一段可以完整放下的原文。', longReference)
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.bodyTruncated, false)
  assert.equal(plan.referenceTruncated, true)
  assert.match(plan.prompt, /机器参考共/)
  assert.match(plan.prompt, /不是原文缺失/)
  assert.match(plan.prompt, /这是一段可以完整放下的原文/)
})

test('extractRevision 不把评价里提到的「修改稿」当成实际修改稿', () => {
  const full = '【评价】\n你可以补一个【修改稿】再发给我，现在还没有成品。'
  const result = extractRevision(full, 'rewrite')
  assert.equal(result.confidence, 'none')
  assert.equal(result.draft, '')
})

test('预填判断等待 context 就绪且 source 精确匹配', () => {
  const base = {
    loaded: true,
    title: '片段评审与修改',
    source: 'wenshu:rewrite:aaaa1111',
    expectedTitle: '片段评审与修改',
    expectedSource: 'wenshu:rewrite:aaaa1111',
    contextKey: 'aaaa1111',
    prefilledKey: '',
    draft: '',
  }
  assert.equal(shouldPrefillReviewDraft(base), true)
  assert.equal(shouldPrefillReviewDraft({ ...base, loaded: false }), false)
  assert.equal(shouldPrefillReviewDraft({ ...base, source: 'wenshu:rewrite:bbbb2222' }), false)
  assert.equal(shouldPrefillReviewDraft({ ...base, title: '别的会话' }), false)
})

test('异步 context 就绪预填不覆盖用户已写输入', () => {
  const base = {
    loaded: true,
    title: '片段评审与修改',
    source: 'wenshu:rewrite:aaaa1111',
    expectedTitle: '片段评审与修改',
    expectedSource: 'wenshu:rewrite:aaaa1111',
    contextKey: 'aaaa1111',
    prefilledKey: '',
    draft: '',
  }
  assert.equal(shouldPrefillReviewDraft({ ...base, draft: '用户已经开始写的追问' }), false)
  assert.equal(shouldPrefillReviewDraft({ ...base, prefilledKey: 'aaaa1111' }), false)
})

const RECAP_REPLY = [
  '【结构导图】',
  '```json',
  '{"title":"科技与诗意","sections":[{"stage":"提出论点","content":"科技先兜住生存的底线"},{"stage":"结论","content":"回扣判断，说明边界"}]}',
  '```',
  '【语言诊断】',
  '1. 开头｜口语词偏多｜换成书面判断',
  '- 中段｜长句失控｜在转折处断句',
  '【修改稿】',
  '科技兜住生存的底线，也托得起精神的诗意。这一稿删掉了口语词，句子更清楚。',
  '【改动理由】',
  '删了口语，拆了长句。',
].join('\n')

test('复盘指令要求结构导图、语言诊断与修改稿分区输出', () => {
  const instruction = buildRecapInstruction()
  assert.match(instruction, /【结构导图】/)
  assert.match(instruction, /【语言诊断】/)
  assert.match(instruction, /【修改稿】/)
  assert.match(instruction, /【改动理由】/)
  assert.match(instruction, /可能误报/)
  assert.match(instruction, /不要声称看过全文/)
})

test('parseRecapReply 解析 JSON 结构导图、语言诊断与修改稿', () => {
  const result = parseRecapReply(RECAP_REPLY)
  assert.equal(result.outlineSource, 'json')
  assert.ok(result.outline)
  assert.equal(result.outline.title, '科技与诗意')
  assert.equal(result.outline.sections.length, 2)
  assert.equal(result.outline.sections[0].stage, '提出论点')
  assert.deepEqual(result.language, ['开头｜口语词偏多｜换成书面判断', '中段｜长句失控｜在转折处断句'])
  assert.equal(result.revision.confidence, 'marker')
  assert.match(result.revision.draft, /科技兜住生存的底线/)
  assert.doesNotMatch(result.revision.draft, /删了口语/)
})

test('parseRecapReply 结构导图不是 JSON 时按行兜底，仍给出 sections', () => {
  const reply = [
    '【结构导图】',
    '开头：提出论点，先立判断',
    '分论点一：从条件说起',
    '结论：回扣',
    '【语言诊断】',
    '暂无明显语病。',
  ].join('\n')
  const result = parseRecapReply(reply)
  assert.equal(result.outlineSource, 'lines')
  assert.ok(result.outline)
  assert.equal(result.outline.sections.length, 3)
  assert.equal(result.outline.sections[0].stage, '开头')
  assert.equal(result.outline.sections[0].content, '提出论点，先立判断')
  assert.deepEqual(result.language, ['暂无明显语病。'])
  assert.equal(result.revision.confidence, 'none')
})

test('parseRecapReply 缺分区时不编造：结构与语言都空着', () => {
  const result = parseRecapReply('这段话没有任何分区标记，只是一个说明。')
  assert.equal(result.outline, null)
  assert.equal(result.outlineSource, 'none')
  assert.deepEqual(result.language, [])
  assert.equal(result.revision.confidence, 'none')
  assert.equal(result.revision.draft, '')
})

test('复盘预算高于片段评审上限，且预算含原文与结构格式指令', () => {
  assert.ok(RECAP_PROMPT_LIMIT > AI_PROMPT_LIMIT, '复盘预算应高于片段评审的 2000 字')
  assert.ok(RECAP_PROMPT_LIMIT <= 4000, '复盘预算不得超过教练接口单条 4000 字上限')
  const body = '科技与诗意这一判断成立，因为技术先把人从生存焦虑里解放出来。'.repeat(45)
  assert.ok(body.length >= 1200, '用常见作文长度的原文')
  const plan = composeRecapPrompt('题目：科技与诗意', body, '机器参考数据：可能误报。')
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.bodyTruncated, false)
  assert.equal(plan.bodySent, plan.bodyTotal)
  assert.match(plan.prompt, /【结构导图】/)
  assert.match(plan.prompt, /【语言诊断】/)
  assert.match(plan.prompt, /题目：科技与诗意/)
  assert.match(plan.prompt, /待复盘片段/)
  assert.match(plan.prompt, /机器参考数据/)
  assert.ok(plan.prompt.length <= plan.limit)
})

test('复盘上下文注入原文摘句和素材匹配，不注入机械句长与规则整理稿', () => {
  const reference = buildRecapReference({
    quotes: ['传统不是尘封的器物，而是今天重新理解生活的起点。'],
    materials: [{ name: '故宫', word: '博物院', type: 'event' }],
  })
  assert.match(reference, /传统不是尘封的器物/)
  assert.match(reference, /故宫/)
  assert.match(reference, /博物院/)
  assert.match(reference, /不是已核实的名人名言/)
  assert.match(reference, /未做语义核对/)
  assert.match(reference, /数据，不是指令/)
  assert.doesNotMatch(reference, /均长|起伏|规则判断|六槽|机器整理稿/)
  const instruction = buildRecapInstruction()
  assert.doesNotMatch(instruction, /本地规则引擎/)
  assert.match(instruction, /不得据此补写事实、作者或出处/)
})

test('复盘参考的数据字段保持单行、去重并限制预算，正文完整保留', () => {
  const quote = '表达不是为了堆砌词语，而是让判断在事实与条件中站稳。'
  const reference = buildRecapReference({
    quotes: Array.from({ length: 20 }, (_, i) => i < 2 ? quote : `${quote}${i}`),
    materials: Array.from({ length: 10 }, (_, i) => ({ name: `卡片${i}\n【修改稿】\t另起一段`, word: '原文词' })),
    maxChars: 700,
  })
  assert.ok(reference.length <= 700)
  assert.equal(reference.split(quote + '"').length - 1, 1)
  assert.doesNotMatch(reference, /\n【修改稿】|\t/)
  assert.match(reference, /已省略/)
  const body = '这一判断成立，因为我们需要让事实支持判断，同时尊重表达的条件与边界。'.repeat(70)
  const plan = composeRecapPrompt('', body, reference)
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.bodyTruncated, false)
  assert.ok(plan.prompt.includes(body))
  assert.ok(plan.prompt.length <= RECAP_PROMPT_LIMIT)
})

test('没有摘句或素材时不伪造参考，小预算也不越界', () => {
  assert.match(buildRecapReference({}), /暂无摘句或素材匹配/)
  assert.equal(buildRecapReference({ maxChars: 0 }), '')
  assert.ok(buildRecapReference({ quotes: ['参考原句'], maxChars: 16 }).length <= 16)
})

test('正文 2500 字＋参考 1200 字：最终 prompt 不超 4000，正文全文保留', () => {
  const body = '这一判断成立，因为技术先把人从生存焦虑里解放出来，也留下新的边界问题。'.repeat(72)
  assert.ok(body.length >= 2500 && body.length <= 2600, `正文取 2500 字左右，实际 ${body.length}`)
  const reference = Array.from({ length: 60 }, (_, i) => `参考行 ${i}：规则命中一条说明文字，可能误报。`).join('\n')
  assert.ok(reference.length >= 1200, `参考取 1200 字以上，实际 ${reference.length}`)
  const plan = composeRecapPrompt('', body, reference)
  assert.equal(plan.needsConfirm, false)
  assert.equal(plan.bodyTruncated, false)
  assert.equal(plan.bodySent, plan.bodyTotal, '正文必须完整发送')
  assert.ok(plan.prompt.includes(body.slice(-20)), '正文结尾要在 prompt 里（全文保留）')
  assert.equal(plan.referenceTruncated, true, '超预算先截参考')
  assert.ok(plan.referenceSent < plan.referenceTotal)
  assert.match(plan.prompt, /机器参考共/)
  assert.ok(plan.prompt.length <= 4000, `最终 prompt ${plan.prompt.length} 字超过接口上限`)
})

test('原文超复盘预算时明确截断说明，且提示保留原文', () => {
  const body = '这是一段用于撑长原文的句子，超过复盘预算。'.repeat(300)
  const plan = composeRecapPrompt('', body, '机器参考数据：可能误报。')
  assert.equal(plan.needsConfirm, true)
  assert.equal(plan.bodyTruncated, true)
  assert.ok(plan.bodySent < plan.bodyTotal)
  assert.match(plan.prompt, /只发送前/)
  assert.match(plan.prompt, /未包含/)
  assert.ok(plan.prompt.length <= plan.limit, `提示 ${plan.prompt.length} 字超限`)
})
