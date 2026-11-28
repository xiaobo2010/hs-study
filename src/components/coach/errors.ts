const COACH_ERROR_TEXT: Record<string, string> = {
  coach_library_item_too_large: '这份资料超出了 AI 一次能读的量：课件会按摘要和节选引用，可以在问题里写清页码或段落再试；图片和记忆文件有大小上限，请换小一点的再点重试。',
  empty_response: '这次没有生成出内容，请再试一次。',
  rate_limited: '请求太频繁了，歇一会儿再点重试。',
  upstream_5xx: 'AI 服务暂时不稳定，请稍后点重试。',
  upstream_timeout: 'AI 这次想得有点久，超时了，请点重试。',
  quota_exhausted: '本月 AI 用量用完了，去账户页看看套餐，或等下个周期再试。',
  moderation_blocked: '这次内容没能通过安全检查，换个说法再试。',
  stream_truncated: '连接提前断开了，这条回复不完整，点重试重新生成。',
  stream_idle_timeout: 'AI 长时间没有新内容，已停止等待，点重试继续。',
  stream_headers_timeout: '等待 AI 服务响应超时，可能是前置工具调用太久或网络问题，请稍后点重试。',
  coach_request_in_progress: '这次请求仍在处理中，请稍后再点重试。',
  retry_unavailable: '这条历史回复缺少原始请求信息，请重新发送问题。',
  retry_not_latest: '这条回复之后已有新消息，请在当前对话中重新发送问题。',
  idempotency_key_conflict: '原始请求参数已发生变化，请重新发送问题。',
}

export function coachErrorText(code: string | undefined): string {
  if (!code) return ''
  return COACH_ERROR_TEXT[code] ?? ''
}
