from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing, ocr as ocr_service, providers, quota, registry, usage
from app.ai.gateway import Principal
from app.ai.providers import UpstreamError
from app.core import storage
from app.core.grants import effective_plan
from app.core.storage import StorageError
from app.models import ContentItem, Job, KnowledgePoint, Mastery, Misconception, ReviewTask, User
from app.models.asset import Asset
from app.workers import WorkerError, register
from app.workers.exam_refs import MATH_VARIANT_BRIEF
from app.services.reference_retrieval import reference_context
from app.services import math_solution

PROMPT_VERSION = "math-diagnose-v1"
VARIANT_PROMPT_VERSION = "math-variant-v2"
VARIANT_KINDS = ("variant_isomorphic", "variant_conditional", "variant_reverse", "variant_composite")
_LEVEL_KEYS = ("approach", "hint", "solution")


def variant_kind(label: str | None) -> str:
    label = (label or "").strip()
    if "条件" in label:
        return "variant_conditional"
    if "逆向" in label:
        return "variant_reverse"
    if "综合" in label:
        return "variant_composite"
    return "variant_isomorphic"

_VARIANT_SYSTEM_PROMPT = """你是高中数学变式题生成助手。输入是一道原题及其核心知识点。
只输出一个 JSON 对象，不要任何解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
label：变式标签，例如“变式一”；
stem：变式题题面，覆盖与原题相同的知识点、难度相当但情境或参数不同；
hint：一句关键提示，指向突破口但不给出完整过程；
answer：参考答案，简洁准确；
explanation：完整解析，步骤齐全。
出题纪律：变式不得是原题的机械改数字，应至少变更情境、设问方式或条件结构之一；题面应内嵌至少一个易错点作为区分设计（参考下方易错清单），并在解析中显式指出该易错点。

以下是高中数学出题易错点总清单（来自项目题型骨架资料，作为干扰点设计参考）：
""" + MATH_VARIANT_BRIEF

_SYSTEM_PROMPT = """你是高中数学题目的结构化诊断助手。输入是从图片识别或手工整理的题目文本。
只输出一个 JSON 对象，不要任何解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
stem：清洗 OCR 噪声后的题目原文，保持数学含义不变；
source：题目来源描述，判断不了给空字符串；
knowledge：最核心的一个知识点名称，简洁中文；
levels：对象，含 approach（第一层苏格拉底式思路引导，只提问不给答案）、hint（第二层关键提示，指向突破口但不揭示完整步骤）、solution（第三层完整解法，步骤齐全）三个键；
finalQuestion：检验学生是否真正掌握的追问，恰好一个问题；
misconceptions：数组，每个元素含 errorType（常见错误类型短标签）与 description（一句话描述该错误的表现），没有把握时给空数组。"""


class _Diagnosis(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    stem: str
    source: str = ""
    knowledge: str
    levels: dict[str, str]
    final_question: str = Field(alias="finalQuestion")
    misconceptions: list[dict[str, str]] = Field(default_factory=list)


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise WorkerError("AI_BAD_JSON", "model response is not json")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except ValueError:
        raise WorkerError("AI_BAD_JSON", "model response is not json") from None
    if not isinstance(parsed, dict):
        raise WorkerError("AI_BAD_JSON", "model response is not json")
    return parsed


async def _prepare(
    db: AsyncSession,
    principal: Principal,
    request_id: str,
    payload: dict[str, Any],
    endpoint: str,
    started: float,
) -> billing.Invocation:
    try:
        return await billing.prepare(
            db, principal, request_id, payload=payload, endpoint=endpoint, started=started
        )
    except quota.QuotaError as exc:
        raise WorkerError(exc.code, exc.message) from None
    except UpstreamError as exc:
        raise WorkerError(exc.code, exc.message) from None


async def _knowledge_point(db: AsyncSession, name: str) -> KnowledgePoint:
    name = name.strip()[:255]
    if not name:
        raise WorkerError("AI_BAD_JSON", "empty knowledge name")
    kp = await db.scalar(
        select(KnowledgePoint).where(KnowledgePoint.subject == "math", KnowledgePoint.name == name)
    )
    if kp is None:
        kp = KnowledgePoint(subject="math", code=f"ai-{uuid.uuid4().hex[:12]}", name=name)
        db.add(kp)
        await db.flush()
    return kp


async def _collect_text(db: AsyncSession, principal: Principal, params: dict) -> str:
    text = str(params.get("text") or "").strip()
    asset_id = params.get("imageAssetId")
    if text or asset_id is None:
        return text
    try:
        asset = await db.scalar(
            select(Asset).where(Asset.id == int(asset_id), Asset.user_id == principal.user_id)
        )
    except (TypeError, ValueError):
        raise WorkerError("asset_not_found", "asset not found") from None
    if asset is None:
        raise WorkerError("asset_not_found", "asset not found")
    if asset.ocr_status == "done" and asset.ocr_text:
        return asset.ocr_text.strip()
    try:
        content = await storage.get_blob(db, asset.id)
    except StorageError as exc:
        raise WorkerError(exc.code, exc.message) from None
    result = await ocr_service.recognize(db, principal, content, asset.mime, uuid.uuid4().hex)
    text = result["text"].strip()
    asset.ocr_status = "done"
    asset.ocr_text = text
    asset.ocr_engine = result["engine"]
    asset.ocr_at = datetime.now(timezone.utc)
    await db.commit()
    return text


@register("math.diagnose")
async def diagnose(db: AsyncSession, job: Job) -> dict[str, Any]:
    user = await db.scalar(select(User).where(User.id == job.user_id))
    if user is None:
        raise WorkerError("user_missing", "job owner not found")
    plan = await effective_plan(db, user.id, user.plan)
    principal = Principal(user_id=user.id, role=user.role, plan=plan)
    text = await _collect_text(db, principal, job.params or {})
    if not text:
        raise WorkerError("diagnose_requires_text", "no usable problem text")

    model = await registry.resolve_default_model(db, plan=plan)
    if not model:
        raise WorkerError("AI_MODEL_UNAVAILABLE", "no enabled AI model is available for this plan")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
    }
    shared = await reference_context(db, text, "math")
    if shared:
        payload["messages"].append({"role": "user", "content": shared})
    request_id = uuid.uuid4().hex
    started = time.monotonic()
    invocation = await _prepare(
        db, principal, request_id, payload, "math.diagnose", started
    )
    try:
        body = await providers.chat_completion(payload, invocation=invocation)
    except UpstreamError as exc:
        await billing.settle(
            db,
            principal,
            request_id,
            model=model,
            endpoint="math.diagnose",
            status="error",
            error_code=exc.code,
            started=started,
            prompt_chars=usage.prompt_chars(payload),
            invocation=invocation,
        )
        raise WorkerError(exc.code, exc.message) from None

    answer = usage.answer_text(body)
    tokens = usage.token_fields(body.get("usage"))

    def _bad_json() -> WorkerError:
        return WorkerError("AI_BAD_JSON", "model response is not usable json")

    try:
        try:
            parsed = _Diagnosis.model_validate(_extract_json(answer))
        except ValidationError:
            raise _bad_json() from None
        levels = {
            key: (parsed.levels.get(key) or "").strip() for key in _LEVEL_KEYS
        }
        if (
            not parsed.stem.strip()
            or not parsed.knowledge.strip()
            or not all(levels.values())
            or not parsed.final_question.strip()
        ):
            raise _bad_json()
    except WorkerError:
        await billing.settle(
            db,
            principal,
            request_id,
            model=model,
            endpoint="math.diagnose",
            status="error",
            error_code="AI_BAD_JSON",
            started=started,
            tokens=tokens,
            prompt_chars=usage.prompt_chars(payload),
            completion_chars=len(answer),
            invocation=invocation,
        )
        raise

    kp = await _knowledge_point(db, parsed.knowledge)
    item = ContentItem(
        subject="math",
        kind="exercise",
        stem={
            "text": parsed.stem.strip(),
            "knowledge": parsed.knowledge.strip(),
            "source": parsed.source,
        },
        answer={"finalQuestion": parsed.final_question.strip()},
        explanation={"levels": levels, "text": levels["solution"]},
        knowledge_point_ids=[kp.id],
        source_type="ai_generated",
        verification_status="pending",
        created_by=user.id,
    )
    db.add(item)
    await db.commit()
    item_id = item.id
    kp_id = kp.id
    units = await billing.settle(
        db,
        principal,
        request_id,
        model=model,
        endpoint="math.diagnose",
        status="success",
        started=started,
        tokens=tokens,
        prompt_chars=usage.prompt_chars(payload),
        completion_chars=len(answer),
        invocation=invocation,
    )
    return {
        "problem": {
            "stem": parsed.stem.strip(),
            "source": parsed.source,
            "knowledge": parsed.knowledge.strip(),
            "levels": levels,
            "finalQuestion": parsed.final_question.strip(),
        },
        "contentItemId": item_id,
        "knowledgePointId": kp_id,
        "misconceptionCandidates": parsed.misconceptions,
        "units": units,
    }


@register("math.solution_grade")
async def solution_grade(db: AsyncSession, job: Job) -> dict[str, Any]:
    user = await db.scalar(select(User).where(User.id == job.user_id))
    if user is None:
        raise WorkerError("user_missing", "job owner not found")
    plan = await effective_plan(db, user.id, user.plan)
    principal = Principal(user_id=user.id, role=user.role, plan=plan)
    try:
        params = job.params or {}
        asset_id = int(params.get("answerAssetId", ""))
        if not 0 < asset_id <= 9223372036854775807:
            raise ValueError
    except (TypeError, ValueError):
        raise WorkerError("asset_not_found", "asset not found") from None
    asset = await db.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.user_id == principal.user_id)
    )
    if asset is None:
        raise WorkerError("asset_not_found", "asset not found")
    try:
        math_solution.validate_image(asset.mime, asset.size_bytes)
        content = await storage.get_blob(db, asset.id)
    except StorageError as exc:
        raise WorkerError(exc.code, exc.message) from None
    request_id = uuid.uuid4().hex
    started = time.monotonic()
    model = ""
    prompt_chars = 0
    invocation = None
    try:
        model = await math_solution.vision_model(db, plan=plan)
        payload = math_solution.grading_payload(
            content, asset.mime, str(params.get("problemText") or ""), model
        )
        prompt_chars = math_solution.billing_prompt_chars(payload)
        invocation = await _prepare(
            db, principal, request_id, payload, "math.solution_grade", started
        )
        body = await providers.chat_completion(payload, invocation=invocation)
    except StorageError as exc:
        raise WorkerError(exc.code, exc.message) from None
    except UpstreamError as exc:
        await billing.settle(
            db, principal, request_id, model=model, endpoint="math.solution_grade",
            status="error", error_code=exc.code, started=started, prompt_chars=prompt_chars,
            invocation=invocation,
        )
        message = (
            "no vision model/provider configured; configure an enabled vision model and AI provider"
            if exc.code == "AI_NO_PROVIDER" else exc.message
        )
        raise WorkerError(exc.code, message) from None
    answer = usage.answer_text(body)
    tokens = usage.token_fields(body.get("usage"))
    try:
        result = math_solution.SolutionResult.model_validate(json.loads(answer))
    except (ValueError, TypeError):
        await billing.settle(
            db, principal, request_id, model=model, endpoint="math.solution_grade",
            status="error", error_code="AI_BAD_JSON", started=started, tokens=tokens,
            prompt_chars=prompt_chars, completion_chars=len(answer),
            invocation=invocation,
        )
        raise WorkerError("AI_BAD_JSON", "model response is not usable grading json") from None
    await billing.settle(
        db, principal, request_id, model=model, endpoint="math.solution_grade",
        status="success", started=started, tokens=tokens, prompt_chars=prompt_chars,
        completion_chars=len(answer), invocation=invocation,
    )
    return {**result.model_dump(), "model": model, "requestId": request_id}


class _Variant(BaseModel):
    label: str = ""
    stem: str
    hint: str = ""
    answer: str
    explanation: str = ""


@register("math.variant_generate")
async def variant_generate(db: AsyncSession, job: Job) -> dict[str, Any]:
    user = await db.scalar(select(User).where(User.id == job.user_id))
    if user is None:
        raise WorkerError("user_missing", "job owner not found")
    plan = await effective_plan(db, user.id, user.plan)
    principal = Principal(user_id=user.id, role=user.role, plan=plan)

    params = job.params or {}
    raw_source_id = params.get("sourceItemId", params.get("source_item_id"))
    try:
        source_id = int(raw_source_id)
    except (TypeError, ValueError):
        raise WorkerError("content_not_found", "source item not found") from None
    source = await db.scalar(
        select(ContentItem).where(
            ContentItem.id == source_id,
            ContentItem.subject == "math",
            ContentItem.kind == "exercise",
            ContentItem.verification_status != "failed",
            (ContentItem.created_by == job.user_id) | ContentItem.created_by.is_(None),
        )
    )
    if source is None:
        raise WorkerError("content_not_found", "source item not found")

    source_stem = source.stem or {}
    knowledge = str(source_stem.get("knowledge") or "").strip()
    source_text = str(source_stem.get("text") or "").strip()
    source_kp_ids = list(source.knowledge_point_ids or [])

    model = await registry.resolve_default_model(db, plan=plan)
    if not model:
        raise WorkerError("AI_MODEL_UNAVAILABLE", "no enabled AI model is available for this plan")
    prompt = (
        f"知识点：{knowledge or '与原题一致'}\n"
        f"原题：{source_text}\n"
        "请生成一道同知识点的变式题。"
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _VARIANT_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
    }
    shared = await reference_context(db, prompt, "math")
    if shared:
        payload["messages"].append({"role": "user", "content": shared})
    request_id = uuid.uuid4().hex
    started = time.monotonic()
    invocation = await _prepare(
        db, principal, request_id, payload, "math.variant_generate", started
    )
    try:
        body = await providers.chat_completion(payload, invocation=invocation)
    except UpstreamError as exc:
        await billing.settle(
            db,
            principal,
            request_id,
            model=model,
            endpoint="math.variant_generate",
            status="error",
            error_code=exc.code,
            started=started,
            prompt_chars=usage.prompt_chars(payload),
            invocation=invocation,
        )
        raise WorkerError(exc.code, exc.message) from None

    answer = usage.answer_text(body)
    tokens = usage.token_fields(body.get("usage"))

    try:
        try:
            parsed = _Variant.model_validate(_extract_json(answer))
        except ValidationError:
            raise WorkerError("AI_BAD_JSON", "model response is not usable json") from None
        label = parsed.label.strip() or "变式"
        stem = parsed.stem.strip()
        hint = parsed.hint.strip()
        answer_text = parsed.answer.strip()
        explanation = parsed.explanation.strip()
        if not stem or not answer_text:
            raise WorkerError("AI_BAD_JSON", "model response is not usable json")
    except WorkerError:
        await billing.settle(
            db,
            principal,
            request_id,
            model=model,
            endpoint="math.variant_generate",
            status="error",
            error_code="AI_BAD_JSON",
            started=started,
            tokens=tokens,
            prompt_chars=usage.prompt_chars(payload),
            completion_chars=len(answer),
            invocation=invocation,
        )
        raise

    item = ContentItem(
        subject="math",
        kind="exercise",
        stem={
            "text": stem,
            "label": label,
            "hint": hint,
            "knowledge": knowledge,
            "sourceItemId": source.id,
            "kind": variant_kind(label),
        },
        answer={"text": answer_text},
        explanation={"text": explanation},
        knowledge_point_ids=source_kp_ids,
        source_type="ai_generated",
        verification_status="pending",
        created_by=user.id,
    )
    db.add(item)
    await db.commit()
    variant_item_id = item.id

    units = await billing.settle(
        db,
        principal,
        request_id,
        model=model,
        endpoint="math.variant_generate",
        status="success",
        started=started,
        tokens=tokens,
        prompt_chars=usage.prompt_chars(payload),
        completion_chars=len(answer),
        invocation=invocation,
    )
    return {
        "variantItemId": variant_item_id,
        "label": label,
        "kind": variant_kind(label),
        "stem": stem,
        "hint": hint,
        "answer": answer_text,
        "promptVersion": VARIANT_PROMPT_VERSION,
        "units": units,
    }
