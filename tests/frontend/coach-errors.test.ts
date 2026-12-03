import assert from 'node:assert/strict'
import test from 'node:test'
import { coachErrorText, coachToolErrorText } from '../../src/components/coach/errors'

test('Coach transport errors receive actionable localized copy', () => {
  assert.match(coachErrorText('stream_headers_timeout'), /响应超时/)
  assert.match(coachErrorText('AI_QUOTA_UNAVAILABLE'), /无法确认.*额度/)
  assert.match(coachErrorText('AI_QUOTA_EXCEEDED'), /额度不足/)
  assert.match(coachErrorText('idempotency_in_progress'), /处理中/)
  assert.match(coachErrorText('idempotency_store_unavailable'), /无法确认请求结果/)
  assert.match(coachErrorText('AI_UPSTREAM_TIMEOUT'), /超时/)
  assert.match(coachErrorText('coach_session_full'), /消息上限/)
  assert.match(coachErrorText('coach_internal_error'), /请求编号/)
  assert.match(coachErrorText('AI_TOOLS_UNSUPPORTED'), /工具/)
  assert.match(coachErrorText('AI_REASONING_UNSUPPORTED'), /推理设置/)
  assert.match(coachErrorText('unrecognized_backend_code'), /请求编号/)
})

test('tool failures use safe operation guidance without echoing raw backend codes', () => {
  assert.match(coachToolErrorText('tool_timeout'), /超时/)
  assert.match(coachToolErrorText('WEB_FETCH_TIMEOUT'), /抓取超时/)
  assert.equal(coachToolErrorText('unexpected_internal_error'), '操作未完成，AI 会在回复中说明')
})

const NEW_LEARNING_TOOL_CODES = [
  'mistake_not_found',
  'mistake_context_not_found',
  'library_kind_invalid',
  'math_question_not_found',
  'asset_not_attached',
  'asset_not_found',
  'asset_ocr_unsupported',
  'asset_ocr_budget_exhausted',
  'reference_chunk_not_retrieved',
  'reference_radius_invalid',
  'reference_context_budget_exhausted',
  'reference_chunk_not_found',
  'math_result_out_of_range',
  'math_too_many_variables',
  'math_invalid_variable',
  'math_domain_error',
  'math_unknown_variable',
  'math_division_by_zero',
  'math_invalid_tolerance',
  'invalid_expression',
  'invalid_expression_name',
  'invalid_expression_length',
  'invalid_expression_number',
  'invalid_expression_call',
  'expression_too_complex',
  'ASSET_NOT_FOUND',
  'AI_UNSUPPORTED_MEDIA',
  'AI_OCR_IMAGE_TOO_LARGE',
  'AI_OCR_NO_TEXT',
  'AI_NO_PROVIDER',
  'AI_MODEL_UNAVAILABLE',
  'AI_MODEL_NOT_BOUND',
  'AI_MODEL_NOT_ALLOWED',
  'AI_UPSTREAM_TIMEOUT',
  'AI_UPSTREAM_UNAVAILABLE',
  'AI_UPSTREAM_ERROR',
  'AI_UPSTREAM_REJECTED',
  'AI_UPSTREAM_RATE_LIMITED',
  'AI_RATE_LIMITED',
  'AI_QUOTA_EXCEEDED',
  'AI_QUOTA_UNAVAILABLE',
] as const

test('新增学习工具与识别错误码给出可读说明，且不回显原始错误码', () => {
  for (const code of NEW_LEARNING_TOOL_CODES) {
    const text = coachToolErrorText(code)
    assert.notEqual(text, '操作未完成，AI 会在回复中说明', `${code} 需要专用说明`)
    assert.ok(!text.includes(code), `${code} 不得原样展示`)
  }
  assert.match(coachToolErrorText('mistake_not_found'), /错题/)
  assert.match(coachToolErrorText('asset_ocr_budget_exhausted'), /识别/)
  assert.match(coachToolErrorText('math_division_by_zero'), /0/)
  assert.match(coachToolErrorText('reference_chunk_not_retrieved'), /检索/)
  assert.match(coachToolErrorText('AI_OCR_IMAGE_TOO_LARGE'), /图片/)
})
