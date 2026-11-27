import assert from 'node:assert/strict'
import test from 'node:test'
import {
  AI_PROMPT_LIMIT,
  buildLangUpReference,
  buildReviewInstruction,
  buildRewriteReference,
  composeReviewPrompt,
  extractRevision,
  planCoachPrompt,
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
