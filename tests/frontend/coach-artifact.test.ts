import assert from 'node:assert/strict'
import test from 'node:test'
import { parseCoachArtifact } from '../../src/api/coach.js'

function artifact(overrides: Record<string, unknown> = {}, resultOverrides: Record<string, unknown> = {}) {
  return {
    type: 'web_sources',
    title: '网页来源',
    query: '引力波 论据',
    provider: 'tavily',
    searchedAt: '2026-11-27T00:00:00Z',
    fetchedAt: '2026-11-27T00:00:01Z',
    requestId: 'req-1',
    truncated: false,
    results: [
      {
        title: 'A',
        url: 'https://a.com/x',
        content: 'c',
        truncated: false,
        publishedDate: null,
        score: null,
        ...resultOverrides,
      },
    ],
    ...overrides,
  }
}

test('requestId=null 按缺省处理并放行', () => {
  const parsed = parseCoachArtifact(artifact({ requestId: null }))
  assert.ok(parsed)
  assert.equal(parsed!.type, 'web_sources')
  assert.ok(!('requestId' in parsed!) || (parsed as { requestId?: string }).requestId === undefined)
})

test('128 字 requestId 保留不截断', () => {
  const id = 'r'.repeat(128)
  const parsed = parseCoachArtifact(artifact({ requestId: id }))
  assert.ok(parsed)
  assert.equal((parsed as { requestId?: string }).requestId, id)
  assert.equal(parseCoachArtifact(artifact({ requestId: 'r'.repeat(129) })), null)
})

test('500 字查询放行', () => {
  const parsed = parseCoachArtifact(artifact({ query: 'q'.repeat(500) }))
  assert.ok(parsed)
})

test('2048 字 URL 型查询放行，2049 拒绝', () => {
  const query = `https://a.com/?p=${'u'.repeat(2031)}`
  assert.equal(query.length, 2048)
  const ok = parseCoachArtifact(artifact({ query }))
  assert.ok(ok)
  assert.equal(parseCoachArtifact(artifact({ query: 'u'.repeat(2049) })), null)
})

test('不安全 URL 结果仍整体拒绝', () => {
  assert.equal(parseCoachArtifact(artifact({}, { url: 'javascript:alert(1)' })), null)
  assert.equal(parseCoachArtifact(artifact({}, { url: 'https://localhost/a' })), null)
  assert.equal(parseCoachArtifact(artifact({}, { url: 'https://127.0.0.1/a' })), null)
  assert.equal(parseCoachArtifact(artifact({}, { url: 'https://user:pass@a.com/' })), null)
})

test('截断标记与空结果形状仍校验', () => {
  const parsed = parseCoachArtifact(artifact({ truncated: true }, { truncated: true }))
  assert.ok(parsed)
  assert.equal((parsed as { truncated: boolean }).truncated, true)
  assert.equal(parseCoachArtifact(artifact({ results: [] })), null)
  assert.equal(parseCoachArtifact(artifact({ truncated: 'yes' })), null)
})
