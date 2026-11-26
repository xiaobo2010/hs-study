const COACH_ERROR_TEXT: Record<string, string> = {
  coach_library_item_too_large: '这份资料超出了 AI 一次能读的量：课件会按摘要和节选引用，可以在问题里写清页码或段落再试；图片和记忆文件有大小上限，请换小一点的再点重试。',
  empty_response: '这次没有生成出内容，请再试一次。',
  rate_limited: '请求太频繁了，歇一会儿再点重试。',
  upstream_5xx: 'AI 服务暂时不稳定，请稍后点重试。',
  upstream_timeout: 'AI 这次想得有点久，超时了，请点重试。',
  quota_exhausted: '本月 AI 用量用完了，去账户页看看套餐，或等下个周期再试。',
  moderation_blocked: '这次内容没能通过安全检查，换个说法再试。',
}

export function coachErrorText(code: string | undefined): string {
  if (!code) return ''
  return COACH_ERROR_TEXT[code] ?? ''
}
