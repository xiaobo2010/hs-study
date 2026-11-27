import assert from 'node:assert/strict'
import test from 'node:test'
import { parseCoachArtifact, parseCoachArtifacts } from '../../src/api/coach.js'

const capture = {
  type: 'web_capture',
  title: '已保存的私有原文',
  captureId: 11,
  url: 'https://example.com/paper.pdf',
  mime: 'application/pdf',
  sha256: 'a'.repeat(64),
  textLength: 80000,
  extractionStatus: 'ready',
  truncated: true,
}

const draft = {
  type: 'math_bank_draft',
  title: '合成候选题',
  draftId: 19,
  recordCount: 3,
  status: 'draft',
}

test('下载快照和候选卡片经过持久化解析后保持身份与状态', () => {
  assert.deepEqual(parseCoachArtifacts(JSON.parse(JSON.stringify([capture, draft]))), [capture, draft])
  assert.deepEqual(parseCoachArtifact({ ...capture, url: null, extractionStatus: 'needs_ocr' }), {
    ...capture, url: null, extractionStatus: 'needs_ocr',
  })
})

test('快照不接受伪造下载路径、不安全 URL 或非法尺寸', () => {
  for (const patch of [
    { captureId: -1 }, { captureId: 1.5 }, { url: 'file:///etc/passwd' },
    { url: 'https://127.0.0.1/paper' }, { sha256: 'unknown' },
    { mime: 'image/svg+xml' }, { textLength: 80001 }, { textLength: -1 },
    { downloadUrl: 'https://example.com/steal' }, { extractionStatus: 'verified' },
    { truncated: 'yes' },
  ]) assert.equal(parseCoachArtifact({ ...capture, ...patch }), null)
})

test('候选不把模型的成功声明、数量溢出或任意目标作为有效卡片', () => {
  for (const patch of [
    { draftId: 0 }, { draftId: Number.MAX_SAFE_INTEGER + 1 },
    { recordCount: 0 }, { recordCount: 21 }, { status: 'verified' },
    { reviewUrl: 'https://example.com/foreign-draft' },
  ]) assert.equal(parseCoachArtifact({ ...draft, ...patch }), null)
  assert.equal(parseCoachArtifacts([capture, capture, draft]).length, 2)
})
