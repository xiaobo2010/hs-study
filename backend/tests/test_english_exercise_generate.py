import json
import time

import pytest
from sqlalchemy import select

from app.ai import providers
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models import ContentItem
from tests.conftest import auth_headers

GRAMMAR_PASSAGE = (
    "Tea drinking in China goes back thousands of years, and the way people prepare it has "
    "changed little over time. According to a well-known legend, tea ___1___ (discover) quite "
    "by accident when some leaves drifted into a pot of boiling water kept by Emperor Shen "
    "Nong. He tasted the liquid, found it refreshing, and ___2___ (slow) the drink spread "
    "across the country. Over the centuries, growing and serving tea became ___3___ art of "
    "daily life, with whole villages proud of the leaves they produced. In the past, tea "
    "houses were social centres ___4___ people gathered to talk, play board games, or simply "
    "watch the world go by. Even today, elderly residents of Chengdu spend whole afternoons "
    "in bamboo chairs, while ___5___ (they) grandchildren are learning to enjoy tea beside "
    "them. Visitors are often surprised by how ___6___ (relax) an afternoon can become with "
    "nothing but a cup of tea and good company, and many go home ___7___ (try) to recreate "
    "the experience. Perhaps that is ___8___ tea culture has lasted so long in a fast-moving "
    "world: it offers people a rare moment of ___9___ (calm) wherever they live. Today, tea "
    "___10___ (serve) not only in China but in cafes around the world."
)

GRAMMAR_BLANKS = [
    {"no": 1, "given": "discover", "answer": "was discovered", "point": "谓语·被动语态", "explanation": "主语 tea 与 discover 为被动关系。"},
    {"no": 2, "given": "slow", "answer": "slowly", "point": "词性转换·形→副", "explanation": "修饰动词 spread。"},
    {"no": 3, "given": None, "answer": "an", "point": "冠词", "explanation": "元音音素开头的单数可数名词。"},
    {"no": 4, "given": None, "answer": "where", "point": "定语从句", "explanation": "先行词为地点。"},
    {"no": 5, "given": "they", "answer": "their", "point": "代词·物主格", "explanation": "修饰名词 grandchildren。"},
    {"no": 6, "given": "relax", "answer": "relaxing", "point": "词性转换·分词形容词", "explanation": "how + adj 结构。"},
    {"no": 7, "given": "try", "answer": "trying", "point": "非谓语·现在分词", "explanation": "go home doing 伴随状语。"},
    {"no": 8, "given": None, "answer": "why", "point": "表语从句", "explanation": "说明原因。"},
    {"no": 9, "given": "calm", "answer": "calm", "point": "词性转换·形→名", "explanation": "作介词宾语。"},
    {"no": 10, "given": "serve", "answer": "is served", "point": "谓语·被动语态", "explanation": "一般现在时被动。"},
]


def grammar_payload(blanks=None, passage=None):
    return {"passage": passage or GRAMMAR_PASSAGE, "blanks": blanks or GRAMMAR_BLANKS}


READING_PASSAGE = (
    "Zhou Kai was the fastest boy in his class until the accident. One wet afternoon, he "
    "slipped on the stairs and badly ___1___ his right leg. The doctor's words were hard to "
    "___2___: no running for six months. At first Zhou Kai ___3___ in his room, refusing to "
    "see anyone. His teammates visited with fruit and jokes, but he only stared at the "
    "ceiling. What he had lost was not just a ___4___ — it was the only identity he knew. "
    "Without the track, he felt like a battery with no ___5___. The change came from his "
    "deskmate, a quiet girl named Su Qing who drew in her notebook all day. She never told "
    "him to be ___6___. Instead, she simply put a sketch of him mid-stride on his desk, with "
    "a ___7___ he would never forget. Week by week, Zhou Kai found new ___8___ to grow. He "
    "learned to analyse races like a ___9___, spotting where champions wasted steps. He "
    "timed his teammates, wrote training ___10___ for them, and discovered that his ___11___ "
    "could help others even when his legs could not. When he finally returned to the track "
    "that autumn, Zhou Kai was slower than before. But he ran with a ___12___ he had never "
    "had as the fastest boy. His teammates, now stronger because of his plans, ran ___13___ "
    "him to the finish line. Six months off the track had not ___14___ him. It had rebuilt "
    "him, and everyone who watched him ___15___ quietly understood that."
)

READING_WORDS = [
    ("injured treated wrapped lifted", 0), ("spell accept prove repeat", 1),
    ("studied waited hid trained", 2), ("prize hobby game medal", 0),
    ("power label box price", 0), ("patient brave careful polite", 1),
    ("rule warning message signature", 2), ("ways orders rooms tools", 0),
    ("fan coach judge patient", 1), ("reports plans letters posters", 1),
    ("speed strength knowledge height", 2), ("purpose fear burden doubt", 0),
    ("alongside behind beyond without", 0), ("saved broken taught changed", 1),
    ("run fall smile cry", 0),
]


def reading_payload(questions=None, passage=None):
    items = questions or [
        {"options": words.split(), "answer": answer, "explanation": "上下文线索。"}
        for words, answer in READING_WORDS
    ]
    return {"passage": passage or READING_PASSAGE, "questions": items}


def chat_body(data: dict) -> dict:
    content = json.dumps(data, ensure_ascii=False)
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
    }


@pytest.fixture()
def ai_ready(monkeypatch: pytest.MonkeyPatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    return ai


def wait_job(client, job_id: int, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers()).json()
        assert body["status"] in ("pending", "running", "done", "failed"), body
        if body["status"] in ("done", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.05)


def fetch_generated_item(item_id: int) -> ContentItem:
    import asyncio

    async def run() -> ContentItem:
        async with SessionLocal() as db:
            item = await db.get(ContentItem, item_id)
            assert item is not None
            return item

    return asyncio.run(run())


def test_grammar_cloze_generate_creates_pending_item(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        system = payload["messages"][0]["content"]
        assert "语法填空命题人" in system
        assert "题型规格" in system
        return chat_body(grammar_payload())

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "grammar_cloze", "topic": "传统文化", "difficulty": "基础"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "done", job
    result = job["result"]
    assert result["promptVersion"] == "english-exercise-v1"
    assert result["itemId"] > 0

    item = fetch_generated_item(result["itemId"])
    assert item.subject == "english"
    assert item.kind == "practice_grammar_cloze"
    assert item.source_type == "ai_generated"
    assert item.verification_status == "pending"
    assert len(item.stem["blanks"]) == 10
    assert item.stem["blanks"][2]["given"] is None
    assert len(item.answer["blanks"]) == 10
    assert item.answer["blanks"][0]["answer"] == "was discovered"

    sets = client.get("/api/v1/english/practice/sets", headers=auth_headers()).json()
    assert sets["grammarCloze"]["passage"] == GRAMMAR_PASSAGE
    assert len(sets["grammarCloze"]["blanks"]) == 10
    assert sets["grammarCloze"]["blanks"][0]["answer"] == "was discovered"


def test_grammar_cloze_rejects_missing_blank(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        return chat_body(grammar_payload(blanks=GRAMMAR_BLANKS[:9]))

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "grammar_cloze"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"


def test_reading_cloze_generate_creates_pending_item(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        system = payload["messages"][0]["content"]
        assert "完形填空命题人" in system
        assert "考查维度" in system
        return chat_body(reading_payload())

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "reading_cloze", "topic": "人与自我", "difficulty": "中档"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "done", job
    result = job["result"]
    assert result["promptVersion"] == "english-exercise-v1"

    item = fetch_generated_item(result["itemId"])
    assert item.kind == "practice_cloze"
    assert item.source_type == "ai_generated"
    assert item.verification_status == "pending"
    assert len(item.stem["questions"]) == 15
    assert len(item.stem["questions"][0]["options"]) == 4
    assert item.stem["questions"][1]["answer"] == 1

    sets = client.get("/api/v1/english/practice/sets", headers=auth_headers()).json()
    assert len(sets["cloze"]["questions"]) == 15
    assert sets["cloze"]["questions"][0]["answer"] == 0


def test_reading_cloze_rejects_duplicate_options(client, ai_ready, monkeypatch):
    bad = []
    for index, (words, answer) in enumerate(READING_WORDS):
        options = words.split()
        if index == 0:
            options = ["injured", "injured", "wrapped", "lifted"]
        bad.append({"options": options, "answer": answer, "explanation": "线索。"})

    async def fake_completion(payload, invocation=None):
        return chat_body(reading_payload(questions=bad))

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "reading_cloze"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"


def test_practice_generate_rejects_unknown_type(client, ai_ready):
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "vocab"},
    )
    assert response.status_code == 422


def test_grammar_cloze_rejects_duplicate_marker(client, ai_ready, monkeypatch):
    passage = GRAMMAR_PASSAGE.replace("___10___", "___1___")

    async def fake_completion(payload, invocation=None):
        return chat_body(grammar_payload(passage=passage))

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "grammar_cloze"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"


def test_reading_cloze_rejects_extra_marker(client, ai_ready, monkeypatch):
    passage = READING_PASSAGE + " One extra gap appears here: ___16___."

    async def fake_completion(payload, invocation=None):
        return chat_body(reading_payload(passage=passage))

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/practice/generate",
        headers=auth_headers(),
        json={"type": "reading_cloze"},
    )
    assert response.status_code == 202
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"


def test_practice_sets_returns_latest_generated_set(client, ai_ready, monkeypatch):
    passages = [
        GRAMMAR_PASSAGE,
        GRAMMAR_PASSAGE.replace("Tea drinking in China", "Tea culture in China"),
    ]
    remaining = iter(passages)

    async def fake_completion(payload, invocation=None):
        return chat_body(grammar_payload(passage=next(remaining)))

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    for _ in passages:
        response = client.post(
            "/api/v1/english/practice/generate",
            headers=auth_headers(),
            json={"type": "grammar_cloze"},
        )
        assert response.status_code == 202
        job = wait_job(client, response.json()["jobId"])
        assert job["status"] == "done", job

    sets = client.get("/api/v1/english/practice/sets", headers=auth_headers()).json()
    assert sets["grammarCloze"]["passage"] == passages[1]
    assert len(sets["grammarCloze"]["blanks"]) == 10
