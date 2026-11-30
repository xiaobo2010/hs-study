from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing, providers, quota, registry, usage
from app.ai.gateway import Principal
from app.ai.providers import UpstreamError
from app.core.grants import effective_plan
from app.models import Job, User, WritingFeedback, WritingMaterial, WritingVersion, WritingWork
from app.services.memory_sync import sync_material_memory
from app.workers import WorkerError, register
from app.services.reference_retrieval import reference_context

PROMPT_VERSION_FRAMEWORK_REVIEW = "composition-framework-argumentative-v2"
PROMPT_VERSION_OUTLINE = "composition-outline-argumentative-v2"
PROMPT_VERSION_REVIEW = "composition-review-argumentative-v3"
PROMPT_VERSION_REVIEW_MATERIALS = "composition-review-argumentative-v3-materials"
PROMPT_VERSION_MATERIAL_GENERATE = "material-generate-argumentative-v2"

ENDPOINT_FRAMEWORK_REVIEW = "composition.framework_review"
ENDPOINT_OUTLINE = "composition.outline"
ENDPOINT_REVIEW = "composition.review"
ENDPOINT_MATERIAL_GENERATE = "composition.material_generate"
ENDPOINT_MATERIAL_VERIFY = "composition.material_verify"

FRAMEWORK_VERDICTS = ("可行", "需调整", "不成立")
MATERIAL_KINDS = ("person", "quote", "event", "data", "expression")
SOURCED_MATERIAL_KINDS = ("quote", "event", "data")
VERIFICATION_STATES = ("verified", "unverified", "failed")
COMMENT_KINDS = ("issue", "highlight", "suggestion")

_FRAMEWORK_REVIEW_SYSTEM = """你是高中议论文写作教研员。本平台所有作文练习只按议论文的逻辑展开，不切换为记叙文或其他文体。
输入含中心论点、分论点列表、论据列表与可选素材编号。检查论点是否明确、分论点是否递进、论据能否支持判断、分析是否说明因果与适用条件。叙事材料只能作为论据，不能以情节推进、动作描写或情感抒发代替论证。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
thesis：对象，含 verdict 与 comment；verdict 只能是「可行」「需调整」「不成立」三者之一，comment 用一句话说明判断依据与改进方向；
points：数组，与输入分论点顺序一一对应，每个元素含 verdict 与 comment，verdict 取值同上，comment 一句话点评该分论点；
overall：字符串，整体框架的改进建议，2 到 4 句，具体可执行。"""

_OUTLINE_SYSTEM = """你是高中议论文写作教练。本平台所有作文练习只按议论文的逻辑展开，不切换为记叙文或其他文体。
根据主题、可选论点和素材编号生成议论文提纲：提出中心论点，安排有层次的分论点，为各点选择论据并解释其证明关系，补充必要的反面讨论、条件或边界，最后回扣论点。即使原题文体不限，也按议论文训练；输入若是叙事素材，应提炼可讨论的问题，不续写故事。不编造引语、史实或数据，不以人物动作、场景描写和情感升华组织篇章。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
title：字符串，拟题，简洁有文采，不超过 20 字；
sections：数组，至少 3 个元素，顺序即行文顺序，每个元素含 stage 与 content；
stage 为结构位置短标签，如「提出论点」「分论点一」「分论点二」「条件与边界」「结论」；
content 为该部分要写的要点。mode 为 guided 时 content 写成引导性提示与追问，不给出成文段落；mode 为 reference 时 content 写成可直接参考的要点句。"""

_REVIEW_SYSTEM = """你是高中议论文阅卷教师。本平台所有作文练习只按议论文的逻辑展开，不切换为记叙文或其他文体。
对提交的习作做逐段批注与维度评分。以观点、论据、论证分析和逻辑层次为依据，检查概念、因果、条件与结论是否成立。叙事只能作为论据，点评应说明其与观点的证明关系；若来稿主要叙事，指出尚未形成的论点与分析并给出议论方向，不建议补人物动作、感官细节或情节。不改写原文，不虚构论据，也不把语言对仗或高级词汇当作论证质量。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
title：字符串，作文标题，原文没有就根据内容拟一个；
prompt：字符串，从正文推断的写作要求，推断不出给空字符串；
paragraphs：数组，与原文段落一一对应，每个元素含 text（该段原文，保持原样）与 comments（数组）；
comments 每个元素含 anchor（被点评的原文片段，必须能在该段中找到）、note（点评内容，一句话）、kind（只能是「issue」「highlight」「suggestion」之一）；
dimensions：数组，恰好 4 个元素，依次为立意、结构、语言、素材，每个元素含 name、score（整数）、max（整数，满分）、comment（一句话点评）；
totalScore：整数，各维度得分之和；totalMax：整数，各维度满分之和；grade：字符串，等级如「一类文」「二类文」；overall：字符串，总评，3 到 5 句，先肯定再指出最关键的提升点。
输入可能包含 materials 字段（可选的可用素材列表，每条含 title、source、verification 与 usageNote）。若提供，批改时结合这些素材评判「素材」维度；usageNote 标注「未核实，仅作参考」的素材不得当作确定事实引用，只能作为观点参考；未提供 materials 字段时忽略本段说明。"""

_MATERIAL_GENERATE_SYSTEM = """你是高中议论文论据编辑。根据主题与可选切入角度生成一条可用于议论文的素材，交代材料能支持什么判断、为什么成立以及适用边界。事实服务于论证，不用场景描写、情节铺陈或情感抒发替代分析；不得编造引语、史实或数据。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
kind：只能是「person」「quote」「event」「data」「expression」之一；
title：字符串，素材标题，不超过 30 字；
content：字符串，素材正文，80 到 200 字，事实准确、表述凝练；
themes：字符串数组，适用的作文主题，2 到 4 个；
angles：字符串数组，可用于论证的角度，1 到 3 个；
source：字符串，可核查的来源（人物、出处、事件时间与机构等）；
kind 为 quote、event、data 时 source 必须非空且具体，不得编造；kind 为 person 或 expression 时若无来源给空字符串。"""

_MATERIAL_VERIFY_SYSTEM = """你是高中语文作文素材事实核查员。输入为一条素材的标题、正文与标注来源。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
verification：只能是「verified」「unverified」「failed」之一；来源与内容可相互印证用 verified，信息不足用 unverified，明显失实或来源缺失用 failed；
note：字符串，一句话说明核查结论与依据。"""


def _bad_json() -> WorkerError:
    return WorkerError("AI_BAD_JSON", "model response is not usable json")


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


def _text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise _bad_json()
    return value.strip()


def _required_text(value: Any) -> str:
    text = _text(value)
    if not text:
        raise _bad_json()
    return text


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        raise _bad_json()
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise _bad_json() from None
    raise _bad_json()


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise WorkerError("invalid_params", "invalid identifier") from None


def _str_list(value: Any, *, required: bool, limit: int) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise _bad_json()
    items = [_required_text(item) for item in value]
    if required and not items:
        raise _bad_json()
    return items[:limit]


def _verdict_item(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise _bad_json()
    verdict = _required_text(value.get("verdict"))
    comment = _required_text(value.get("comment"))
    if verdict not in FRAMEWORK_VERDICTS:
        raise _bad_json()
    return {"verdict": verdict, "comment": comment}


def _parse_essay(data: dict[str, Any]) -> dict[str, Any]:
    paragraphs_raw = data.get("paragraphs")
    if not isinstance(paragraphs_raw, list) or not paragraphs_raw:
        raise _bad_json()
    paragraphs: list[dict[str, Any]] = []
    for item in paragraphs_raw:
        if not isinstance(item, dict):
            raise _bad_json()
        text = _required_text(item.get("text"))
        comments_raw = item.get("comments")
        if comments_raw is None:
            comments_raw = []
        if not isinstance(comments_raw, list):
            raise _bad_json()
        comments: list[dict[str, str]] = []
        for comment in comments_raw:
            if not isinstance(comment, dict):
                raise _bad_json()
            anchor = _required_text(comment.get("anchor"))
            note = _required_text(comment.get("note"))
            kind = _required_text(comment.get("kind"))
            if kind not in COMMENT_KINDS:
                raise _bad_json()
            comments.append({"anchor": anchor, "note": note, "kind": kind})
        paragraphs.append({"text": text, "comments": comments})

    dimensions_raw = data.get("dimensions")
    if not isinstance(dimensions_raw, list) or not dimensions_raw:
        raise _bad_json()
    dimensions: list[dict[str, Any]] = []
    for item in dimensions_raw:
        if not isinstance(item, dict):
            raise _bad_json()
        max_score = _as_int(item.get("max"))
        score = _as_int(item.get("score"))
        if max_score <= 0 or score < 0 or score > max_score:
            raise _bad_json()
        dimensions.append(
            {
                "name": _required_text(item.get("name")),
                "score": score,
                "max": max_score,
                "comment": _text(item.get("comment")),
            }
        )

    total_max = _as_int(data.get("totalMax"))
    total_score = _as_int(data.get("totalScore"))
    if total_max <= 0 or total_score < 0:
        raise _bad_json()

    title = _text(data.get("title")) or "未命名习作"
    return {
        "title": title[:255],
        "prompt": _text(data.get("prompt")),
        "paragraphs": paragraphs,
        "dimensions": dimensions,
        "totalScore": total_score,
        "totalMax": total_max,
        "grade": _required_text(data.get("grade")),
        "overall": _required_text(data.get("overall")),
    }


async def _principal(db: AsyncSession, job: Job) -> Principal:
    user = await db.scalar(select(User).where(User.id == job.user_id))
    if user is None:
        raise WorkerError("user_missing", "job owner not found")
    plan = await effective_plan(db, user.id, user.plan)
    return Principal(user_id=user.id, role=user.role, plan=plan)


async def _request(
    db: AsyncSession,
    principal: Principal,
    *,
    endpoint: str,
    system_prompt: str,
    user_text: str,
    temperature: float = 0.3,
) -> dict[str, Any]:
    model = await registry.resolve_default_model(db, plan=principal.plan)
    if not model:
        raise WorkerError("AI_MODEL_UNAVAILABLE", "no enabled AI model is available for this plan")
    subject = "english" if endpoint.startswith("english.") else "chinese"
    shared = await reference_context(db, user_text, subject)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "temperature": temperature,
    }
    if shared:
        payload["messages"].append({"role": "user", "content": shared})
    request_id = uuid.uuid4().hex
    started = time.monotonic()
    try:
        invocation = await billing.prepare(
            db,
            principal,
            request_id,
            payload=payload,
            endpoint=endpoint,
            started=started,
        )
    except quota.QuotaError as exc:
        raise WorkerError(exc.code, exc.message) from None
    except UpstreamError as exc:
        raise WorkerError(exc.code, exc.message) from None
    try:
        body = await providers.chat_completion(payload, invocation=invocation)
    except UpstreamError as exc:
        await billing.settle(
            db,
            principal,
            request_id,
            model=model,
            endpoint=endpoint,
            status="error",
            error_code=exc.code,
            started=started,
            prompt_chars=usage.prompt_chars(payload),
            invocation=invocation,
        )
        raise WorkerError(exc.code, exc.message) from None
    answer = usage.answer_text(body)
    return {
        "model": model,
        "payload": payload,
        "request_id": request_id,
        "started": started,
        "answer": answer,
        "tokens": usage.token_fields(body.get("usage")),
        "invocation": invocation,
    }


async def _fail_json(
    db: AsyncSession, principal: Principal, call: dict[str, Any], endpoint: str, error_code: str
) -> int:
    return await billing.settle(
        db,
        principal,
        call["request_id"],
        model=call["model"],
        endpoint=endpoint,
        status="error",
        error_code=error_code,
        started=call["started"],
        tokens=call["tokens"],
        prompt_chars=usage.prompt_chars(call["payload"]),
        completion_chars=len(call["answer"]),
        invocation=call["invocation"],
    )


async def _succeed(
    db: AsyncSession, principal: Principal, call: dict[str, Any], endpoint: str
) -> int:
    return await billing.settle(
        db,
        principal,
        call["request_id"],
        model=call["model"],
        endpoint=endpoint,
        status="success",
        started=call["started"],
        tokens=call["tokens"],
        prompt_chars=usage.prompt_chars(call["payload"]),
        completion_chars=len(call["answer"]),
        invocation=call["invocation"],
    )


async def _save_essay(
    db: AsyncSession,
    *,
    user_id: int,
    subject: str,
    work_type: str,
    title: str,
    text: str,
    essay: dict[str, Any],
    framework: dict[str, Any] | None,
    work_id: int | None,
) -> tuple[int, int]:
    if work_id is not None:
        work = await db.scalar(
            select(WritingWork).where(WritingWork.id == work_id, WritingWork.user_id == user_id)
        )
        if work is None:
            raise WorkerError("work_not_found", "writing work not found")
    else:
        work = WritingWork(
            user_id=user_id,
            subject=subject,
            work_type=work_type,
            title=(title or "未命名习作")[:255],
        )
        db.add(work)
        await db.flush()
    version_count = await db.scalar(
        select(func.count()).select_from(WritingVersion).where(WritingVersion.work_id == work.id)
    )
    version = WritingVersion(
        work_id=work.id,
        version_no=int(version_count or 0) + 1,
        framework=framework,
        text=text,
    )
    db.add(version)
    await db.flush()
    feedback = WritingFeedback(
        version_id=version.id,
        score={"totalScore": essay["totalScore"], "totalMax": essay["totalMax"]},
        dimensions=essay["dimensions"],
        paragraph_notes=[paragraph["comments"] for paragraph in essay["paragraphs"]],
        overall=essay["overall"],
    )
    db.add(feedback)
    work_id_out = int(work.id)
    version_id_out = int(version.id)
    await db.commit()
    return work_id_out, version_id_out


def _prompt_input(fields: dict[str, Any]) -> str:
    return json.dumps(fields, ensure_ascii=False)


def _review_material_entries(materials: list[Any]) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for item in materials:
        if not isinstance(item, dict) or item.get("verification") == "failed":
            continue
        verification = str(item.get("verification") or "unverified")
        usage_note = "已核实" if verification == "verified" else "未核实，仅作参考"
        entries.append(
            {
                "title": str(item.get("title") or ""),
                "source": str(item.get("source") or ""),
                "verification": verification,
                "usageNote": usage_note,
            }
        )
    return entries


async def _current_review_materials(db: AsyncSession, job: Job) -> list[dict]:
    materials = (job.params or {}).get("materials") or []
    ids = [item["id"] for item in materials if isinstance(item, dict) and isinstance(item.get("id"), int)]
    if not ids:
        return []
    rows = (await db.scalars(select(WritingMaterial).where(WritingMaterial.id.in_(ids)))).all()
    found = {row.id: row for row in rows}
    current = []
    for item in materials:
        if not isinstance(item, dict):
            continue
        row = found.get(item.get("id"))
        if row is None:
            current.append(item)
        elif row.user_id == job.user_id and row.verification != "failed":
            current.append({"id": row.id, "title": row.title, "source": row.source, "verification": row.verification})
    return current


@register(ENDPOINT_FRAMEWORK_REVIEW)
async def framework_review(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    thesis = _text(params.get("thesis"))
    points = [str(item).strip() for item in (params.get("points") or [])]
    evidences = [str(item).strip() for item in (params.get("evidences") or [])]
    if not thesis or not points:
        raise WorkerError("invalid_params", "thesis and points are required")
    principal = await _principal(db, job)
    user_text = _prompt_input(
        {
            "topicId": params.get("topicId"),
            "topicText": params.get("topicText"),
            "thesis": thesis,
            "points": points,
            "evidences": evidences,
            "materialIds": list(params.get("materialIds") or []),
        }
    )
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT_FRAMEWORK_REVIEW,
        system_prompt=_FRAMEWORK_REVIEW_SYSTEM,
        user_text=user_text,
        temperature=0.2,
    )
    try:
        data = _extract_json(call["answer"])
        thesis_out = _verdict_item(data.get("thesis"))
        points_raw = data.get("points")
        if not isinstance(points_raw, list) or not points_raw:
            raise _bad_json()
        points_out = [_verdict_item(item) for item in points_raw]
        overall = _required_text(data.get("overall"))
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT_FRAMEWORK_REVIEW, "AI_BAD_JSON")
        raise
    units = await _succeed(db, principal, call, ENDPOINT_FRAMEWORK_REVIEW)
    return {
        "thesis": thesis_out,
        "points": points_out,
        "overall": overall,
        "promptVersion": PROMPT_VERSION_FRAMEWORK_REVIEW,
        "units": units,
    }


@register(ENDPOINT_OUTLINE)
async def outline(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    mode = str(params.get("mode") or "guided").strip()
    if mode not in ("guided", "reference"):
        raise WorkerError("invalid_params", "mode must be guided or reference")
    principal = await _principal(db, job)
    user_text = _prompt_input(
        {
            "topicId": params.get("topicId"),
            "topicText": params.get("topicText"),
            "mode": mode,
            "thesis": params.get("thesis"),
            "materialIds": list(params.get("materialIds") or []),
        }
    )
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT_OUTLINE,
        system_prompt=_OUTLINE_SYSTEM,
        user_text=user_text,
        temperature=0.4,
    )
    try:
        data = _extract_json(call["answer"])
        title = _required_text(data.get("title"))
        sections_raw = data.get("sections")
        if not isinstance(sections_raw, list) or not sections_raw:
            raise _bad_json()
        sections: list[dict[str, str]] = []
        for item in sections_raw:
            if not isinstance(item, dict):
                raise _bad_json()
            sections.append(
                {
                    "stage": _required_text(item.get("stage")),
                    "content": _required_text(item.get("content")),
                }
            )
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT_OUTLINE, "AI_BAD_JSON")
        raise
    units = await _succeed(db, principal, call, ENDPOINT_OUTLINE)
    return {
        "title": title,
        "sections": sections,
        "promptVersion": PROMPT_VERSION_OUTLINE,
        "units": units,
    }


@register(ENDPOINT_REVIEW)
async def review(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    text = str(params.get("text") or "").strip()
    if not text:
        raise WorkerError("invalid_params", "text is required")
    work_id = _optional_int(params.get("workId"))
    outline_id = _optional_int(params.get("outlineId"))
    principal = await _principal(db, job)
    materials = await _current_review_materials(db, job)
    user_fields: dict[str, Any] = {
        "topicId": params.get("topicId"),
        "topicText": params.get("topicText"),
        "title": params.get("title"),
        "outlineProvided": outline_id is not None,
        "text": text,
    }
    prompt_version = PROMPT_VERSION_REVIEW
    if materials:
        user_fields["materials"] = _review_material_entries(list(materials))
        prompt_version = PROMPT_VERSION_REVIEW_MATERIALS
    user_text = _prompt_input(user_fields)
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT_REVIEW,
        system_prompt=_REVIEW_SYSTEM,
        user_text=user_text,
        temperature=0.2,
    )
    try:
        essay = _parse_essay(_extract_json(call["answer"]))
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT_REVIEW, "AI_BAD_JSON")
        raise
    framework = {"outlineId": outline_id} if outline_id is not None else None
    if params.get("topicText"):
        framework = {**(framework or {}), "topicText": params["topicText"]}
        if params.get("topicId") is not None:
            framework["topicId"] = params["topicId"]
    saved_work_id, version_id = await _save_essay(
        db,
        user_id=job.user_id,
        subject="chinese",
        work_type="essay",
        title=str(params.get("title") or "未命名习作"),
        text=text,
        essay=essay,
        framework=framework,
        work_id=work_id,
    )
    units = await _succeed(db, principal, call, ENDPOINT_REVIEW)
    return {
        "essay": essay,
        "workId": saved_work_id,
        "versionId": version_id,
        "promptVersion": prompt_version,
        "units": units,
    }


@register(ENDPOINT_MATERIAL_GENERATE)
async def material_generate(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    theme = str(params.get("theme") or "").strip()
    if not theme:
        raise WorkerError("invalid_params", "theme is required")
    principal = await _principal(db, job)
    user_text = _prompt_input({"theme": theme, "angle": params.get("angle")})
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT_MATERIAL_GENERATE,
        system_prompt=_MATERIAL_GENERATE_SYSTEM,
        user_text=user_text,
        temperature=0.6,
    )
    try:
        data = _extract_json(call["answer"])
        kind = _required_text(data.get("kind"))
        if kind not in MATERIAL_KINDS:
            raise _bad_json()
        title = _required_text(data.get("title"))[:255]
        content = _required_text(data.get("content"))
        themes = _str_list(data.get("themes"), required=True, limit=4)
        angles = _str_list(data.get("angles"), required=True, limit=3)
        source = _text(data.get("source"))
        if kind in SOURCED_MATERIAL_KINDS and not source:
            raise _bad_json()
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT_MATERIAL_GENERATE, "AI_BAD_JSON")
        raise
    material = WritingMaterial(
        user_id=job.user_id,
        kind=kind,
        title=title,
        content=content,
        themes=themes,
        angles=angles,
        origin="ai",
        source=source,
        verification="unverified",
    )
    db.add(material)
    await db.flush()
    user = await db.scalar(select(User).where(User.id == job.user_id))
    await sync_material_memory(db, user, material)
    material_id = int(material.id)
    await db.commit()
    units = await _succeed(db, principal, call, ENDPOINT_MATERIAL_GENERATE)
    return {
        "material": {
            "kind": kind,
            "title": title,
            "content": content,
            "themes": themes,
            "angles": angles,
            "source": source,
            "origin": "ai",
            "verification": "unverified",
        },
        "materialId": material_id,
        "promptVersion": PROMPT_VERSION_MATERIAL_GENERATE,
        "units": units,
    }


@register(ENDPOINT_MATERIAL_VERIFY)
async def material_verify(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    try:
        material_id = int(params.get("materialId"))
    except (TypeError, ValueError):
        raise WorkerError("material_not_found", "material not found") from None
    material = await db.scalar(
        select(WritingMaterial).where(
            WritingMaterial.id == material_id, WritingMaterial.user_id == job.user_id,
            WritingMaterial.verification != "failed",
        )
    )
    if material is None:
        raise WorkerError("material_not_found", "material not found")
    principal = await _principal(db, job)
    user_text = _prompt_input(
        {
            "kind": material.kind,
            "title": material.title,
            "content": material.content,
            "source": material.source or "",
        }
    )
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT_MATERIAL_VERIFY,
        system_prompt=_MATERIAL_VERIFY_SYSTEM,
        user_text=user_text,
        temperature=0.1,
    )
    try:
        data = _extract_json(call["answer"])
        verification = _required_text(data.get("verification"))
        if verification not in VERIFICATION_STATES:
            raise _bad_json()
        note = _text(data.get("note"))
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT_MATERIAL_VERIFY, "AI_BAD_JSON")
        raise
    units = await _succeed(db, principal, call, ENDPOINT_MATERIAL_VERIFY)
    await db.refresh(material)
    return {
        "materialId": material_id,
        "verification": material.verification,
        "note": material.note,
        "qualitySignal": {"verification": verification, "note": note},
        "reviewSource": "ai_signal",
        "units": units,
    }
