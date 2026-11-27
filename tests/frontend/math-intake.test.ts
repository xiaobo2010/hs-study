import assert from 'node:assert/strict'
import test from 'node:test'
import {
  answerLooksUnknown,
  applyBlockedReason,
  applySourceLicense,
  buildAiRequest,
  canApply,
  canOverwriteEditor,
  captureSelectionIssue,
  draftEditable,
  editorFingerprint,
  formatValue,
  metadataGaps,
  newRevision,
  normalizeIntakeUrl,
  normalizeMathSource,
  OCR_ERROR_NONE,
  ocrErrorClear,
  ocrErrorFor,
  ocrErrorSet,
  parseRecordsText,
  pendingFigureCount,
  previewIsStale,
  reasoningPayload,
  recordAnswerView,
  recordExplanationView,
  recordGaps,
  recordSourceView,
  recordSummary,
  revisionValid,
  serializeRecords,
  submissionStateLabel,
  submitBlockedReason,
  upsertById,
  uploadSizeIssue,
  valuePreview,
  withdrawBlockedReason,
  type RawQuestionRecord,
} from '../../src/views/math/mathIntake.js'

test('RAW 题目记录保持下划线字段名并可往返编辑', () => {
  const raw = JSON.stringify([
    {
      source_key: 'gaokao-math:2024:new-1:q01',
      difficulty: null,
      verification_status: 'pending',
      stem: {
        question_format: 'single_choice',
        title: '题一',
        text: '已知 \\(a=1\\)，则 \\(a+1=\\)（\\quad）',
        needs_review: true,
        scoring: { max_score: null, rule_known: false },
        source: { repo_commit: null, revision: '20261127153000' },
      },
      answer: null,
      explanation: null,
      knowledge_point_ids: [],
    },
  ])
  const parsed = parseRecordsText(raw)
  assert.equal(parsed.ok, true)
  if (!parsed.ok) return
  const record = parsed.records[0] as Record<string, unknown>
  assert.equal(record.source_key, 'gaokao-math:2024:new-1:q01')
  assert.equal(record.sourceKey, undefined)
  assert.equal(record.verification_status, 'pending')
  const stem = record.stem as Record<string, unknown>
  assert.equal(stem.question_format, 'single_choice')
  assert.equal(stem.questionFormat, undefined)
  const source = stem.source as Record<string, unknown>
  assert.equal(source.repo_commit, null)
  assert.equal(source.repoCommit, undefined)
  const round = parseRecordsText(serializeRecords(parsed.records))
  assert.equal(round.ok, true)
  if (round.ok) assert.deepEqual(round.records, parsed.records)
})

test('解析失败时报错且不给部分结果，原文可保留', () => {
  const broken = parseRecordsText('[{"source_key": "a"},')
  assert.equal(broken.ok, false)
  if (!broken.ok) assert.match(broken.message, /JSON 语法错误/)
  assert.equal(parseRecordsText('{"source_key": "a"}').ok, false)
  assert.equal(parseRecordsText('[1]').ok, false)
  assert.equal(parseRecordsText('[null]').ok, false)
  const empty = parseRecordsText('   ')
  assert.equal(empty.ok, true)
  if (empty.ok) assert.deepEqual(empty.records, [])
})

test('预览绑定草稿版本，草稿或目标题库一变就过期', () => {
  const preview = { draft_id: 1, version: 2, preview_token: 'token' }
  assert.equal(previewIsStale(preview, { id: 1, version: 2 }), false)
  assert.equal(previewIsStale(preview, { id: 1, version: 3 }), true)
  assert.equal(previewIsStale(preview, { id: 2, version: 2 }), true)
  assert.equal(previewIsStale(null, { id: 1, version: 2 }), true)
})

test('写入按钮按站长、校验、未保存、预览新鲜度与勾选逐项把关', () => {
  const base = {
    isOwner: true,
    mockMode: false,
    confirmChecked: true,
    unsaved: false,
    reportValid: true,
    preview: { draft_id: 1, version: 1, preview_token: 'token' },
    draft: { id: 1, version: 1 },
  }
  assert.equal(canApply(base), true)
  assert.equal(applyBlockedReason(base), null)
  assert.equal(canApply({ ...base, isOwner: false }), false)
  assert.equal(applyBlockedReason({ ...base, isOwner: false }), '只有站长可以写入公共题库')
  assert.equal(canApply({ ...base, confirmChecked: false }), false)
  assert.equal(applyBlockedReason({ ...base, confirmChecked: false }), '请先勾选核对确认')
  assert.equal(canApply({ ...base, unsaved: true }), false)
  assert.equal(applyBlockedReason({ ...base, unsaved: true }), '草稿有未保存的修改，先保存再校验')
  assert.equal(canApply({ ...base, reportValid: false }), false)
  assert.equal(canApply({ ...base, reportValid: null }), false)
  assert.equal(applyBlockedReason({ ...base, reportValid: null }), '先完成校验预览')
  assert.equal(canApply({ ...base, mockMode: true }), false)
  assert.equal(applyBlockedReason({ ...base, mockMode: true }), '演示模式不写入题库')
  const stale = { ...base, draft: { id: 1, version: 2 } }
  assert.equal(canApply(stale), false)
  assert.equal(applyBlockedReason(stale), '预览已过期，请重新校验')
  const noToken = { ...base, preview: { draft_id: 1, version: 1, preview_token: null } }
  assert.equal(canApply(noToken), false)
})

test('许可未知允许整理草稿，但缺口提示要求入库前补授权', () => {
  const meta = { license: null, permission_evidence: '', year: 2024, paper: 'new-2', revision: '20261127153000' }
  const gaps = metadataGaps(meta)
  assert.equal(gaps.length, 2)
  assert.ok(gaps.some((gap) => gap.includes('授权许可未知')))
  assert.ok(gaps.some((gap) => gap.includes('授权依据')))
  assert.deepEqual(metadataGaps({ ...meta, license: 'CC BY 4.0', permission_evidence: '页面标注 CC BY 4.0' }), [])
  assert.ok(metadataGaps({ ...meta, license: 'CC BY 4.0' }).length > 0)
  assert.ok(metadataGaps({ ...meta, paper: 'New 2' }).length > 0)
  assert.ok(metadataGaps({ ...meta, revision: '' }).length > 0)
})

test('链接沿用公开 http(s) 语法校验', () => {
  assert.equal(normalizeIntakeUrl('https://example.com/a'), 'https://example.com/a')
  assert.equal(normalizeIntakeUrl('http://localhost/x'), null)
  assert.equal(normalizeIntakeUrl('javascript:alert(1)'), null)
  assert.equal(normalizeIntakeUrl('file:///etc/passwd'), null)
})

test('修订号默认取当前时间戳并符合格式', () => {
  const revision = newRevision(new Date(2026, 10, 27, 15, 30, 5))
  assert.equal(revision, '20261127153005')
  assert.equal(revisionValid(revision), true)
  assert.equal(revisionValid(''), false)
  assert.equal(revisionValid('-bad'), false)
})

test('未知答案、分值、难度和待补图形如实标注', () => {
  const record: RawQuestionRecord = {
    source_key: 'gaokao-math:2024:new-1:q17',
    difficulty: null,
    answer: null,
    stem: {
      question_format: 'solution',
      title: '题十七',
      needs_review: true,
      scoring: { max_score: null, rule_known: false },
      figures: [{ status: 'pending' }],
    },
  }
  const summary = recordSummary(record)
  assert.equal(summary.format, '解答题')
  assert.equal(summary.gaps.answer, true)
  assert.equal(summary.gaps.score, true)
  assert.equal(summary.gaps.difficulty, true)
  assert.equal(summary.gaps.figure, true)
  const tags = recordGaps(summary)
  assert.ok(tags.includes('答案未知'))
  assert.ok(tags.includes('分值待定'))
  assert.ok(tags.includes('图待补'))
  assert.ok(tags.includes('待复核'))
  const complete: RawQuestionRecord = {
    ...record,
    answer: { kind: 'solution', subanswers: [{ label: '1', text: 'x=1' }] },
    difficulty: 2,
    stem: {
      question_format: 'solution',
      title: '题十七',
      needs_review: false,
      difficulty_status: 'estimated',
      scoring: { max_score: 12, rule_known: true },
      figures: [{ status: 'ready' }],
    },
  }
  const completeSummary = recordSummary(complete)
  assert.deepEqual(completeSummary.gaps, { answer: false, score: false, difficulty: false, figure: false })
  assert.equal(completeSummary.estimatedDifficulty, true)
  assert.ok(recordGaps(completeSummary).includes('难度为估算'))
})

test('AI 提示词写清目标与不写库边界', () => {
  const prompt = buildAiRequest({ goal: '补 2024 新高考 I 卷解析', year: 2024, paper: 'new-1', license: null })
  assert.match(prompt, /补 2024 新高考 I 卷解析/)
  assert.match(prompt, /2024/)
  assert.match(prompt, /不要直接写入公共题库/)
  assert.equal(formatValue(null), '（空）')
  assert.equal(formatValue('  '), '（空）')
})

test('来源快照列表按 id 去重替换，不重复键', () => {
  const items = [{ id: 1, v: 'a' }, { id: 2, v: 'b' }]
  const replaced = upsertById(items, { id: 2, v: 'c' })
  assert.deepEqual(replaced.map((item) => item.id), [1, 2])
  assert.equal(replaced[1].v, 'c')
  assert.equal(items[1].v, 'b')
  const added = upsertById(items, { id: 3, v: 'd' })
  assert.deepEqual(added.map((item) => item.id), [3, 1, 2])
})

test('整理勾选上限与上传大小上限给出明确提示', () => {
  assert.equal(captureSelectionIssue(0), '先勾选至少一个来源快照。')
  assert.equal(captureSelectionIssue(3), null)
  assert.match(captureSelectionIssue(4) ?? '', /最多带 3 个快照/)
  assert.equal(uploadSizeIssue('ok.png', 8 * 1024 * 1024), null)
  assert.match(uploadSizeIssue('大文件.pdf', 8 * 1024 * 1024 + 1) ?? '', /大文件\.pdf 超过 8 MiB 上限/)
})

test('保存响应只在编辑未再改动时覆盖输入框', () => {
  const parts = { title: 't', revision: 'r', notes: '', recordsText: '[]', captureIds: [3, 1] }
  const fingerprint = editorFingerprint(parts)
  assert.equal(fingerprint, editorFingerprint({ ...parts, captureIds: [1, 3] }))
  assert.notEqual(fingerprint, editorFingerprint({ ...parts, recordsText: '[] ' }))
  const snapshot = { epoch: 1, draftId: 7, fingerprint }
  assert.equal(canOverwriteEditor(snapshot, { epoch: 1, draftId: 7, fingerprint }), true)
  assert.equal(canOverwriteEditor(snapshot, { epoch: 2, draftId: 7, fingerprint }), false)
  assert.equal(canOverwriteEditor(snapshot, { epoch: 1, draftId: 8, fingerprint }), false)
  assert.equal(canOverwriteEditor(snapshot, { epoch: 1, draftId: 7, fingerprint: 'changed' }), false)
})

test('差异与来源值预览短摘要可截断，完整数据保留', () => {
  const long = valuePreview('a'.repeat(200))
  assert.equal(long.truncated, true)
  assert.equal(long.short.length, 81)
  assert.equal(long.full, 'a'.repeat(200))
  assert.equal(valuePreview(null).full, '（空）')
  assert.match(valuePreview({ b: 1 }).full, /"b": 1/)
})

test('答案与解析按题型读出可读行，坏数据不炸', () => {
  const single = recordAnswerView({ answer: { kind: 'single', value: 'B' } })
  assert.deepEqual(single?.lines, [{ label: '答案', text: 'B' }])
  const fill = recordAnswerView({ answer: { kind: 'fill', blanks: [['2'], ['3', '3.0']] } })
  assert.deepEqual(fill?.lines, [
    { label: '第 1 空', text: '2' },
    { label: '第 2 空', text: '3 或 3.0' },
  ])
  const solution = recordAnswerView({ answer: { kind: 'solution', subanswers: [{ label: '1', text: 'x=2' }], final: '4' } })
  assert.deepEqual(solution?.lines, [
    { label: '（1）', text: 'x=2' },
    { label: '最终结果', text: '4' },
  ])
  assert.equal(recordAnswerView({ answer: null }), null)
  assert.equal(recordAnswerView({}), null)
  assert.equal(recordAnswerView({ answer: 'oops' }), null)
  assert.deepEqual(recordAnswerView({ answer: { kind: 'single' } })?.lines, [])
  const explanation = recordExplanationView({ explanation: { text: '由题意', solution_latex: 'x=1' } })
  assert.equal(explanation?.text, '由题意')
  assert.equal(explanation?.solutionLatex, 'x=1')
  assert.equal(recordExplanationView({ explanation: null }), null)
  assert.equal(recordExplanationView({ explanation: { text: '  ', solution_latex: '' } })?.text, null)
})

test('来源许可依据如实读取，缺失显示为空', () => {
  const source = recordSourceView({
    stem: { source: { url: 'https://example.com/a', license: null, permission_evidence: '  ', repo_commit: 'abc', year: 2024 } },
  })
  assert.equal(source.url, 'https://example.com/a')
  assert.equal(source.license, null)
  assert.equal(source.permissionEvidence, null)
  assert.equal(source.repoCommit, 'abc')
  assert.equal(recordSourceView({}).raw, '{}')
  assert.equal(recordSourceView({ stem: {} }).url, null)
})

test('RAW 来源链接只把安全 URL 当链接，其余仅文本', () => {
  const evil = recordSourceView({ stem: { source: { url: 'javascript:alert(1)' } } })
  assert.equal(evil.url, 'javascript:alert(1)')
  assert.equal(evil.urlHref, null)
  const safe = recordSourceView({ stem: { source: { url: 'https://example.com/a' } } })
  assert.equal(safe.urlHref, 'https://example.com/a')
  const local = recordSourceView({ stem: { source: { url: 'http://localhost/x' } } })
  assert.equal(local.url, 'http://localhost/x')
  assert.equal(local.urlHref, null)
  const junk = recordSourceView({ stem: { source: { url: 'not a url' } } })
  assert.equal(junk.url, 'not a url')
  assert.equal(junk.urlHref, null)
})

test('OCR 错误文案只加一个前缀', () => {
  const errorText = (message: string) => message.startsWith('识别失败') ? message : `识别失败：${message}`
  assert.equal(errorText('识别失败：额度不足'), '识别失败：额度不足')
  assert.equal(errorText('AI_QUOTA_EXCEEDED'), '识别失败：AI_QUOTA_EXCEEDED')
})

test('选项 LaTeX 仅在缺少定界符时包装并规范空集命令', () => {
  assert.equal(normalizeMathSource('\\mathbb{Q}'), '\\(\\mathbb{Q}\\)')
  assert.equal(normalizeMathSource('\\varnothing'), '\\(\\emptyset\\)')
  assert.equal(normalizeMathSource('\\(\\mathbb{Z}\\)'), '\\(\\mathbb{Z}\\)')
  assert.equal(normalizeMathSource('普通文字'), '普通文字')
})

test('答案未知如实判定：空值/空数组/无效即未知，解答有小问或参照解析不算缺', () => {
  assert.equal(answerLooksUnknown({ answer: { kind: 'single', value: null } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'single', value: 'A' } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'multiple', values: [] } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'multiple', values: null } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'multiple', values: ['', '  '] } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'multiple', values: ['A'] } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'fill', blanks: [] } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'fill', blanks: null } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'fill', blanks: [[''], []] } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'fill', blanks: [['2']] } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution', final: null, subanswers: [{ label: '1', text: 'x=1' }] } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution', final: '4', subanswers: [] } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution' }, explanation: { text: '对照解析自评' } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution' }, explanation: { solution_latex: 'x=1' } }), false)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution' } }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'solution' }, explanation: { text: '  ' } }), true)
  assert.equal(answerLooksUnknown({ answer: 'oops' }), true)
  assert.equal(answerLooksUnknown({ answer: { kind: 'unknown' } }), true)
  assert.equal(answerLooksUnknown({}), true)
})

test('图形缺口递归统计题干/选项/解析，全 ready 不算缺', () => {
  const mixed: RawQuestionRecord = {
    stem: {
      question_format: 'single_choice',
      figures: [{ status: 'ready' }],
      options: [{ key: 'A', text: 'a', figure: { status: 'pending' } }],
    },
    explanation: { text: '解析', figures: [{ status: 'missing' }] },
  }
  assert.equal(pendingFigureCount(mixed), 2)
  assert.equal(recordSummary(mixed).gaps.figure, true)
  const allReady: RawQuestionRecord = {
    stem: {
      question_format: 'solution',
      figures: [{ status: 'ready' }],
      options: [{ key: 'A', figure: { status: 'ready' } }],
    },
    explanation: { text: 'x', figures: [{ status: 'ready' }] },
  }
  assert.equal(pendingFigureCount(allReady), 0)
  assert.equal(recordSummary(allReady).gaps.figure, false)
  assert.equal(pendingFigureCount({ stem: {} }), 0)
  assert.equal(recordSummary({ stem: {} }).gaps.figure, false)
})

test('推理载镜像共享模型能力，不发冲突组合', () => {
  const toggle = { model: 'demo-reasoner', hasThinkingToggle: true, effortSelectable: true, reasoningEnabled: true, reasoningEffort: 'high' }
  assert.deepEqual(reasoningPayload(toggle), { model: 'demo-reasoner', reasoning_enabled: true, reasoning_effort: 'high' })
  assert.deepEqual(reasoningPayload({ ...toggle, reasoningEnabled: false }), { model: 'demo-reasoner', reasoning_enabled: false })
  const reasoningOnly = { model: 'r1', hasThinkingToggle: false, effortSelectable: true, reasoningEnabled: false, reasoningEffort: 'high' }
  assert.deepEqual(reasoningPayload(reasoningOnly), { model: 'r1', reasoning_effort: 'high' })
  assert.deepEqual(reasoningPayload({ model: '', hasThinkingToggle: false, effortSelectable: false, reasoningEnabled: true, reasoningEffort: 'stale' }), {})
  assert.deepEqual(reasoningPayload({ ...toggle, effortSelectable: false, reasoningEffort: 'high' }), { model: 'demo-reasoner', reasoning_enabled: true })
})

test('OCR 错误归属单快照：只挂目标卡、清自己的、不碰别卡', () => {
  const failed = ocrErrorSet(103, 'fixture 图片无法解析')
  assert.equal(ocrErrorFor(failed, 103), 'fixture 图片无法解析')
  assert.equal(ocrErrorFor(failed, 102), null)
  assert.equal(ocrErrorFor(failed, 104), null)
  assert.equal(ocrErrorFor(failed, 101), null)
  assert.equal(ocrErrorClear(failed, 102), failed)
  assert.equal(ocrErrorClear(failed, 104), failed)
  assert.deepEqual(ocrErrorClear(failed, 103), OCR_ERROR_NONE)
  assert.deepEqual(ocrErrorSet(103, '   '), OCR_ERROR_NONE)
  const second = ocrErrorClear(ocrErrorSet(103, 'A'), 103)
  const third = ocrErrorSet(103, ocrErrorFor(ocrErrorSet(103, 'B'), 103) ?? '')
  assert.equal(second.capture_id, null)
  assert.equal(third.message, 'B')
})

test('提交复核状态：默认私有、已交站长、站长已接收', () => {
  assert.equal(submissionStateLabel({ submitted_at: null, review_draft_id: null }), null)
  assert.equal(submissionStateLabel({ submitted_at: '2026-11-27T16:00:00Z', review_draft_id: null }), '已交站长')
  assert.equal(submissionStateLabel({ submitted_at: '2026-11-27T16:00:00Z', review_draft_id: 9 }), '站长已接收')
  assert.equal(draftEditable({ submitted_at: null }), true)
  assert.equal(draftEditable({ submitted_at: '2026-11-27T16:00:00Z' }), false)
  assert.equal(draftEditable({ submitted_at: null, review_draft_id: 9 }), true)
})

test('撤回只在被接收前可行，接收后明示不代表公开发布', () => {
  assert.equal(withdrawBlockedReason({ submitted_at: null, review_draft_id: null }), '这份草稿还没提交复核。')
  assert.equal(withdrawBlockedReason({ submitted_at: '2026-11-27T16:00:00Z', review_draft_id: null }), null)
  assert.equal(withdrawBlockedReason({ submitted_at: '2026-11-27T16:00:00Z', review_draft_id: 3 }), '站长已接收，无法撤回；这不代表已公开发布。')
})

test('提交需勾选共享同意，未保存先保存', () => {
  const base = { submitted: false, dirty: false, confirmChecked: true }
  assert.equal(submitBlockedReason(base), null)
  assert.equal(submitBlockedReason({ ...base, confirmChecked: false }), '请先勾选同意交给站长复核')
  assert.equal(submitBlockedReason({ ...base, dirty: true }), '草稿有未保存的修改，先保存再提交。')
  assert.equal(submitBlockedReason({ ...base, submitted: true }), '已提交，等待站长接收。')
})

test('统一补充授权只写许可与依据，其余字段原样保留', () => {
  const records: RawQuestionRecord[] = [
    {
      source_key: 'gaokao-math:2024:new-1:q01',
      difficulty: null,
      stem: {
        question_format: 'fill_blank',
        title: '题一',
        source: {
          year: 2024,
          paper: 'new-1',
          number: 1,
          revision: '20261127153000',
          repo_commit: null,
          license: null,
          permission_evidence: null,
          content_hash: 'sha256:abc',
        },
        scoring: { max_score: null, strategy: 'per_blank', rule_known: false },
      },
    },
    { source_key: 'bad', stem: 'oops' as unknown as RawQuestionRecord['stem'] },
  ]
  const next = applySourceLicense(records, { license: 'CC BY 4.0', permission_evidence: '  页面标注 CC BY 4.0  ' })
  assert.equal(next.length, 2)
  const nextStem = next[0].stem as Record<string, unknown>
  const nextSource = nextStem.source as Record<string, unknown>
  assert.equal(nextSource.license, 'CC BY 4.0')
  assert.equal(nextSource.permission_evidence, '页面标注 CC BY 4.0')
  assert.equal(nextSource.repo_commit, null)
  assert.equal(nextSource.content_hash, 'sha256:abc')
  assert.equal(nextSource.revision, '20261127153000')
  assert.equal(nextStem.question_format, 'fill_blank')
  assert.equal(next[0].difficulty, null)
  assert.deepEqual(next[1], records[1])
  const originalSource = (records[0].stem as Record<string, unknown>).source as Record<string, unknown>
  assert.equal(originalSource.license, null)
  assert.equal(originalSource.permission_evidence, null)
})
