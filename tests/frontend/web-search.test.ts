import assert from 'node:assert/strict'
import test from 'node:test'
import {
  parseWebExtractResult,
  parseWebSearchResponse,
  safeWebUrl,
  HIT_CONTENT_MAX,
  EXTRACT_CONTENT_MAX,
} from '../../src/api/web-search.js'

test('safeWebUrl 只放行公共 http(s) 主机', () => {
  assert.equal(safeWebUrl('https://example.com/a'), 'https://example.com/a')
  assert.equal(safeWebUrl('http://example.com'), 'http://example.com/')
  assert.equal(safeWebUrl('javascript:alert(1)'), null)
  assert.equal(safeWebUrl('file:///etc/passwd'), null)
  assert.equal(safeWebUrl('https://user:pass@example.com/'), null)
  assert.equal(safeWebUrl('https://example.com\\@evil.com/'), null)
  assert.equal(safeWebUrl('https://localhost/a'), null)
  assert.equal(safeWebUrl('https://a.local/b'), null)
  assert.equal(safeWebUrl('https://intranet/'), null)
  assert.equal(safeWebUrl('https://127.0.0.1/'), null)
  assert.equal(safeWebUrl('https://[::1]/'), null)
  assert.equal(safeWebUrl('https://2130706433/'), null)
  assert.equal(safeWebUrl(123), null)
})

test('parseWebSearchResponse 要求完整形状', () => {
  assert.throws(() => parseWebSearchResponse(null))
  assert.throws(() => parseWebSearchResponse({}))
  assert.throws(() => parseWebSearchResponse({ query: 'q', searchedAt: 'now' }))
  assert.throws(() => parseWebSearchResponse({ query: '', searchedAt: 'now', results: [] }))
  assert.throws(() => parseWebSearchResponse({ query: 'q', searchedAt: '', results: [] }))
  const ok = parseWebSearchResponse({
    provider: 'tavily',
    query: '引力波',
    searchedAt: '2026-11-27T00:00:00Z',
    results: [
      { title: 'A', url: 'https://a.com/', content: 'x', publishedDate: null, score: null },
      { title: 'B', url: 'javascript:alert(1)', content: 'y', publishedDate: null, score: null },
    ],
  })
  assert.equal(ok.results.length, 1)
  assert.equal(ok.results[0]!.url, 'https://a.com/')
  assert.equal(ok.results[0]!.truncated, false)
  assert.equal(ok.results[0]!.publishedDate, null)
})

test('search 内容超界显式 truncated', () => {
  const long = 'a'.repeat(HIT_CONTENT_MAX + 10)
  const parsed = parseWebSearchResponse({
    query: 'q',
    searchedAt: 'now',
    results: [{ title: 'A', url: 'https://a.com/', content: long }],
  })
  assert.equal(parsed.results[0]!.content.length, HIT_CONTENT_MAX)
  assert.equal(parsed.results[0]!.truncated, true)
})

test('provider 正好上限内容且 truncated=true 时保留标记', () => {
  const exact = 'c'.repeat(HIT_CONTENT_MAX)
  const parsed = parseWebSearchResponse({
    query: 'q',
    searchedAt: 'now',
    results: [{ title: 'A', url: 'https://a.com/', content: exact, truncated: true }],
  })
  assert.equal(parsed.results[0]!.content.length, HIT_CONTENT_MAX)
  assert.equal(parsed.results[0]!.content, exact)
  assert.equal(parsed.results[0]!.truncated, true)
})

test('extract 标题可为空、内容超界 truncated', () => {
  const long = 'b'.repeat(EXTRACT_CONTENT_MAX + 5)
  const parsed = parseWebExtractResult({
    provider: 'tavily',
    title: '',
    url: 'https://a.com/x',
    content: long,
    fetchedAt: '2026-11-27T00:00:00Z',
    truncated: false,
  })
  assert.equal(parsed.title, '')
  assert.equal(parsed.content.length, EXTRACT_CONTENT_MAX)
  assert.equal(parsed.truncated, true)
  assert.throws(() => parseWebExtractResult({ title: 't', url: 'https://[::1]/', content: '', fetchedAt: 'now' }))
  assert.throws(() => parseWebExtractResult({ title: 't', url: 'https://a.com/', content: '' }))
})
