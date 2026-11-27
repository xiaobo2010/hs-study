import assert from 'node:assert/strict'
import test from 'node:test'
import { displayAlt, normalizeTextControls, renderMathContent, splitMathSegments, stripFigureCommands } from '../../src/components/math/MathContent.js'
import {
  buildMultipleAnswer,
  buildSolutionAnswer,
  checkSelfGrade,
  difficultyLabel,
  fillSummaryLine,
  gradeFill,
  gradeMultipleChoice,
  gradeSingleChoice,
  gradeSolution,
  numberFillMarkers,
  objectiveGradeDisabled,
  optionReveal,
  parseSelfScoreInput,
  scoreLine,
  selfAssessedLine,
  toggleFilter,
  type BankScoring,
} from '../../src/components/math/MathGrading.js'

const knownScoring: BankScoring = {
  maxScore: 5,
  strategy: 'partial_credit',
  partialRule: { full: 5, partial: 2, zero: 0 },
  ruleKnown: true,
  ruleSource: '测试规则',
}

const unknownScoring: BankScoring = {
  maxScore: null,
  strategy: 'manual',
  partialRule: null,
  ruleKnown: false,
  ruleSource: null,
}

test('stripFigureCommands removes nested figure macros and keeps trailing text and math', () => {
  assert.equal(stripFigureCommands('前\\solutionfigure{\\texfigure[float=auto]{img/a.tex}}后'), '前后')
  assert.equal(stripFigureCommands('A\\texfigure{img/p1.tex}B\\solutionfigure{\\texfigure{img/p2.tex}}C'), 'ABC')
  assert.equal(stripFigureCommands('首\\solutionfigure{\\texfigure{img/a.tex}}中\\(x^2\\)尾'), '首中\\(x^2\\)尾')
  assert.equal(stripFigureCommands('前\\solutionfigure{\\examfiguregroup{\\texfigure{a.tex}}{\\texfigure{b.tex}}}后'), '前后')
  assert.equal(stripFigureCommands('首\\solutionfigure{\\texfigure[float=auto]{img/a.tex}}中\\solutionfigure{\\texfigure{img/b.tex}}尾'), '首中尾')

  const source = '前文\\solutionfigure{\\texfigure[float=auto]{img_repaint/2024/new_gaokao_paper_1/q7_fig1.tex}}\n\n再看 \\(h(0)=1>0\\)，于是得证。'
  const stripped = stripFigureCommands(source)
  assert.equal(stripped, '前文\n\n再看 \\(h(0)=1>0\\)，于是得证。')
  assert.ok(!stripped.includes('solutionfigure'))
  assert.ok(!stripped.includes('texfigure'))
  assert.ok(!stripped.includes('img_repaint'))
  assert.ok(!stripped.includes('}'))

  const wide = stripFigureCommands('图\\texfigure[max width=0.30\\textwidth]{img_repaint/a/q8_solution_fig1.tex}后文')
  assert.equal(wide, '图后文')

  const doubleArg = stripFigureCommands('组\\examfiguregroup{img/a.png}{img/b.png}尾')
  assert.equal(doubleArg, '组尾')

  const bare = stripFigureCommands('有\\solutionfigure 与后续')
  assert.equal(bare, '有 与后续')

  const unbalanced = stripFigureCommands('坏\\texfigure{img/未闭合 后续文字 \\(x\\)')
  assert.ok(unbalanced.includes('后续文字'))
  assert.ok(!unbalanced.includes('texfigure'))

  const html = renderMathContent(source)
  assert.ok(!html.includes('solutionfigure'))
  assert.ok(!html.includes('img_repaint'))
  assert.ok(html.includes('katex'))
  assert.ok(html.includes('于是得证'))
})

test('displayAlt keeps human alt and replaces machine sourceRef paths', () => {
  assert.equal(displayAlt('合成示意图', '题目图形'), '合成示意图')
  assert.equal(displayAlt('抛物线与圆', '题目图形'), '抛物线与圆')
  assert.equal(displayAlt('stem: img_repaint/2024/new_gaokao_paper_1/q11_fig1.tex', '题目图形'), '题目图形')
  assert.equal(displayAlt('solution：img/2022/tianjin/q8_fig1.png', '解析图'), '解析图')
  assert.equal(displayAlt('img/2030/fixture/q06_c', '选项 C 图形'), '选项 C 图形')
  assert.equal(displayAlt('q11_fig1.tex', '题目图形'), '题目图形')
  assert.equal(displayAlt(null, '选项 A 图形'), '选项 A 图形')
  assert.equal(displayAlt('   ', '解析图'), '解析图')
  assert.equal(displayAlt('示意图 img/a.png 见左', '题目图形'), '示意图 img/a.png 见左')
})

test('normalizeTextControls clears FIGURE marker and quad codes in text segments only', () => {
  assert.equal(normalizeTextControls('前文[FIGURE]后文'), '前文后文')
  assert.equal(normalizeTextControls('[figure]'), '')
  assert.equal(normalizeTextControls('则（\\quad）'), '则（　）')
  assert.equal(normalizeTextControls('a\\qquad b'), 'a　 b')
  assert.equal(normalizeTextControls('\\quadratic'), '\\quadratic')
  assert.equal(normalizeTextControls('正常文本 $x$ 不变'), '正常文本 $x$ 不变')

  const html = renderMathContent('造型[FIGURE]，则（\\quad）与 \\(x\\quad y\\)')
  assert.ok(!html.includes('[FIGURE]'))
  assert.ok(!html.includes('[figure]'))
  assert.ok(html.includes('（　）'))
  assert.ok(!html.includes('（\\quad）'))
  assert.ok(html.includes('katex'))
})

test('splitMathSegments separates inline and display math from text', () => {
  const segments = splitMathSegments('已知 \\(a=1\\)，则 \\(a+1=\\)。$$x^2$$ 与 $y$ 完')
  assert.deepEqual(
    segments.map((segment) => segment.type),
    ['text', 'math', 'text', 'math', 'text', 'math', 'text', 'math', 'text'],
  )
  assert.equal(segments[1].type === 'math' && segments[1].value, 'a=1')
  assert.equal(segments[1].type === 'math' && segments[1].display, false)
  assert.equal(segments[3].type === 'math' && segments[3].value, 'a+1=')
  assert.equal(segments[5].type === 'math' && segments[5].value, 'x^2')
  assert.equal(segments[5].type === 'math' && segments[5].display, true)
  assert.equal(segments[7].type === 'math' && segments[7].value, 'y')
})

test('splitMathSegments keeps unclosed delimiters as plain text', () => {
  const segments = splitMathSegments('未闭合 \\(a+1 与 $100 美元')
  assert.equal(segments.length, 1)
  assert.equal(segments[0].type, 'text')
  const html = renderMathContent('未闭合 \\(a+1')
  assert.ok(!html.includes('katex'))
  assert.ok(html.includes('未闭合'))
})

test('renderMathContent renders katex and escapes hostile text', () => {
  const html = renderMathContent('值 \\(\\frac{\\sqrt{2}}{2}\\) <script>alert(1)</script>')
  assert.ok(html.includes('katex'))
  assert.ok(!html.includes('<script>'))
  assert.ok(html.includes('&lt;script&gt;'))
})

test('renderMathContent falls back to escaped code on bad latex', () => {
  const html = renderMathContent('\\( \\frac{ \\)')
  assert.ok(html.includes('math-content__fallback'))
  assert.ok(!html.includes('<img'))
})

test('renderMathContent supports bold, code and line breaks safely', () => {
  const html = renderMathContent('**重点** `x<1`\n第二行')
  assert.ok(html.includes('<strong>重点</strong>'))
  assert.ok(html.includes('<code class="math-content__code">x&lt;1</code>'))
  assert.ok(html.includes('<br>'))
})

test('numberFillMarkers numbers blanks in order', () => {
  assert.equal(
    numberFillMarkers('a=\\fillinblank{}，b=\\fillinblank{}。'),
    'a=[第 1 空]，b=[第 2 空]。',
  )
})

test('real paper fill line renders without raw underline or hspace commands', () => {
  const html = renderMathContent('函数 \\(f(x)=\\frac{1}{x}+\\sqrt{1-x}\\) 的定义域是\\underline{\\hspace{2em}}.')
  assert.ok(html.includes('katex'))
  assert.ok(html.includes('________'))
  assert.ok(!html.includes('\\underline'))
  assert.ok(!html.includes('\\hspace'))
  assert.equal(normalizeTextControls('前\\underline{\\hspace*{1.5cm}}后'), '前________后')
  assert.equal(normalizeTextControls('\\underline{重要结论}'), '\\underline{重要结论}')
})

test('real paper enumerated subquestions keep numbering across math segments', () => {
  const html = renderMathContent('在三角形中。\\begin{enumerate}\n\\item 求 \\(\\angle C\\)；\n\\item 若 \\(b=6\\)，求周长。\\end{enumerate}')
  assert.ok(html.includes('（1） 求'))
  assert.ok(html.includes('（2） 若'))
  assert.ok(html.includes('katex'))
  assert.ok(!html.includes('\\begin'))
  assert.ok(!html.includes('\\item'))
  assert.ok(!html.includes('\\end'))
})

test('enumerated labels and nested questions stay escaped and scoped to one render', () => {
  const html = renderMathContent('\\begin{enumerate}\\item[<b>甲</b>] 外层\\begin{enumerate}\\item 子问\\end{enumerate}\\item 外层二\\end{enumerate}')
  assert.ok(html.includes('&lt;b&gt;甲&lt;/b&gt;'))
  assert.ok(!html.includes('<b>'))
  assert.ok(html.includes('（1） 子问'))
  assert.ok(html.includes('（2） 外层二'))
  assert.ok(renderMathContent('\\item 不属于列表').includes('\\item'))
})

test('buildMultipleAnswer allows a single pick, dedupes and sorts', () => {
  assert.deepEqual(buildMultipleAnswer(['c', 'B', 'b']), { kind: 'multiple', values: ['B', 'C'] })
  assert.deepEqual(buildMultipleAnswer(['A']), { kind: 'multiple', values: ['A'] })
  assert.throws(() => buildMultipleAnswer([]), /bank_answer_invalid/)
  assert.throws(() => buildMultipleAnswer(['Z']), /bank_answer_invalid/)
})

test('checkSelfGrade rejects out-of-range self score instead of clamping', () => {
  const result = checkSelfGrade(99, [], knownScoring)
  assert.equal(result.ok, false)
  assert.equal(result.ok === false && result.error, 'self_score_out_of_range')
  const negative = checkSelfGrade(-1, [], knownScoring)
  assert.equal(negative.ok === false && negative.error, 'self_score_out_of_range')
})

test('checkSelfGrade refuses self score when rule is unknown', () => {
  const result = checkSelfGrade(3, [], unknownScoring)
  assert.equal(result.ok === false && result.error, 'self_score_without_max')
  const subchecksOnly = checkSelfGrade(null, [{ label: '1', correct: true }], unknownScoring)
  assert.equal(subchecksOnly.ok, true)
})

test('gradeMultipleChoice keeps partial credit with one selected pick', () => {
  const full = gradeMultipleChoice(['B', 'C'], ['C', 'B'], knownScoring)
  assert.equal(full.correct, true)
  assert.equal(full.score, 5)
  assert.equal(full.scoreStatus, 'scored')

  const partial = gradeMultipleChoice(['B', 'C'], ['B'], knownScoring)
  assert.equal(partial.correct, false)
  assert.equal(partial.score, 2)
  assert.equal(partial.scoreStatus, 'scored')
  assert.ok(scoreLine(partial).includes('部分正确'))

  const wrong = gradeMultipleChoice(['B', 'C'], ['B', 'D'], knownScoring)
  assert.equal(wrong.correct, false)
  assert.equal(wrong.score, 0)
})

test('gradeMultipleChoice reports no estimate when rule is unknown', () => {
  const result = gradeMultipleChoice(['B', 'C'], ['B'], unknownScoring)
  assert.equal(result.correct, false)
  assert.equal(result.score, null)
  assert.equal(result.scoreStatus, 'rule_unknown')
  assert.equal(scoreLine(result), '本卷评分规则未提供，不显示估分')
})

test('gradeSingleChoice distinguishes known and unknown scoring', () => {
  const right = gradeSingleChoice('B', 'b', knownScoring)
  assert.equal(right.correct, true)
  assert.equal(right.score, 5)
  const wrong = gradeSingleChoice('B', 'A', knownScoring)
  assert.equal(wrong.score, 0)
  const unknown = gradeSingleChoice('B', 'A', unknownScoring)
  assert.equal(unknown.score, null)
  assert.equal(unknown.scoreStatus, 'rule_unknown')
})

test('gradeFill scores per blank and accepts alternative answers', () => {
  const scoring: BankScoring = { maxScore: 5, strategy: 'per_blank', partialRule: null, ruleKnown: true, ruleSource: null }
  const result = gradeFill([['2'], ['3', '3.0']], ['2', '3.0'], scoring)
  assert.equal(result.correct, true)
  assert.equal(result.score, 5)
  assert.ok(result.detail)
  assert.equal(result.detail.perBlank?.[1].label, '2')
  const partial = gradeFill([['2'], ['3', '3.0']], ['2', '4'], scoring)
  assert.equal(partial.correct, false)
  assert.equal(partial.score, 2.5)
  assert.equal(fillSummaryLine(partial), '对 1 / 2 空')

  const allOrNothing: BankScoring = { maxScore: 5, strategy: 'all_or_nothing', partialRule: null, ruleKnown: true, ruleSource: null }
  assert.equal(gradeFill([['2'], ['3']], ['2', '4'], allOrNothing).score, 0)
  assert.equal(gradeFill([['2'], ['3']], ['2', '3'], allOrNothing).score, 5)
  assert.equal(gradeFill([['2']], ['2'], unknownScoring).score, null)
})

test('gradeSolution never claims objective correctness', () => {
  const plain = gradeSolution(knownScoring)
  assert.equal(plain.correct, null)
  assert.equal(plain.scoreStatus, 'none')

  const selfGraded = gradeSolution(knownScoring, {
    selfScore: 4,
    subchecks: [{ label: '1', correct: true }, { label: '2', correct: false }],
  })
  assert.equal(selfGraded.correct, null)
  assert.equal(selfGraded.scoreStatus, 'self')
  assert.equal(selfGraded.score, 4)
  assert.equal(selfGraded.selfAssessedCorrect, false)
  assert.ok(selfGraded.detail)
  assert.deepEqual(selfGraded.detail.perSub, [{ label: '1', correct: true }, { label: '2', correct: false }])
  assert.equal(selfAssessedLine(selfGraded.selfAssessedCorrect), '自评：有小问未对')

  const allRight = gradeSolution(knownScoring, {
    selfScore: 5,
    subchecks: [{ label: '1', correct: true }, { label: '2', correct: true }],
  })
  assert.equal(allRight.correct, null)
  assert.equal(allRight.selfAssessedCorrect, true)
  assert.equal(selfAssessedLine(allRight.selfAssessedCorrect), '自评：小问全对')

  assert.throws(
    () => gradeSolution(knownScoring, { selfScore: 99, subchecks: [] }),
    /self_score_out_of_range/,
  )
})

test('buildSolutionAnswer embeds self grade for the second submission', () => {
  const answer = buildSolutionAnswer('过程……', { selfScore: 4, subchecks: [{ label: '1', correct: true }] })
  assert.equal(answer.kind, 'solution')
  assert.deepEqual(answer.kind === 'solution' && answer.selfGrade, { selfScore: 4, subchecks: [{ label: '1', correct: true }] })
})

test('scoreLine wording covers self and no-score paths', () => {
  assert.equal(scoreLine(gradeSolution(knownScoring)), '本题不自动评分')
  const selfGraded = gradeSolution(knownScoring, { selfScore: 4, subchecks: [] })
  assert.equal(scoreLine(selfGraded), '自评 4 / 5 分')
  const noMaxSelf = gradeSolution(unknownScoring, { selfScore: null, subchecks: [{ label: '1', correct: true }] })
  assert.equal(scoreLine(noMaxSelf), '已记录自评（本卷评分规则未提供，不显示估分）')
})

test('difficultyLabel hides unmapped difficulty instead of faking level one', () => {
  assert.equal(difficultyLabel(2, 'provided'), '难度 2 / 3')
  assert.equal(difficultyLabel(1, 'unmapped'), null)
  assert.equal(difficultyLabel(null, 'provided'), null)
  assert.equal(difficultyLabel(null, 'unmapped'), null)
  assert.equal(difficultyLabel(3), '难度 3 / 3')
})

test('objectiveGradeDisabled uses answerable as the authoritative door', () => {
  assert.equal(objectiveGradeDisabled(true), false)
  assert.equal(objectiveGradeDisabled(false), true)
  assert.equal(objectiveGradeDisabled(null), true)
  assert.equal(objectiveGradeDisabled(undefined), true)
})

test('submission door blocks duplicates and missing answers without answer warnings', () => {
  const duplicateOptionRow = { answerable: false, warnings: ['duplicate_option_text'] }
  const missingAnswerRow = { answerable: false, warnings: ['answer_missing'] }
  const pendingButAnswerable = { answerable: true, warnings: ['figure_missing'] }
  assert.equal(objectiveGradeDisabled(duplicateOptionRow.answerable), true)
  assert.equal(objectiveGradeDisabled(missingAnswerRow.answerable), true)
  assert.equal(objectiveGradeDisabled(pendingButAnswerable.answerable), false)
})

test('unknown strategy stays conservative with no estimate', () => {
  const scoring: BankScoring = { maxScore: 5, strategy: null, partialRule: null, ruleKnown: true, ruleSource: null }
  const filled = gradeFill([['2']], ['2'], scoring)
  assert.equal(filled.correct, true)
  assert.equal(filled.score, null)
  assert.equal(filled.scoreStatus, 'rule_unknown')
  const picked = gradeMultipleChoice(['B', 'C'], ['B'], scoring)
  assert.equal(picked.score, null)
  assert.equal(picked.scoreStatus, 'rule_unknown')
  assert.equal(scoreLine(picked), '本卷评分规则未提供，不显示估分')
})

test('parseSelfScoreInput normalizes real number, empty, null and invalid types', () => {
  assert.deepEqual(parseSelfScoreInput(7), { status: 'value', value: 7 })
  assert.deepEqual(parseSelfScoreInput(7.5), { status: 'value', value: 7.5 })
  assert.deepEqual(parseSelfScoreInput(0), { status: 'value', value: 0 })
  assert.deepEqual(parseSelfScoreInput('7.5'), { status: 'value', value: 7.5 })
  assert.deepEqual(parseSelfScoreInput(' 12 '), { status: 'value', value: 12 })
  assert.deepEqual(parseSelfScoreInput(''), { status: 'empty' })
  assert.deepEqual(parseSelfScoreInput('   '), { status: 'empty' })
  assert.deepEqual(parseSelfScoreInput(null), { status: 'empty' })
  assert.deepEqual(parseSelfScoreInput(undefined), { status: 'empty' })
  assert.deepEqual(parseSelfScoreInput('abc'), { status: 'invalid' })
  assert.deepEqual(parseSelfScoreInput('7a'), { status: 'invalid' })
  assert.deepEqual(parseSelfScoreInput(NaN), { status: 'invalid' })
  assert.deepEqual(parseSelfScoreInput(Infinity), { status: 'invalid' })
})

test('parseSelfScoreInput feeds checkSelfGrade without clamping', () => {
  const known: BankScoring = { maxScore: 12, strategy: 'rubric', partialRule: null, ruleKnown: true, ruleSource: null }
  const typedNumber = parseSelfScoreInput(7)
  assert.equal(typedNumber.status === 'value' && checkSelfGrade(typedNumber.value, [], known).ok, true)
  const decimal = parseSelfScoreInput(7.5)
  assert.equal(decimal.status === 'value' && checkSelfGrade(decimal.value, [], known).ok, true)
  const tooBig = parseSelfScoreInput(99)
  assert.equal(tooBig.status === 'value' && checkSelfGrade(tooBig.value, [], known).ok, false)
  const empty = parseSelfScoreInput('')
  assert.equal(empty.status === 'value', false)
})

test('toggleFilter returns fresh references so non-deep watchers fire', () => {
  const base = ['a']
  const added = toggleFilter(base, 'b')
  assert.notStrictEqual(added, base)
  assert.deepEqual(added, ['a', 'b'])
  assert.deepEqual(base, ['a'])

  const removed = toggleFilter(added, 'a')
  assert.notStrictEqual(removed, added)
  assert.deepEqual(removed, ['b'])
  assert.deepEqual(added, ['a', 'b'])

  const empty: number[] = []
  const seeded = toggleFilter(empty, 1)
  assert.notStrictEqual(seeded, empty)
  assert.deepEqual(seeded, [1])
})

test('null-detail solution result is display-safe end to end', () => {
  const firstSubmit = gradeSolution(knownScoring)
  assert.equal(firstSubmit.detail, null)
  assert.equal(optionReveal(firstSubmit), null)
  assert.equal(fillSummaryLine(firstSubmit), null)
  assert.equal(scoreLine(firstSubmit), '本题不自动评分')
  assert.equal(selfAssessedLine(firstSubmit.selfAssessedCorrect), null)

  const wireNullDetail = {
    correct: null,
    selfAssessedCorrect: null,
    detail: null,
    score: null,
    maxScore: 12,
    scoreStatus: 'none' as const,
    expected: null,
  }
  assert.equal(optionReveal(wireNullDetail), null)
  assert.equal(fillSummaryLine(wireNullDetail), null)
})

test('optionReveal builds reveal only from non-null perOption detail', () => {
  assert.equal(optionReveal(null), null)
  assert.equal(optionReveal({ detail: {}, expected: { kind: 'single', value: 'B' } }), null)
  assert.deepEqual(
    optionReveal({
      detail: { perOption: { A: true, B: true, C: false, D: false }, perBlank: null, perSub: null },
      expected: { kind: 'multiple', values: ['A', 'B'] },
    }),
    { perOption: { A: true, B: true, C: false, D: false }, expectedKeys: ['A', 'B'] },
  )
  assert.deepEqual(
    optionReveal({
      detail: { perOption: { A: true }, perBlank: null, perSub: null },
      expected: { kind: 'single', value: 'A' },
    }),
    { perOption: { A: true }, expectedKeys: ['A'] },
  )
  assert.deepEqual(
    optionReveal({ detail: { perOption: { A: true } }, expected: null }),
    { perOption: { A: true }, expectedKeys: [] },
  )
})

test('difficultyLabel marks estimates and still hides unmapped', () => {
  assert.equal(difficultyLabel(2, 'estimated'), '估算难度 2 / 3')
  assert.equal(difficultyLabel(3, 'estimated'), '估算难度 3 / 3')
  assert.equal(difficultyLabel(2, 'provided'), '难度 2 / 3')
  assert.equal(difficultyLabel(2), '难度 2 / 3')
  assert.equal(difficultyLabel(2, 'unmapped'), null)
  assert.equal(difficultyLabel(null, 'estimated'), null)
})
