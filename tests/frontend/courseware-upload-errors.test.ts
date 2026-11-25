import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiError } from '../../src/api/client'
import { describeUploadError, formatFileSize, oversizeMessage } from '../../src/components/courseware/uploadErrors'

test('上传前大小提示包含文件大小和账户上限', () => {
  assert.match(oversizeMessage(12 * 1024 * 1024, 10), /12 MB/)
  assert.match(oversizeMessage(12 * 1024 * 1024, 10), /10 MB/)
})

test('文件大小格式化按 1024 进位', () => {
  assert.equal(formatFileSize(0), '0 B')
  assert.equal(formatFileSize(1024), '1 KB')
  assert.equal(formatFileSize(1536 * 1024), '1.5 MB')
})

test('存储空间不足与单文件过大分开提示', () => {
  assert.match(describeUploadError(new ApiError('storage_quota_exceeded', 'quota', 413)), /空间不足/)
  const tooLarge = describeUploadError(new ApiError('courseware_too_large', 'too large', 413), 10)
  assert.match(tooLarge, /单个文件/)
  assert.match(tooLarge, /10 MB/)
})

test('压缩包、转码结果与页数超限分别提示', () => {
  assert.match(describeUploadError(new ApiError('courseware_archive_too_large', 'archive', 413)), /压缩包/)
  assert.match(describeUploadError(new ApiError('courseware_output_too_large', 'output', 413)), /转成 HTML/)
  assert.match(describeUploadError(new ApiError('courseware_too_many_pages', 'pages', 413)), /页数/)
})

test('前置代理 413 给通俗提示', () => {
  const message = describeUploadError(new ApiError('http_413', '请求失败（HTTP 413）', 413))
  assert.match(message, /代理/)
  assert.match(message, /HTTP 413/)
})

test('未知错误保留原始信息', () => {
  assert.equal(describeUploadError(new Error('boom')), 'boom')
  assert.match(describeUploadError(null), /上传或转码失败/)
})
