const COACH_ERROR_TEXT: Record<string, string> = {
  coach_library_item_too_large: '这份资料超出了 AI 一次能读的量：课件会按摘要和节选引用，可以在问题里写清页码或段落再试；图片和记忆文件有大小上限，请换小一点的再点重试。',
  empty_response: '这次没有生成出内容，请再试一次。',
  rate_limited: '请求太频繁了，歇一会儿再点重试。',
  moderation_blocked: '这次内容没能通过安全检查，换个说法再试。',
  stream_truncated: '连接提前断开了，这条回复不完整，点重试重新生成。',
  stream_idle_timeout: 'AI 长时间没有新内容，已停止等待，点重试继续。',
  stream_headers_timeout: '等待 AI 服务响应超时，可能是前置工具调用太久或网络问题，请稍后点重试。',
  coach_request_in_progress: '这次请求仍在处理中，请稍后再点重试。',
  retry_unavailable: '这条历史回复缺少原始请求信息，请重新发送问题。',
  retry_not_latest: '这条回复之后已有新消息，请在当前对话中重新发送问题。',
  idempotency_key_conflict: '原始请求参数已发生变化，请重新发送问题。',
  coach_request_superseded: '这条请求已被新的请求替代，请查看最新回复。',
  coach_request_removed: '这条请求对应的消息已不存在，请重新发送问题。',
  AI_TOOLS_UNSUPPORTED: '当前 AI 模型暂不支持学习工具，已尝试仅用对话内容回答；可以更换模型后重试。',
  AI_NO_MODEL_CONFIGURED: '当前没有可用的 AI 模型，请稍后再试。',
  AI_MODEL_NOT_ALLOWED: '当前模型暂不可用，请更换模型后重试。',
  AI_MODEL_NOT_BOUND: '当前模型服务配置暂不可用，请稍后重试。',
  AI_REASONING_UNSUPPORTED: '当前模型不支持所选推理设置，请调整设置后重试。',
  AI_UPSTREAM_RATE_LIMITED: 'AI 服务请求过于频繁，请稍后重试。',
  AI_UPSTREAM_REJECTED: 'AI 服务暂时拒绝了请求，请检查模型设置或稍后重试。',
  coach_internal_error: '服务内部暂时出错，请稍后重试；如果反复出现，请提供请求编号。',
  plan_required: '当前模型需要更高的账户方案，请切换可用模型。',
  AI_QUOTA_EXCEEDED: '本月 AI 用量已用完，请查看账户方案或等下个周期再试。',
  AI_RATE_LIMITED: '请求太频繁了，请稍候片刻再试。',
  AI_UPSTREAM_ERROR: 'AI 服务返回异常，请稍后重试；若反复出现，请提供请求编号。',
  AI_UPSTREAM_TIMEOUT: 'AI 服务响应超时，请稍后重试。',
  AI_UPSTREAM_UNAVAILABLE: 'AI 服务暂时不可用，请稍后重试。',
  AI_BAD_REQUEST: '请求内容或设置不符合要求，请检查后重试。',
  AI_NO_PROVIDER: '当前没有可用的 AI 服务，请稍后再试。',
  AI_MODEL_REQUIRED: '尚未选择可用模型，请重新选择后重试。',
  AI_QUOTA_UNAVAILABLE: '暂时无法确认 AI 用量，请稍后重试；没有扣除本次用量。',
  coach_session_full: '这个会话已达到消息上限，请新建会话后继续。',
  coach_model_unavailable: '当前模型暂不可用，请更换模型后重试。',
  coach_reasoning_conflict: '当前模型不支持所选推理组合，请调整设置后重试。',
  coach_reasoning_unsupported: '当前模型不支持所选推理设置，请调整设置后重试。',
}

const COACH_TOOL_ERROR_TEXT: Record<string, string> = {
  tool_timeout: '执行超时',
  tool_failed: '执行失败',
  tool_not_allowed: '当前操作不可用',
  tool_call_id_reused: '工具请求冲突',
  invalid_tool_arguments: '参数不符合要求',
  web_search_unavailable: '搜索服务暂不可用',
  web_search_failed: '搜索失败，请稍后重试',
  web_search_bad_response: '搜索服务返回异常结果',
  web_extract_failed: '网页正文读取失败',
  search_disabled: '联网搜索未开启',
  memory_disabled: '个人记忆未开启',
  memory_not_found: '这条个人记忆已不可用',
  math_proposal_tool_budget_exhausted: '本轮候选数量已达上限',
  capture_text_budget_exhausted: '本轮来源文字已达读取上限',
  courseware_not_attached: '该课件未附加到当前对话',
  courseware_not_found: '课件或页面不存在',
  courseware_text_unavailable: '课件暂时没有可读取的正文',
  courseware_page_not_found: '请求的课件页码不存在',
  courseware_text_budget_exhausted: '本轮课件文字已达读取上限',
  WEB_FETCH_TIMEOUT: '抓取超时，请稍后重试',
  WEB_FETCH_UNREACHABLE: '无法连接来源网站',
  WEB_FETCH_RATE_LIMITED: '来源抓取过于频繁',
  WEB_CAPTURE_NOT_FOUND: '来源快照不存在或已不可用',
  WEB_CAPTURE_QUOTA: '个人空间不足，无法保存来源快照',
  WEB_CAPTURE_TOO_LARGE: '来源文件超过大小限制',
}

export function coachErrorText(code: string | undefined): string {
  if (!code) return ''
  return COACH_ERROR_TEXT[code] ?? 'AI 服务暂时未完成请求，请稍后重试；若反复出现，请提供请求编号。'
}

export function coachToolErrorText(code: string | undefined): string {
  if (!code) return '未完成，AI 会在回复中说明'
  return COACH_TOOL_ERROR_TEXT[code] ?? '操作未完成，AI 会在回复中说明'
}
