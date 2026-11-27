import { ApiError } from '../../api/client'

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)))
  return `${Number((bytes / 1024 ** index).toFixed(index > 1 ? 1 : 0))} ${units[index]}`
}

export function oversizeMessage(fileBytes: number, maxUploadMb: number): string {
  return `文件 ${formatFileSize(fileBytes)} 超过单文件上限 ${maxUploadMb} MB，请压缩或拆分`
}

export function describeUploadError(error: unknown, maxUploadMb?: number | null): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'storage_quota_exceeded':
        return '存储空间不足，请清理后重试'
      case 'courseware_too_large':
        return typeof maxUploadMb === 'number' && maxUploadMb > 0 ? `文件超过单文件上限 ${maxUploadMb} MB，请压缩或拆分` : '文件超过单文件上限，请压缩或拆分'
      case 'courseware_archive_too_large':
        return 'PPTX 展开过大，请删减后重传'
      case 'courseware_output_too_large':
        return '转换后过大，请减少页数'
      case 'courseware_too_many_pages':
        return '课件页数超过上限，请拆分后再上传。'
      case 'courseware_archive_bomb':
        return 'PPTX 压缩比异常，已拒绝'
      case 'courseware_empty_file':
        return '文件是空的，请重新选择。'
      case 'courseware_timeout':
        return '转码超时，请稍后重试'
      case 'http_413':
        return '代理限制 HTTP 413，请压缩或拆分'
      default:
        return error.message || '课件上传或转码失败，请重试。'
    }
  }
  return error instanceof Error ? error.message : '课件上传或转码失败，请重试。'
}
