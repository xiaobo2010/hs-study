"""Bank API tests for the four synthetic question formats.

Every fixture here is self-authored (``paper="fixture"``, year 2030) and is NOT
a real gaokao item.  The tests pin the wire contract (camelCase), the public-row
filter, the grading rules and attempt isolation/permissions.
"""

import asyncio

from sqlalchemy import update

from app.db.engine import SessionLocal
from app.models import Attempt, ContentItem, User
from tests.conftest import auth_headers

BANK = "/api/v1/math/bank"
QUESTIONS = f"{BANK}/questions"
ATTEMPTS = f"{BANK}/attempts"
YEAR = 2030
PAPER = "fixture"
REVISION = "20261123"
COMMIT = "eb6a0f156948155093f0cc2e5344e03bbb764856"
OPTIONS = [{"key": key, "text": f"选项 {key}"} for key in "ABCD"]

DEFAULT_SCORING = {
    "single_choice": {"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
    "multiple_choice": {
        "max_score": 6,
        "rule_known": True,
        "strategy": "partial_credit",
        "partial_rule": {"all_correct": 6, "partial_no_wrong": 3, "any_wrong": 0},
    },
    "fill_blank": {"max_score": 10, "rule_known": True, "strategy": "per_blank"},
    "solution": {"max_score": 12, "rule_known": True, "strategy": "rubric"},
}


def _item(
    fmt,
    number,
    *,
    answer,
    paper=PAPER,
    year=YEAR,
    difficulty=2,
    difficulty_status="provided",
    verified=True,
    options=None,
    blank_count=0,
    subquestion_count=0,
    figures=None,
    scoring=None,
    explanation="参考解析：合成 fixture。",
    explanation_figures=None,
    needs_review=False,
    warnings=None,
    knowledge_point_ids=None,
    created_by=None,
    subject="math",
    source_type="bank",
    source_key=None,
):
    return ContentItem(
        subject=subject,
        kind="exercise",
        source_type=source_type,
        created_by=created_by,
        source_key=source_key or f"gaokao-math:{year}:{paper}:q{number:02d}",
        difficulty=difficulty,
        verification_status="verified" if verified else "pending",
        stem={
            "question_format": fmt,
            "title": f"合成 fixture 第 {number} 题",
            "text": f"合成题面 {number}",
            "options": options if options is not None else (
                OPTIONS if fmt in ("single_choice", "multiple_choice") else []
            ),
            "blank_count": blank_count,
            "subquestion_count": subquestion_count,
            "figures": figures or [],
            "source": {
                "year": year,
                "paper": paper,
                "number": number,
                "section": "single",
                "revision": REVISION,
                "repo_commit": COMMIT,
                "license": "CC BY-SA 4.0",
            },
            "scoring": scoring or DEFAULT_SCORING[fmt],
            "difficulty_status": difficulty_status,
            "needs_review": needs_review,
            "warnings": warnings or [],
        },
        answer=answer,
        explanation=(
            {"text": explanation, "figures": explanation_figures or []}
            if explanation else None
        ),
        knowledge_point_ids=knowledge_point_ids or [],
    )


def _single(number=1, **kwargs):
    return _item("single_choice", number, answer={"kind": "single", "value": "C"}, **kwargs)


def _multiple(number=2, **kwargs):
    return _item(
        "multiple_choice", number, answer={"kind": "multiple", "values": ["B", "C"]}, **kwargs
    )


def _fill(number=3, **kwargs):
    return _item(
        "fill_blank",
        number,
        answer={"kind": "fill", "blanks": [["2"], ["3", "3.0"]]},
        blank_count=2,
        **kwargs,
    )


def _solution(number=4, **kwargs):
    return _item(
        "solution",
        number,
        answer={
            "kind": "solution",
            "final": None,
            "subanswers": [
                {"label": "1", "text": "第一问参考值"},
                {"label": "2", "text": "第二问参考值"},
            ],
        },
        **kwargs,
    )


def _seed(*items):
    async def run():
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-fixture-owner", username="fixture", role="student")
            db.add(user)
            await db.flush()
            for item in items:
                if item.created_by == -1:
                    item.created_by = user.id
                db.add(item)
            await db.flush()
            ids = [item.id for item in items]
            await db.commit()
            return ids

    return asyncio.run(run())


def _attempt_row(attempt_id):
    async def run():
        async with SessionLocal() as db:
            return await db.get(Attempt, attempt_id)

    return asyncio.run(run())


def _set_verification(source_key, status_value):
    async def run():
        async with SessionLocal() as db:
            await db.execute(
                update(ContentItem)
                .where(ContentItem.source_key == source_key)
                .values(verification_status=status_value)
            )
            await db.commit()

    asyncio.run(run())


def test_bank_requires_login(client):
    assert client.get(f"{BANK}/papers").status_code == 401
    assert client.get(QUESTIONS).status_code == 401
    assert client.get(f"{QUESTIONS}/gaokao-math:2030:fixture:q01").status_code == 401
    assert client.post(
        ATTEMPTS, json={"source_key": "x", "answer": {"kind": "single", "value": "A"}}
    ).status_code == 401
    assert client.get(f"{ATTEMPTS}/1").status_code == 401


def test_public_filter_papers_and_pending_visibility(client):
    _seed(
        _single(1),
        _multiple(2),
        _fill(3),
        _item(
            "single_choice", 4, answer={"kind": "single", "value": "A"}, verified=False,
            figures=[{"path": "/math/figures/2030/fixture/q04.png", "alt": None, "status": "missing"}],
        ),
        _single(5, created_by=-1),
        _single(6, source_type="ai_generated"),
        _single(7, subject="english"),
        _single(8, verified=False, needs_review=True),
        _item("single_choice", 9, answer={"kind": "single", "value": "A"}, source_key="math-daily:1"),
        _item("single_choice", 10, answer={"kind": "single", "value": "A"}, paper="broken", year=2029),
    )
    headers = auth_headers()

    papers = client.get(f"{BANK}/papers", headers=headers).json()["papers"]
    assert {paper["paper"] for paper in papers} == {"fixture", "broken"}
    fixture = next(paper for paper in papers if paper["paper"] == PAPER)
    assert fixture["year"] == YEAR
    assert fixture["paperName"] == f"{YEAR}年fixture"
    # q01/q04/q08 are single_choice; private, ai_generated, english and
    # math-daily rows never reach this endpoint.
    assert fixture["counts"] == {
        "singleChoice": 3,
        "multipleChoice": 1,
        "fillBlank": 1,
        "solution": 0,
    }
    assert fixture["scoringKnown"] == {
        "singleChoice": True,
        "multipleChoice": True,
        "fillBlank": True,
        "solution": False,
    }

    verified_only = client.get(
        f"{BANK}/papers", headers=headers, params={"include_pending": "false"}
    ).json()
    fixture_verified = next(paper for paper in verified_only["papers"] if paper["paper"] == PAPER)
    assert fixture_verified["counts"] == {
        "singleChoice": 1,
        "multipleChoice": 1,
        "fillBlank": 1,
        "solution": 0,
    }

    items = client.get(QUESTIONS, headers=headers, params={"paper": PAPER}).json()["items"]
    assert {item["number"] for item in items} == {1, 2, 3, 4, 8}

    verified_items = client.get(
        QUESTIONS, headers=headers, params={"paper": PAPER, "include_pending": "false"}
    ).json()["items"]
    assert {item["number"] for item in verified_items} == {1, 2, 3}


def test_question_list_shape_and_filters(client):
    _seed(
        _single(
            1, difficulty=1,
            figures=[{"path": "/math/figures/2030/fixture/q01.png", "alt": "题图", "status": "ready"}],
            knowledge_point_ids=[7],
        ),
        _multiple(2, difficulty=2),
        _fill(
            3, difficulty=3,
            figures=[
                {"path": "/math/figures/2030/fixture/q03a.png", "alt": None, "status": "ready"},
                {"path": "/math/figures/2030/fixture/q03b.png", "alt": None, "status": "missing"},
            ],
        ),
        _solution(4, difficulty=2, needs_review=True, verified=False),
        _single(5, paper="second", year=YEAR + 1),
        _single(6, difficulty_status="unmapped"),
    )
    headers = auth_headers()

    body = client.get(QUESTIONS, headers=headers).json()
    assert set(body) == {"items", "nextCursor"}
    first = body["items"][0]
    assert set(first) == {
        "sourceKey", "title", "year", "paper", "paperName", "number",
        "questionFormat", "difficulty", "difficultyStatus", "difficultySource",
        "figureStatus", "needsReview",
        "verificationStatus", "answerable", "practiceReady", "scoring",
    }
    assert "answer" not in first and "explanation" not in first
    assert first["figureStatus"] == "ready"
    assert first["scoring"] == {"maxScore": 5.0, "strategy": "all_or_nothing", "ruleKnown": True}

    by_number = {
        entry["number"]: entry
        for entry in client.get(QUESTIONS, headers=headers, params={"paper": PAPER}).json()["items"]
    }
    assert by_number[3]["figureStatus"] == "missing"
    assert by_number[2]["figureStatus"] == "none"
    assert by_number[4]["needsReview"] is True
    assert by_number[4]["practiceReady"] is False
    assert by_number[6]["difficulty"] is None
    assert by_number[1]["difficulty"] == 1

    def numbers(params):
        return [
            item["number"]
            for item in client.get(QUESTIONS, headers=headers, params=params).json()["items"]
        ]

    assert numbers({"question_format": "fill_blank"}) == [3]
    assert set(numbers([
        ("question_format", "single_choice"),
        ("question_format", "fill_blank"),
    ])) == {1, 3, 5, 6}
    assert numbers({"difficulty": 3}) == [3]
    assert numbers({"difficulty": 2}) == [2, 4, 5]
    assert numbers({"knowledge_point_id": 7}) == [1]
    assert numbers({"has_figure": "true"}) == [1, 3]
    assert numbers({"needs_review": "true"}) == [4]
    assert {item["year"] for item in client.get(
        QUESTIONS, headers=headers, params=[("year", YEAR), ("year", YEAR + 1)]
    ).json()["items"]} == {YEAR, YEAR + 1}
    assert numbers({"year": 2001}) == []

    bad_format = client.get(QUESTIONS, headers=headers, params={"question_format": "essay"})
    assert bad_format.status_code == 422
    assert bad_format.json()["error"]["code"] == "invalid_question_format"
    bad_cursor = client.get(QUESTIONS, headers=headers, params={"cursor": "not-base64"})
    assert bad_cursor.status_code == 422
    assert bad_cursor.json()["error"]["code"] == "invalid_cursor"


def test_question_pagination_cursor(client):
    _seed(*[_single(number) for number in range(1, 6)])
    headers = auth_headers()
    seen = []
    cursor = None
    for _ in range(10):
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = client.get(QUESTIONS, headers=headers, params=params).json()
        seen.extend(item["number"] for item in body["items"])
        cursor = body["nextCursor"]
        if cursor is None:
            break
    assert seen == [1, 2, 3, 4, 5]


def test_question_detail_hides_answer_and_explanation(client):
    _seed(
        _single(1),
        _multiple(
            2,
            figures=[{"path": "/math/figures/2030/fixture/q02.png", "alt": "示意图", "status": "pending"}],
        ),
        _solution(4, explanation=None, subquestion_count=2),
        _single(5, verified=False, needs_review=True),
        _single(6, created_by=-1),
        _single(7),
    )
    _set_verification(f"gaokao-math:{YEAR}:{PAPER}:q07", "failed")

    headers = auth_headers()
    body = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q01", headers=headers).json()
    assert "answer" not in body and "explanation" not in body
    assert body["hasExplanation"] is True
    assert set(body["stem"]) == {
        "text", "rawText", "options", "blankCount", "subquestionCount", "figures",
        "difficultyStatus", "difficultySource",
    }
    assert set(body["stem"]["options"][0]) == {"key", "text", "rawText", "figure"}
    assert body["attribution"] == f"{YEAR}年fixture · DxAThing 汇编（CC BY-SA 4.0）"
    assert body["practiceReady"] is True
    assert body["scoring"]["ruleSource"] is None
    assert body["answerable"] is True

    multiple = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q02", headers=headers).json()
    assert multiple["stem"]["figures"][0]["status"] == "pending"
    assert multiple["figureStatus"] == "pending"
    assert multiple["scoring"]["partialRule"]["partial_no_wrong"] == 3
    assert multiple["hasExplanation"] is True
    # pending figure: practice is allowed, "complete" is not claimed
    assert multiple["answerable"] is True
    assert multiple["practiceReady"] is False

    solution = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q04", headers=headers).json()
    assert solution["subquestionLabels"] == ["1", "2"]
    assert solution["stem"]["subquestionCount"] == 2
    assert solution["hasExplanation"] is False
    assert solution["answerable"] is False
    assert solution["practiceReady"] is False

    pending = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q05", headers=headers)
    assert pending.status_code == 200
    assert pending.json()["practiceReady"] is False
    assert pending.json()["needsReview"] is True

    for key in (
        f"gaokao-math:{YEAR}:{PAPER}:q06",
        f"gaokao-math:{YEAR}:{PAPER}:q07",
        "gaokao-math:1999:missing:q01",
        "math-daily:1",
    ):
        missing = client.get(f"{QUESTIONS}/{key}", headers=headers)
        assert missing.status_code == 404, key
        assert missing.json()["error"]["code"] == "bank_question_not_found"


def test_single_choice_attempt(client):
    _seed(_single(1))
    headers = auth_headers()
    right = client.post(ATTEMPTS, headers=headers, json={
        "sourceKey": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "durationS": 95,
        "answer": {"kind": "single", "value": " c "},
    })
    assert right.status_code == 200, right.text
    body = right.json()
    assert body["correct"] is True
    assert body["selfAssessedCorrect"] is None
    assert body["score"] == 5.0 and body["maxScore"] == 5.0
    assert body["scoreStatus"] == "scored"
    assert body["rule"] == {"strategy": "all_or_nothing", "known": True, "method": "all_or_nothing"}
    assert body["detail"]["perOption"] == {"A": False, "B": False, "C": True, "D": False}
    assert body["detail"]["selected"] == ["C"]
    assert body["expected"] == {"kind": "single", "value": "C"}
    assert body["explanation"]["text"].startswith("参考解析")
    assert body["submittedAnswer"] == {"kind": "single", "value": "C"}
    assert body["verificationStatus"] == "verified"

    wrong = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "single", "value": "A"},
    }).json()
    assert wrong["correct"] is False
    assert wrong["score"] == 0.0
    assert wrong["scoreStatus"] == "scored"

    invalid = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "single", "value": "E"},
    })
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "bank_answer_invalid"

    mismatch = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "multiple", "values": ["B"]},
    })
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "bank_answer_kind_mismatch"

    row = _attempt_row(wrong["attemptId"])
    assert row.correct is False
    assert row.content_item_id is not None
    assert row.duration_s is None
    assert row.raw_answer["answer"] == {"kind": "single", "value": "A"}
    assert row.raw_answer["result"]["score_status"] == "scored"


def test_multiple_choice_partial_credit_and_unknown_rule(client):
    _seed(
        _multiple(2),
        _multiple(
            3,
            scoring={"max_score": None, "rule_known": False, "strategy": "partial_credit"},
        ),
    )
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q02"

    def submit(source_key, values):
        return client.post(
            ATTEMPTS, headers=headers,
            json={"source_key": source_key, "answer": {"kind": "multiple", "values": values}},
        )

    full = submit(key, ["B", "C"]).json()
    assert full["correct"] is True
    assert full["score"] == 6.0 and full["scoreStatus"] == "scored"
    assert full["rule"] == {"strategy": "partial_credit", "known": True, "method": "partial_rule"}
    assert full["detail"]["perOption"] == {"A": False, "B": True, "C": True, "D": False}
    assert full["detail"]["selected"] == ["B", "C"]

    assert submit(key, ["C", "B"]).json()["score"] == 6.0
    assert submit(key, ["BC"]).json()["score"] == 6.0
    assert submit(key, ["B", "B", "C"]).json()["score"] == 6.0

    single_selected = submit(key, ["B"]).json()
    assert single_selected["correct"] is False
    assert single_selected["score"] == 3.0
    assert single_selected["scoreStatus"] == "scored"

    wrong_pick = submit(key, ["B", "D"]).json()
    assert wrong_pick["correct"] is False
    assert wrong_pick["score"] == 0.0

    for values in ([], ["E"], ["B", "E"]):
        response = submit(key, values)
        assert response.status_code == 422, values
        assert response.json()["error"]["code"] == "bank_answer_invalid"

    unknown_key = f"gaokao-math:{YEAR}:{PAPER}:q03"
    unknown = submit(unknown_key, ["B"]).json()
    assert unknown["correct"] is False
    assert unknown["score"] is None
    assert unknown["scoreStatus"] == "rule_unknown"
    assert unknown["rule"] == {"strategy": "partial_credit", "known": False, "method": None}
    assert unknown["detail"]["perOption"]["B"] is True

    unknown_full = submit(unknown_key, ["B", "C"]).json()
    assert unknown_full["correct"] is True
    assert unknown_full["score"] is None
    assert unknown_full["scoreStatus"] == "rule_unknown"


def test_single_choice_unknown_rule_still_judges_correctness(client):
    _seed(
        _single(1, scoring={"max_score": None, "rule_known": False, "strategy": "all_or_nothing"})
    )
    headers = auth_headers()
    body = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "single", "value": "C"},
    }).json()
    assert body["correct"] is True
    assert body["score"] is None
    assert body["scoreStatus"] == "rule_unknown"
    assert body["rule"]["known"] is False


def test_fill_blank_per_blank_equivalence_and_errors(client):
    _seed(
        _fill(3),
        _item(
            "fill_blank", 4, answer={"kind": "fill", "blanks": [["[1,+∞)"]]},
            blank_count=1, scoring={"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
        ),
        _item(
            "fill_blank", 5, answer={"kind": "fill", "blanks": [["2"], ["3"]]},
            blank_count=2, scoring={"max_score": 6, "rule_known": True, "strategy": "all_or_nothing"},
        ),
    )
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q03"

    def submit(source_key, blanks):
        return client.post(
            ATTEMPTS, headers=headers,
            json={"source_key": source_key, "answer": {"kind": "fill", "blanks": blanks}},
        )

    full = submit(key, ["2", "3"]).json()
    assert full["correct"] is True
    assert full["score"] == 10.0
    assert full["scoreStatus"] == "scored"
    assert [entry["matched"] for entry in full["detail"]["perBlank"]] == [True, True]
    assert full["detail"]["perBlank"][1]["accepted"] == ["3", "3.0"]
    assert full["detail"]["perBlank"][0]["label"] == "1"

    partial = submit(key, ["2", "4"]).json()
    assert partial["correct"] is False
    assert partial["score"] == 5.0
    assert [entry["matched"] for entry in partial["detail"]["perBlank"]] == [True, False]

    equivalent = submit(key, ["\\frac{4}{2}", "3.0"]).json()
    assert equivalent["correct"] is True
    assert equivalent["score"] == 10.0

    interval = submit(f"gaokao-math:{YEAR}:{PAPER}:q04", ["x>=1"]).json()
    assert interval["correct"] is True
    assert interval["score"] == 5.0

    all_or_nothing = submit(f"gaokao-math:{YEAR}:{PAPER}:q05", ["2", "4"]).json()
    assert all_or_nothing["correct"] is False
    assert all_or_nothing["score"] == 0.0
    assert all_or_nothing["scoreStatus"] == "scored"

    for blanks in (["2"], ["2", "3", "4"], ["2", " "], ["2", "x" * 501], []):
        response = submit(key, blanks)
        assert response.status_code == 422, blanks
        assert response.json()["error"]["code"] == "bank_answer_invalid"


def test_solution_first_submit_and_self_grade(client):
    _seed(_solution(4))
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q04"

    first = client.post(ATTEMPTS, headers=headers, json={
        "source_key": key, "answer": {"kind": "solution", "text": "我的解答"},
    })
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["correct"] is None
    assert body["selfAssessedCorrect"] is None
    assert body["score"] is None
    assert body["scoreStatus"] == "none"
    assert body["maxScore"] == 12.0
    assert body["detail"] is None
    assert body["expected"]["kind"] == "solution"
    assert body["explanation"]["text"].startswith("参考解析")
    assert _attempt_row(body["attemptId"]).correct is None

    graded = client.post(ATTEMPTS, headers=headers, json={
        "source_key": key,
        "answer": {
            "kind": "solution",
            "text": "我的解答（更新）",
            "self_grade": {
                "self_score": 7,
                "subchecks": [{"label": "1", "correct": True}, {"label": "2", "correct": False}],
            },
        },
    })
    assert graded.status_code == 200, graded.text
    graded_body = graded.json()
    assert graded_body["correct"] is None
    assert graded_body["selfAssessedCorrect"] is False
    assert graded_body["score"] == 7.0
    assert graded_body["scoreStatus"] == "self"
    assert graded_body["rule"]["known"] is True
    assert graded_body["rule"]["method"] == "self_assessment"
    assert graded_body["detail"]["perSub"] == [
        {"label": "1", "correct": True},
        {"label": "2", "correct": False},
    ]
    row = _attempt_row(graded_body["attemptId"])
    assert row.correct is None
    assert row.raw_answer["answer"]["self_grade"]["self_score"] == 7
    assert row.raw_answer["answer"]["self_grade"]["subchecks"][1]["correct"] is False
    assert row.raw_answer["result"]["self_assessed_correct"] is False

    all_right = client.post(ATTEMPTS, headers=headers, json={
        "source_key": key,
        "answer": {
            "kind": "solution", "text": "解答",
            "self_grade": {"subchecks": [{"label": "1", "correct": True}, {"label": "2", "correct": True}]},
        },
    }).json()
    assert all_right["selfAssessedCorrect"] is True
    assert all_right["correct"] is None
    assert all_right["score"] is None
    assert all_right["scoreStatus"] == "self"

    # A solution self-grade never becomes an objective mistake.
    assert client.get("/api/v1/math/mistakes", headers=headers).json() == []


def test_solution_self_grade_bounds_and_errors(client):
    _seed(
        _solution(4),
        _item(
            "solution", 6,
            answer={"kind": "solution", "final": None, "subanswers": []},
            scoring={"max_score": None, "rule_known": False, "strategy": "rubric"},
        ),
    )
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q04"

    for bad in (12.5, -0.5, 100):
        response = client.post(ATTEMPTS, headers=headers, json={
            "source_key": key,
            "answer": {"kind": "solution", "text": "解答", "self_grade": {"self_score": bad}},
        })
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "bank_self_score_out_of_range"

    empty_self = client.post(ATTEMPTS, headers=headers, json={
        "source_key": key,
        "answer": {"kind": "solution", "text": "解答", "self_grade": {}},
    })
    assert empty_self.status_code == 422
    assert empty_self.json()["error"]["code"] == "bank_answer_invalid"

    no_max_key = f"gaokao-math:{YEAR}:{PAPER}:q06"
    without_max = client.post(ATTEMPTS, headers=headers, json={
        "source_key": no_max_key,
        "answer": {"kind": "solution", "text": "解答", "self_grade": {"self_score": 3}},
    })
    assert without_max.status_code == 422
    assert without_max.json()["error"]["code"] == "bank_self_score_without_max"

    subchecks_only = client.post(ATTEMPTS, headers=headers, json={
        "source_key": no_max_key,
        "answer": {
            "kind": "solution", "text": "解答",
            "self_grade": {"subchecks": [{"label": "1", "correct": True}]},
        },
    })
    assert subchecks_only.status_code == 200
    assert subchecks_only.json()["score"] is None
    assert subchecks_only.json()["scoreStatus"] == "self"
    assert subchecks_only.json()["selfAssessedCorrect"] is True
    assert subchecks_only.json()["maxScore"] is None

    for payload in (
        {"kind": "solution", "text": " "},
        {"kind": "solution", "text": "x" * 4001},
        {"kind": "solution"},
    ):
        response = client.post(ATTEMPTS, headers=headers, json={"source_key": key, "answer": payload})
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "bank_answer_invalid"


def test_pending_rows_are_answerable_but_never_complete(client):
    _seed(
        # pending + known answer + missing figure: practice allowed, not complete
        _single(
            1, verified=False,
            figures=[{"path": "/math/figures/2030/fixture/q01.png", "alt": None, "status": "missing"}],
        ),
        # pending + duplicate option text: ambiguous, not answerable
        _item(
            "single_choice", 2,
            answer={"kind": "single", "value": "C"},
            verified=False,
            options=[
                {"key": "A", "text": "3"},
                {"key": "B", "text": "3"},
                {"key": "C", "text": "6"},
                {"key": "D", "text": "8"},
            ],
            warnings=["duplicate_option_text"],
            needs_review=True,
        ),
        # pending solution without an answer key but with a reference solution
        _item(
            "solution", 3,
            answer=None,
            verified=False,
            subquestion_count=1,
            scoring={"max_score": 12, "rule_known": True, "strategy": "rubric"},
        ),
    )
    headers = auth_headers()

    single = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q01", headers=headers).json()
    assert single["answerable"] is True
    assert single["practiceReady"] is False
    attempt = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "single", "value": "C"},
    })
    assert attempt.status_code == 200, attempt.text
    assert attempt.json()["verificationStatus"] == "pending"
    assert attempt.json()["score"] == 5.0

    duplicate = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q02", headers=headers).json()
    assert duplicate["answerable"] is False
    assert duplicate["practiceReady"] is False
    blocked = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q02",
        "answer": {"kind": "single", "value": "C"},
    })
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "bank_question_not_answerable"

    solution = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q03", headers=headers).json()
    assert solution["answerable"] is True
    assert solution["practiceReady"] is False
    graded = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q03",
        "answer": {
            "kind": "solution", "text": "作答",
            "self_grade": {"subchecks": [{"label": "1", "correct": True}]},
        },
    })
    assert graded.status_code == 200, graded.text
    assert graded.json()["scoreStatus"] == "self"
    assert graded.json()["correct"] is None


def test_attempt_isolation_and_get(client):
    _seed(_single(1), _single(2, explanation=None))
    headers = auth_headers()
    created = client.post(ATTEMPTS, headers=headers, json={
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:q01",
        "answer": {"kind": "single", "value": "C"},
    }).json()

    fetched = client.get(f"{ATTEMPTS}/{created['attemptId']}", headers=headers)
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["attemptId"] == created["attemptId"]
    assert body["correct"] is True
    assert body["score"] == created["score"]
    assert body["expected"] == {"kind": "single", "value": "C"}
    assert body["explanation"]["text"].startswith("参考解析")
    assert body["submittedAnswer"] == {"kind": "single", "value": "C"}
    assert body["createdAt"]

    other = auth_headers(uid="uid-other", username="other")
    hidden = client.get(f"{ATTEMPTS}/{created['attemptId']}", headers=other)
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "attempt_not_found"
    assert client.get(f"{ATTEMPTS}/999999", headers=headers).status_code == 404

    unknown = client.post(ATTEMPTS, headers=headers, json={
        "source_key": "gaokao-math:1999:nope:q01",
        "answer": {"kind": "single", "value": "A"},
    })
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "bank_question_not_found"


def test_verified_without_answer_is_not_answerable(client):
    _seed(_item("single_choice", 1, answer=None))
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q01"
    detail = client.get(f"{QUESTIONS}/{key}", headers=headers).json()
    assert detail["practiceReady"] is False
    assert detail["answerable"] is False
    response = client.post(ATTEMPTS, headers=headers, json={
        "source_key": key, "answer": {"kind": "single", "value": "A"},
    })
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "bank_question_not_answerable"


def test_multiple_rule_must_be_complete_and_consistent(client):
    cases = {
        11: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "any_wrong": 0}},
        12: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "partial_no_wrong": 3}},
        13: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 5, "partial_no_wrong": 3, "any_wrong": 0}},
        14: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "partial_no_wrong": 3, "any_wrong": 1}},
        15: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "partial_no_wrong": 7, "any_wrong": 0}},
        16: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "full": 5, "partial_no_wrong": 3, "any_wrong": 0}},
        17: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": float("nan"), "partial_no_wrong": 3, "any_wrong": 0}},
        18: {"max_score": 6, "rule_known": True, "strategy": "partial_credit",
             "partial_rule": {"all_correct": 6, "partial_no_wrong": float("inf"), "any_wrong": 0}},
    }
    _seed(*[
        _item("multiple_choice", number, answer={"kind": "multiple", "values": ["B", "C"]},
              scoring=scoring, paper="incomplete")
        for number, scoring in cases.items()
    ])
    headers = auth_headers()

    papers = client.get(f"{BANK}/papers", headers=headers, params={"paper": "incomplete"}).json()["papers"]
    assert papers[0]["scoringKnown"]["multipleChoice"] is False

    for number in cases:
        key = f"gaokao-math:{YEAR}:incomplete:q{number:02d}"
        detail = client.get(f"{QUESTIONS}/{key}", headers=headers).json()
        assert detail["scoring"]["ruleKnown"] is False, number

        def submit(values, key=key):
            return client.post(ATTEMPTS, headers=headers, json={
                "source_key": key,
                "answer": {"kind": "multiple", "values": values},
            }).json()

        full = submit(["B", "C"])
        assert full["correct"] is True, number
        assert full["score"] is None, number
        assert full["scoreStatus"] == "rule_unknown", number
        assert full["rule"]["known"] is False, number
        assert full["rule"]["method"] is None, number

        partial = submit(["B"])
        assert partial["correct"] is False, number
        assert partial["score"] is None, number
        assert partial["scoreStatus"] == "rule_unknown", number


def test_multiple_all_or_nothing_is_valid_when_explicit(client):
    _seed(
        _multiple(
            1,
            scoring={"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
        )
    )
    headers = auth_headers()
    key = f"gaokao-math:{YEAR}:{PAPER}:q01"

    def submit(values):
        return client.post(ATTEMPTS, headers=headers, json={
            "source_key": key,
            "answer": {"kind": "multiple", "values": values},
        }).json()

    full = submit(["B", "C"])
    assert full["correct"] is True
    assert full["score"] == 5.0
    assert full["scoreStatus"] == "scored"
    assert full["rule"] == {"strategy": "all_or_nothing", "known": True, "method": "all_or_nothing"}

    partial = submit(["B"])
    assert partial["correct"] is False
    assert partial["score"] == 0.0
    assert partial["scoreStatus"] == "scored"


def test_non_finite_max_score_is_unknown_but_still_judges(client):
    _seed(
        _item("single_choice", 1, answer={"kind": "single", "value": "C"},
              scoring={"max_score": float("nan"), "rule_known": True, "strategy": "all_or_nothing"}),
        _item("fill_blank", 2, answer={"kind": "fill", "blanks": [["2"]]}, blank_count=1,
              scoring={"max_score": float("inf"), "rule_known": True, "strategy": "all_or_nothing"}),
    )
    headers = auth_headers()

    single_key = f"gaokao-math:{YEAR}:{PAPER}:q01"
    detail = client.get(f"{QUESTIONS}/{single_key}", headers=headers).json()
    assert detail["scoring"]["maxScore"] is None
    assert detail["scoring"]["ruleKnown"] is False
    single = client.post(ATTEMPTS, headers=headers, json={
        "source_key": single_key, "answer": {"kind": "single", "value": "C"},
    }).json()
    assert single["correct"] is True
    assert single["score"] is None
    assert single["scoreStatus"] == "rule_unknown"

    fill_key = f"gaokao-math:{YEAR}:{PAPER}:q02"
    fill = client.post(ATTEMPTS, headers=headers, json={
        "source_key": fill_key, "answer": {"kind": "fill", "blanks": ["2"]},
    }).json()
    assert fill["correct"] is True
    assert fill["score"] is None
    assert fill["scoreStatus"] == "rule_unknown"


def test_per_blank_equal_split_and_weight_guard(client):
    _seed(
        _fill(1),
        _item("fill_blank", 2, answer={"kind": "fill", "blanks": [["2"], ["3"]]}, blank_count=2,
              scoring={"max_score": 10, "rule_known": True, "strategy": "per_blank",
                       "weights": [4, 6]}),
        _item("fill_blank", 3, answer={"kind": "fill", "blanks": [["2"], ["3"]]}, blank_count=2,
              scoring={"max_score": 10, "rule_known": True, "strategy": "per_blank",
                       "partial_rule": {"full": 10, "partial": 5, "zero": 0}}),
    )
    headers = auth_headers()

    equal_key = f"gaokao-math:{YEAR}:{PAPER}:q01"
    partial = client.post(ATTEMPTS, headers=headers, json={
        "source_key": equal_key, "answer": {"kind": "fill", "blanks": ["2", "4"]},
    }).json()
    assert partial["score"] == 5.0
    assert partial["rule"]["known"] is True
    assert partial["rule"]["method"] == "per_blank_equal_split"

    for number in (2, 3):
        key = f"gaokao-math:{YEAR}:{PAPER}:q{number:02d}"
        detail = client.get(f"{QUESTIONS}/{key}", headers=headers).json()
        assert detail["scoring"]["ruleKnown"] is False, number
        result = client.post(ATTEMPTS, headers=headers, json={
            "source_key": key, "answer": {"kind": "fill", "blanks": ["2", "4"]},
        }).json()
        assert result["correct"] is False, number
        assert result["score"] is None, number
        assert result["scoreStatus"] == "rule_unknown", number
        assert result["rule"]["method"] is None, number


def test_single_choice_rejects_non_all_or_nothing_strategy(client):
    _seed(
        _single(1, scoring={"max_score": 5, "rule_known": True, "strategy": "manual"}),
        _single(2, scoring={"max_score": 5, "rule_known": True, "strategy": "all_or_nothing",
                            "partial_rule": {"full": 5, "partial": 3, "zero": 0}}),
    )
    headers = auth_headers()
    for number in (1, 2):
        key = f"gaokao-math:{YEAR}:{PAPER}:q{number:02d}"
        detail = client.get(f"{QUESTIONS}/{key}", headers=headers).json()
        assert detail["scoring"]["ruleKnown"] is False, number
        result = client.post(ATTEMPTS, headers=headers, json={
            "source_key": key, "answer": {"kind": "single", "value": "C"},
        }).json()
        assert result["correct"] is True, number
        assert result["score"] is None, number
        assert result["scoreStatus"] == "rule_unknown", number


def test_figure_status_includes_option_figures(client):
    def option_figure(status):
        return {
            "key": "A",
            "text": None,
            "raw_text": None,
            "figure": {
                "path": "/math/figures/2030/fixture/opt.png",
                "alt": "图选项",
                "status": status,
                "source_ref": "fixture",
                "kind": "bitmap",
                "sha256": None,
            },
        }

    def options_with(status):
        return [
            option_figure(status),
            {"key": "B", "text": "选项 B"},
            {"key": "C", "text": "选项 C"},
            {"key": "D", "text": "选项 D"},
        ]

    _seed(
        # only a ready option figure
        _item("single_choice", 1, answer={"kind": "single", "value": "C"},
              options=options_with("ready")),
        # only a pending option figure
        _item("single_choice", 2, answer={"kind": "single", "value": "C"},
              options=options_with("pending")),
        # only a missing option figure
        _item("single_choice", 3, answer={"kind": "single", "value": "C"},
              options=options_with("missing")),
        # no figures at all
        _single(4),
        # missing explanation figure must block "complete" but stay off the
        # pre-submit figure surface
        _single(5, explanation_figures=[{
            "path": "/math/figures/2030/fixture/q05_solution.png",
            "alt": "解析图", "status": "missing", "source_ref": "fixture",
            "kind": "bitmap", "sha256": None,
        }]),
        # ready explanation figure is complete and still not a public figure
        _single(6, explanation_figures=[{
            "path": "/math/figures/2030/fixture/q06_solution.png",
            "alt": "解析图", "status": "ready", "source_ref": "fixture",
            "kind": "bitmap", "sha256": None,
        }]),
    )
    headers = auth_headers()

    by_number = {
        item["number"]: item
        for item in client.get(QUESTIONS, headers=headers, params={"paper": PAPER}).json()["items"]
    }
    assert by_number[1]["figureStatus"] == "ready"
    assert by_number[2]["figureStatus"] == "pending"
    assert by_number[3]["figureStatus"] == "missing"
    assert by_number[4]["figureStatus"] == "none"
    assert by_number[5]["figureStatus"] == "none"
    assert by_number[6]["figureStatus"] == "none"

    assert by_number[1]["practiceReady"] is True
    assert by_number[2]["practiceReady"] is False
    assert by_number[3]["practiceReady"] is False
    assert by_number[5]["practiceReady"] is False
    assert by_number[6]["practiceReady"] is True

    def numbers(params):
        return [
            item["number"]
            for item in client.get(QUESTIONS, headers=headers, params=params).json()["items"]
        ]

    assert numbers({"has_figure": "true"}) == [1, 2, 3]
    assert numbers({"has_figure": "false"}) == [4, 5, 6]

    detail = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q01", headers=headers).json()
    assert "explanation" not in detail
    assert detail["figureStatus"] == "ready"
    assert detail["stem"]["figures"] == []
    assert detail["stem"]["options"][0]["figure"]["status"] == "ready"
    assert detail["stem"]["options"][0]["text"] is None

    missing_detail = client.get(
        f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q03", headers=headers
    ).json()
    assert missing_detail["figureStatus"] == "missing"
    assert missing_detail["practiceReady"] is False
