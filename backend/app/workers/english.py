from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ContentItem, Job
from app.workers import WorkerError, register
from app.workers.chinese import (
    _bad_json,
    _extract_json,
    _fail_json,
    _optional_int,
    _parse_essay,
    _principal,
    _request,
    _required_text,
    _save_essay,
    _succeed,
    _text,
)
from app.workers.exam_refs import (
    ENGLISH_FRAMEWORK_BRIEF,
    ENGLISH_SUBMIT_BRIEF,
    GRAMMAR_CLOZE_SPEC,
    READING_CLOZE_SPEC,
)

PROMPT_VERSION = "english-writing-v2"
EXERCISE_PROMPT_VERSION = "english-exercise-v1"
ENDPOINT = "english.writing_review"
GRAMMAR_CLOZE_ENDPOINT = "english.grammar_cloze_generate"
READING_CLOZE_ENDPOINT = "english.reading_cloze_generate"
WRITING_TYPES = ("continuation", "application")

_FRAMEWORK_SYSTEM = """你是高中英语写作教研员。输入为读后续写或应用文的写作框架，包含人物、冲突、段落计划、读者、目的与要点。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
verdict：字符串，整体框架结论，如「可行」「需调整」「不成立」；
slots：数组，覆盖人物、冲突、段落计划、读者、目的、要点等要素，每个元素含 key（要素名）、verdict（该要素结论）、comment（一句话改进建议）；
overall：字符串，整体建议，2 到 4 句英文或中文均可，须具体可执行。

评判时结合下方续写破题参考（伏笔—照应与段首句反推是框架质量的核心检查点：分论点或段落计划应覆盖原文至少 3 处伏笔线索，走向须与两个段首句兼容，两段之间须有因果或时间衔接）：

""" + ENGLISH_FRAMEWORK_BRIEF

_SUBMIT_SYSTEM = """你是高中英语写作阅卷教师。对提交的英语作文做逐段批注与维度评分。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
title：字符串，作文标题，原文没有就根据内容拟一个；
prompt：字符串，从正文推断的写作任务要求，推断不出给空字符串；
paragraphs：数组，与原文段落一一对应，每个元素含 text（该段原文，保持原样）与 comments（数组）；
comments 每个元素含 anchor（被点评的原文片段，必须能在该段中找到）、note（点评内容，一句话）、kind（只能是「issue」「highlight」「suggestion」之一）；
dimensions：数组，恰好 4 个元素，依次为 Content、Organization、Language、Cohesion，每个元素含 name、score（整数）、max（整数）、comment（一句话点评）；
totalScore：整数，各维度得分之和；totalMax：整数，各维度满分之和；grade：字符串，等级如「A」「B」；overall：字符串，总评，3 到 5 句，先肯定再指出最关键的提升点。

评分时对照下方教研评分维度与描写配比参考（Language 维度按增分手段的覆盖情况评点，描写类语言按动作、语言、外貌、心理、环境五类考察其配比与质量）：

""" + ENGLISH_SUBMIT_BRIEF


def _prompt_input(fields: dict[str, Any]) -> str:
    return json.dumps(fields, ensure_ascii=False)


def _framework_fields(params: dict[str, Any]) -> dict[str, Any]:
    raw = params.get("framework")
    framework = raw if isinstance(raw, dict) else {}

    def field(key: str) -> Any:
        if key in framework:
            return framework[key]
        return params.get(key)

    return {
        "taskId": field("taskId"),
        "taskMaterial": params.get("taskMaterial"),
        "type": field("type") or params.get("taskType"),
        "characters": list(field("characters") or []),
        "conflict": field("conflict"),
        "paragraphPlans": list(field("paragraphPlans") or []),
        "audience": field("audience"),
        "purpose": field("purpose"),
        "keyPoints": list(field("keyPoints") or []),
    }


async def _framework(db: AsyncSession, job: Job, params: dict[str, Any]) -> dict[str, Any]:
    principal = await _principal(db, job)
    user_text = _prompt_input(_framework_fields(params))
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT,
        system_prompt=_FRAMEWORK_SYSTEM,
        user_text=user_text,
        temperature=0.3,
    )
    try:
        data = _extract_json(call["answer"])
        verdict = _required_text(data.get("verdict"))
        slots_raw = data.get("slots")
        if not isinstance(slots_raw, list) or not slots_raw:
            raise _bad_json()
        slots: list[dict[str, str]] = []
        for item in slots_raw:
            if not isinstance(item, dict):
                raise _bad_json()
            slots.append(
                {
                    "key": _required_text(item.get("key")),
                    "verdict": _required_text(item.get("verdict")),
                    "comment": _required_text(item.get("comment")),
                }
            )
        overall = _required_text(data.get("overall"))
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT, "AI_BAD_JSON")
        raise
    units = await _succeed(db, principal, call, ENDPOINT)
    return {
        "verdict": verdict,
        "slots": slots,
        "overall": overall,
        "promptVersion": PROMPT_VERSION,
        "units": units,
    }


async def _submit(db: AsyncSession, job: Job, params: dict[str, Any]) -> dict[str, Any]:
    text = str(params.get("text") or "").strip()
    if not text:
        raise WorkerError("invalid_params", "text is required")
    work_type = str(params.get("type") or params.get("taskType") or "continuation").strip()
    if work_type not in WRITING_TYPES:
        raise WorkerError("invalid_params", "type must be continuation or application")
    principal = await _principal(db, job)
    user_text = _prompt_input(
        {
            "taskId": params.get("taskId"),
            "taskMaterial": params.get("taskMaterial"),
            "type": work_type,
            "title": params.get("title"),
            "text": text,
        }
    )
    call = await _request(
        db,
        principal,
        endpoint=ENDPOINT,
        system_prompt=_SUBMIT_SYSTEM,
        user_text=user_text,
        temperature=0.2,
    )
    try:
        essay = _parse_essay(_extract_json(call["answer"]))
    except WorkerError:
        await _fail_json(db, principal, call, ENDPOINT, "AI_BAD_JSON")
        raise
    saved_work_id, version_id = await _save_essay(
        db,
        user_id=job.user_id,
        subject="english",
        work_type=work_type,
        title=_text(params.get("title")) or essay["title"],
        text=text,
        essay=essay,
        framework={"taskMaterial": params["taskMaterial"]} if params.get("taskMaterial") else None,
        work_id=_optional_int(params.get("workId")),
    )
    units = await _succeed(db, principal, call, ENDPOINT)
    return {
        "essay": essay,
        "workId": saved_work_id,
        "versionId": version_id,
        "promptVersion": PROMPT_VERSION,
        "units": units,
    }


@register(ENDPOINT)
async def writing_review(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}
    stage = str(params.get("stage") or "").strip()
    if stage == "framework":
        return await _framework(db, job, params)
    if stage == "submit":
        return await _submit(db, job, params)
    raise WorkerError("invalid_params", "stage must be framework or submit")


def _word_count(passage: str) -> int:
    return len(passage.replace("___", " ").split())


_MARKER_RE = re.compile(r"___(\d+)___")


def _validate_markers(passage: str, count: int) -> None:
    markers = sorted(int(no) for no in _MARKER_RE.findall(passage))
    if markers != list(range(1, count + 1)):
        raise _bad_json()


_GRAMMAR_CLOZE_SYSTEM = """你是高考英语语法填空命题人。根据给定主题与难度生成一篇全新的语篇型语法填空题。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
passage：字符串，约 200 词的英文语篇，10 个空位依次用 ___1___ 到 ___10___ 标记，空位间距合理，首句尽量不设空；
blanks：数组，恰好 10 个元素，与 passage 空位一一对应，每个元素含 no（1 到 10 的整数）、given（该空括号内所给单词原形，无提示词空给 null）、answer（正确答案字符串，有提示空为括号词的正确形式且不超过 3 个单词，无提示空恰好 1 个虚词）、point（考点短标签，如「谓语·被动语态」）、explanation（一句话解题依据，中文）。
命题须遵守：同一考点不重复；介词、冠词、代词各最多考一次；动词考点至少 3 个且谓语与非谓语两类都有；括号词只做一次变形。

以下是语法填空命题规格与考点分布（来自项目种子资料，必须遵守）：

""" + GRAMMAR_CLOZE_SPEC

_READING_CLOZE_SYSTEM = """你是高考英语完形填空命题人。根据给定主题与难度生成一篇全新的完形填空题。
只输出一个 JSON 对象，不要解释文字，不要 Markdown 代码围栏。
JSON 必须严格包含以下键：
passage：字符串，约 220 词的英文记叙或夹叙夹议语篇，15 个空位依次用 ___1___ 到 ___15___ 标记，首句不设空；
questions：数组，恰好 15 个元素，每个元素含 options（恰好 4 个选项字符串，同一词性、同一语法形式，彼此不同）、answer（正确选项的下标，0 到 3 的整数）、explanation（一句话解题依据，指出所依据的上下文线索，中文）。
命题须遵守：干扰项为文意干扰而非语法干扰；不设成对近义或反义选项；至少 10 个空需跨句或跨段线索才能解答；结尾升华句与开篇呼应。

以下是完形填空命题规格与考查维度（来自项目种子资料，必须遵守）：

""" + READING_CLOZE_SPEC


def _gen_input(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "topic": str(params.get("topic") or "").strip(),
        "difficulty": str(params.get("difficulty") or "").strip(),
    }


def _parse_grammar_cloze(data: dict[str, Any]) -> dict[str, Any]:
    passage = _required_text(data.get("passage"))
    blanks_raw = data.get("blanks")
    if not isinstance(blanks_raw, list) or len(blanks_raw) != 10:
        raise _bad_json()
    _validate_markers(passage, 10)
    blanks: list[dict[str, Any]] = []
    seen: set[int] = set()
    given_count = 0
    for item in blanks_raw:
        if not isinstance(item, dict):
            raise _bad_json()
        no = item.get("no")
        if isinstance(no, bool) or not isinstance(no, int) or not 1 <= no <= 10 or no in seen:
            raise _bad_json()
        seen.add(no)
        answer = _required_text(item.get("answer"))
        if len(answer.split()) > 3:
            raise _bad_json()
        given_raw = item.get("given")
        if given_raw is None:
            given = None
        else:
            given = _text(given_raw)
            if not given:
                given = None
        if given is not None:
            given_count += 1
        blanks.append(
            {
                "no": no,
                "given": given,
                "answer": answer,
                "point": _required_text(item.get("point")),
                "explanation": _text(item.get("explanation")),
            }
        )
    if not 5 <= given_count <= 8:
        raise _bad_json()
    if not 150 <= _word_count(passage) <= 260:
        raise _bad_json()
    return {"passage": passage, "blanks": blanks}


def _parse_reading_cloze(data: dict[str, Any]) -> dict[str, Any]:
    passage = _required_text(data.get("passage"))
    questions_raw = data.get("questions")
    if not isinstance(questions_raw, list) or len(questions_raw) != 15:
        raise _bad_json()
    _validate_markers(passage, 15)
    questions: list[dict[str, Any]] = []
    for item in questions_raw:
        if not isinstance(item, dict):
            raise _bad_json()
        options_raw = item.get("options")
        if not isinstance(options_raw, list) or len(options_raw) != 4:
            raise _bad_json()
        options = [_required_text(option) for option in options_raw]
        if len(set(options)) != 4:
            raise _bad_json()
        answer = item.get("answer")
        if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer <= 3:
            raise _bad_json()
        questions.append(
            {
                "options": options,
                "answer": answer,
                "explanation": _required_text(item.get("explanation")),
            }
        )
    if not 180 <= _word_count(passage) <= 300:
        raise _bad_json()
    return {"passage": passage, "questions": questions}


async def _generate_exercise(
    db: AsyncSession,
    job: Job,
    params: dict[str, Any],
    *,
    endpoint: str,
    system_prompt: str,
    kind: str,
    parse,
    stem_builder,
) -> dict[str, Any]:
    principal = await _principal(db, job)
    call = await _request(
        db,
        principal,
        endpoint=endpoint,
        system_prompt=system_prompt,
        user_text=json.dumps(_gen_input(params), ensure_ascii=False),
        temperature=0.7,
    )
    try:
        parsed = parse(_extract_json(call["answer"]))
        stem, answer = stem_builder(parsed)
    except WorkerError:
        await _fail_json(db, principal, call, endpoint, "AI_BAD_JSON")
        raise
    item = ContentItem(
        subject="english",
        kind=kind,
        stem=stem,
        answer=answer,
        explanation={},
        source_type="ai_generated",
        verification_status="pending",
        created_by=job.user_id,
    )
    db.add(item)
    await db.commit()
    units = await _succeed(db, principal, call, endpoint)
    return {
        "itemId": item.id,
        "promptVersion": EXERCISE_PROMPT_VERSION,
        "units": units,
    }


@register(GRAMMAR_CLOZE_ENDPOINT)
async def grammar_cloze_generate(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}

    def stem_builder(parsed: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return (
            {
                "passage": parsed["passage"],
                "blanks": [
                    {"no": blank["no"], "given": blank["given"], "point": blank["point"]}
                    for blank in parsed["blanks"]
                ],
            },
            {
                "blanks": [
                    {
                        "no": blank["no"],
                        "answer": blank["answer"],
                        "explanation": blank["explanation"],
                    }
                    for blank in parsed["blanks"]
                ]
            },
        )

    return await _generate_exercise(
        db,
        job,
        params,
        endpoint=GRAMMAR_CLOZE_ENDPOINT,
        system_prompt=_GRAMMAR_CLOZE_SYSTEM,
        kind="practice_grammar_cloze",
        parse=_parse_grammar_cloze,
        stem_builder=stem_builder,
    )


@register(READING_CLOZE_ENDPOINT)
async def reading_cloze_generate(db: AsyncSession, job: Job) -> dict[str, Any]:
    params = job.params or {}

    def stem_builder(parsed: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return parsed, {}

    return await _generate_exercise(
        db,
        job,
        params,
        endpoint=READING_CLOZE_ENDPOINT,
        system_prompt=_READING_CLOZE_SYSTEM,
        kind="practice_cloze",
        parse=_parse_reading_cloze,
        stem_builder=stem_builder,
    )
