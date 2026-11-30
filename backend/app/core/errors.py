from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_MESSAGES = {
    "missing_identity": "missing identity",
    "missing_session": "missing session",
    "forbidden": "forbidden",
    "owner_required": "owner required",
    "not_found": "not found",
    "job_not_found": "job not found",
    "task_not_found": "task not found",
    "word_not_found": "word not found",
    "content_not_found": "content not found",
    "asset_not_found": "asset not found",
    "attempt_not_found": "attempt not found",
    "invalid_cursor": "invalid cursor",
    "validation_error": "invalid request parameters",
    "rate_limited": "rate limited",
    "generation_unavailable": "generation unavailable",
    "idempotency_key_conflict": "idempotency key reused with different payload",
    "idempotency_in_progress": "同一请求正在处理或结果尚待确认，请勿重复提交。",
    "idempotency_store_unavailable": "请求去重服务暂不可用，请稍后重试。",
    "rating_target_not_found": "评价目标不存在。",
    "rating_successful_usage_required": "成功使用这个渠道模型后才能评价。",
    "rating_target_unavailable": "这个渠道模型已停用或暂不可用，历史评价仍可撤回。",
    "rating_rate_limited": "评价操作过于频繁，请稍后重试。",
    "rating_storage_unavailable": "评价服务暂不可用，请稍后重试。",
    "job_queue_full": "进行中的任务已达上限，请等待任务完成后重试。",
    "job_submit_rate_limited": "任务提交过于频繁，请稍后重试。",
    "AI_QUOTA_EXCEEDED": "AI 额度不足，请查看账户用量。",
    "AI_RATE_LIMITED": "AI 请求过于频繁，请稍后重试。",
    "AI_NO_PROVIDER": "当前没有可用的 AI 服务。",
    "AI_OCR_IMAGE_TOO_LARGE": "图片超过 OCR 大小限制，请上传更小的图片。",
    "AI_UNSUPPORTED_MEDIA": "图片格式不受支持。",
    "AI_UPSTREAM_TIMEOUT": "AI 服务响应超时，请稍后重试。",
    "AI_UPSTREAM_UNAVAILABLE": "AI 服务暂时不可用，请稍后重试。",
    "AI_UPSTREAM_ERROR": "AI 服务返回错误，请稍后重试。",
    "AI_OCR_NO_TEXT": "图片中没有识别到文字。",
    "WEB_FETCH_BAD_URL": "只支持公开的 HTTP(S) 链接",
    "WEB_FETCH_BLOCKED": "来源地址不属于可访问的公网地址",
    "WEB_FETCH_DNS_FAILED": "无法解析来源网站地址",
    "WEB_FETCH_UNSUPPORTED_TYPE": "暂不支持这种文件格式",
    "WEB_FETCH_ENCODING": "来源未按要求返回未压缩文件，暂时无法抓取",
    "WEB_FETCH_MIME_MISMATCH": "文件内容与声明的格式不一致",
    "WEB_FETCH_TOO_LARGE": "来源文件超过大小限制",
    "WEB_FETCH_TIMEOUT": "抓取超时，请稍后重试",
    "WEB_FETCH_UNREACHABLE": "无法连接来源网站",
    "WEB_FETCH_HTTP_ERROR": "来源网站拒绝了请求或暂时不可用",
    "WEB_FETCH_REDIRECT": "来源跳转不符合公开抓取要求",
    "WEB_FETCH_EMPTY": "来源没有返回可保存的内容",
    "WEB_FETCH_RATE_LIMITED": "抓取过于频繁，请稍后重试",
    "WEB_FETCH_TOO_MANY_REDIRECTS": "来源跳转次数过多",
    "WEB_CAPTURE_NOT_FOUND": "来源快照不存在或不属于当前账号",
    "WEB_CAPTURE_EMPTY": "上传文件为空",
    "WEB_CAPTURE_UNSUPPORTED": "暂不支持这种上传文件格式",
    "WEB_CAPTURE_TOO_LARGE": "上传文件超过大小限制",
    "WEB_CAPTURE_QUOTA": "个人空间不足，请先清理文件",
    "WEB_CAPTURE_CORRUPT": "来源快照校验失败，请重新抓取",
    "intake_draft_not_found": "候选草稿不存在或不属于当前账号",
    "intake_capture_not_found": "关联来源不存在或不属于当前账号",
    "intake_storage_quota_exceeded": "个人空间不足，无法保存候选",
    "intake_version_conflict": "草稿已变化，请重新打开后核对",
    "intake_preview_stale": "草稿或目标题目已变化，请重新校验",
    "intake_preview_required": "请先校验预览，再确认写入",
    "intake_draft_applied": "这份草稿已写入，请新建修订继续修改",
    "intake_draft_submitted": "草稿已提交复核，请先撤回再修改",
    "intake_draft_claimed": "站长已接收这份候选，无法撤回",
    "intake_draft_not_submitted": "这份草稿尚未提交复核",
    "intake_submission_empty": "草稿里没有题目，无法提交复核",
    "intake_submission_invalid": "提交候选缺少必要数据，请联系站长核对",
    "intake_claim_capture_missing": "提交时关联的来源已缺失，无法接收",
    "intake_claim_conflict": "候选接收发生冲突，请刷新后重试",
    "intake_claim_missing": "已接收的副本已被清理，请联系站长核对",
    "intake_submission_claimed": "站长已接收这份候选，无法撤回",
    "intake_submission_not_found": "没有可接收的候选，可能已被撤回",
    "intake_commit_conflict": "写入发生冲突，本批题目未写入",
    "web_capture_used_by_draft": "来源仍被候选草稿引用，请先清理相关草稿",
    "math_intake_capture_needs_ocr": "来源尚未提取文字，请先识别图片或补充文字版",
    "math_intake_capture_unavailable": "来源没有可整理的文字，请补充清晰文字版",
    "math_intake_input_too_large": "选中的正文过长，请减少来源或分批整理",
    "math_intake_ai_bad_json": "AI 返回的题目格式无法读取，请重试",
    "math_intake_ai_empty": "AI 没有提取到题目，来源和原文仍保留",
    "math_intake_ai_capture_not_allowed": "AI 使用了未关联的来源，请重新整理",
    "math_intake_ai_too_many_questions": "提取题目过多，请分批整理",
    "math_intake_ai_duplicate_source": "AI 提取到重复题号，请缩小来源范围后重试",
    "math_intake_ai_bad_number": "AI 未能识别可靠题号，请补充题号后重试",
    "math_intake_ai_bad_question": "AI 返回的题目结构不完整，请重试",
    "math_proposal_tool_budget_exhausted": "本轮候选数量已达上限，请在网页复核已有草稿后再继续",
    "capture_text_budget_exhausted": "本轮已读取的来源文字达到上限，请分次整理",
    "math_intake_ocr_requires_image": "仅图片可直接识别，扫描 PDF 请先截取所需页面",
    "math_intake_ocr_text_invalid": "识别结果为空或过长，请缩小到所需题目后重试",
}


def _code_of(detail: object) -> str:
    if isinstance(detail, dict):
        code = detail.get("code")
        if isinstance(code, str) and code:
            return code
    if isinstance(detail, str) and detail != "Not Found":
        return detail
    return "not_found" if detail == "Not Found" else "error"


def error_body(code: str, message: str | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message or _MESSAGES.get(code, code),
            "request_id": uuid.uuid4().hex,
        }
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _code_of(exc.detail)
        return JSONResponse(status_code=exc.status_code, content=error_body(code))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content=error_body("validation_error"))
