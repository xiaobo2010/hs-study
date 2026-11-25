import { ApiError } from '../../api/client'

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)))
  return `${Number((bytes / 1024 ** index).toFixed(index > 1 ? 1 : 0))} ${units[index]}`
}

export function oversizeMessage(fileBytes: number, maxUploadMb: number): string {
  return `文件 ${formatFileSize(fileBytes)} 超过当前账户单文件上限 ${maxUploadMb} MB，请压缩或拆分后再上传。`
}

export function describeUploadError(error: unknown, maxUploadMb?: number | null): string {
  const limit = typeof maxUploadMb === 'number' && maxUploadMb > 0 ? `（当前账户单文件上限 ${maxUploadMb} MB）` : ''
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'storage_quota_exceeded':
        return '账户存储空间不足，请先清理已上传的课件或文件，再重新上传。'
      case 'courseware_too_large':
        return `单个文件超过账户允许的大小${limit}，请压缩或拆分后再传。`
      case 'courseware_archive_too_large':
        return 'PPTX 内部压缩包展开后过大，请删减图片、嵌入对象或拆分后另存再传。'
      case 'courseware_output_too_large':
        return '课件转成 HTML 后体积过大，请减少页数或压缩图片后重试。'
      case 'courseware_too_many_pages':
        return '课件页数超过上限，请拆分后再上传。'
      case 'courseware_archive_bomb':
        return 'PPTX 压缩比异常，已拒绝处理，请重新导出后再传。'
      case 'courseware_empty_file':
        return '文件是空的，请重新选择。'
      case 'courseware_timeout':
        return '课件转码超时，请稍后重试或减少页数。'
      case 'http_413':
        return '上传请求被服务器前置代理拦下（HTTP 413），文件可能超过代理允许的大小；请压缩或拆分后重试，或联系管理员调整上传限制。'
      default:
        return error.message || '课件上传或转码失败，请重试。'
    }
  }
  return error instanceof Error ? error.message : '课件上传或转码失败，请重试。'
}
