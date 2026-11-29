import assert from 'node:assert/strict'
import test from 'node:test'
import { coachErrorText, coachToolErrorText } from '../../src/components/coach/errors'

test('Coach transport errors receive actionable localized copy', () => {
  assert.match(coachErrorText('stream_headers_timeout'), /响应超时/)
  assert.match(coachErrorText('AI_QUOTA_UNAVAILABLE'), /用量/)
  assert.match(coachErrorText('AI_QUOTA_EXCEEDED'), /用量已用完/)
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
