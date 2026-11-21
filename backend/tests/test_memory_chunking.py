import pytest

from app.services.memory_chunking import (
    MAX_CHUNK_CHARS,
    MAX_CHUNKS,
    MAX_CONTENT_CHARS,
    MIN_CHUNK_CHARS,
    ChunkingError,
    chunk_memory,
    normalize_content,
)


def test_long_chinese_text_multiple_chunks_with_overlap():
    paragraphs = ["这是第%d段的正文内容。" % i + "细节补充。" * 30 for i in range(6)]
    content = "\n\n".join(paragraphs)
    chunks = chunk_memory(kind="personal", title="成长记录", content=content)
    assert len(chunks) > 1
    assert [c.index for c in chunks] == list(range(len(chunks)))
    for chunk in chunks[1:-1]:
        assert MIN_CHUNK_CHARS <= len(chunk.content) <= 650
    assert all(c.content_hash for c in chunks)
    assert all(c.token_count > 0 for c in chunks)


def test_empty_content_raises():
    with pytest.raises(ChunkingError) as exc:
        chunk_memory(kind="personal", title="t", content="   \n\n  ")
    assert exc.value.code == "MEM_CHUNK_EMPTY"


def test_missing_title_raises():
    with pytest.raises(ChunkingError) as exc:
        chunk_memory(kind="personal", title="  ", content="正文")
    assert exc.value.code == "MEM_CHUNK_TITLE_REQUIRED"


def test_bad_kind_raises():
    with pytest.raises(ChunkingError) as exc:
        chunk_memory(kind="diary", title="t", content="正文")
    assert exc.value.code == "MEM_CHUNK_BAD_KIND"


def test_latex_preserved_whole_paragraph():
    formula = "$$a_n=a_1+(n-1)d$$，其中 $d$ 为公差。"
    content = "定义：等差数列。" + "推导过程。" * 115 + "\n\n" + formula
    chunks = chunk_memory(kind="math_note", title="等差数列", content=content, subject="math")
    assert len(chunks) > 1
    joined = "\n\n".join(c.content for c in chunks)
    assert "$$a_n=a_1+(n-1)d$$" in joined
    assert "为公差" in joined


def test_math_heading_starts_new_chunk():
    content = "基础回顾。" * 120 + "\n定理：若数列相邻差恒定，则该数列为等差数列。" + "结论。" * 5
    chunks = chunk_memory(kind="math_note", title="数列", content=content)
    theorem_chunks = [c for c in chunks if c.content.startswith("定理：")]
    assert theorem_chunks, "定理行应独立成块开头"
    assert "若数列相邻差恒定" in theorem_chunks[0].content


def test_boundary_single_chunk():
    content = "字" * MAX_CHUNK_CHARS
    chunks = chunk_memory(kind="writing_material", title="素材", content=content)
    assert len(chunks) == 1


def test_boundary_two_chunks():
    content = "字" * (MAX_CHUNK_CHARS + 1)
    chunks = chunk_memory(kind="writing_material", title="素材", content=content)
    assert len(chunks) == 2
    assert chunks[1].content.startswith(chunks[0].content[-40:])


def test_content_over_limit_raises():
    content = "字" * (MAX_CONTENT_CHARS + 1)
    with pytest.raises(ChunkingError) as exc:
        chunk_memory(kind="personal", title="t", content=content)
    assert exc.value.code == "MEM_CHUNK_CONTENT_TOO_LARGE"


def test_chunk_count_over_limit_raises():
    paragraphs = ["段%d的内容填充。" % i + "补充。" * 124 for i in range(52)]
    content = "\n\n".join(paragraphs)
    assert len(content) <= MAX_CONTENT_CHARS
    with pytest.raises(ChunkingError) as exc:
        chunk_memory(kind="personal", title="t", content=content)
    assert exc.value.code == "MEM_CHUNK_TOO_MANY"
    assert MAX_CHUNKS == 50


def test_title_and_subject_injected_into_embed_input():
    content = "用户喜欢在早晨背单词。"
    chunks = chunk_memory(
        kind="personal", title="学习偏好", content=content, subject="chinese"
    )
    assert len(chunks) == 1
    assert chunks[0].embed_input.startswith("[学习偏好]｜chinese\n")
    assert chunks[0].content == content


def test_writing_material_context_injection():
    content = "适用角度。" * 60
    chunks = chunk_memory(
        kind="writing_material",
        title="苏轼与豁达",
        content=content,
        metadata={
            "themes": ["豁达", "逆境"],
            "angles": ["人生观", "处世态度"],
            "source": "用户自录",
            "verification": "unverified",
        },
    )
    header = chunks[0].embed_input.split("\n")[0]
    assert "[苏轼与豁达]" in header
    assert "主题：豁达、逆境" in header
    assert "适用角度：人生观、处世态度" in header
    assert "来源：用户自录" in header
    assert "状态：unverified" in header


def test_normalize_collapses_blank_runs_and_trailing_spaces():
    assert normalize_content("行尾空格  \n\n\n\n下一行\t\t尾\t ") == "行尾空格\n\n下一行 尾"
    assert normalize_content("  \n  \n  ") == ""


def test_normalization_keeps_content_facts():
    content = "已知 $x^2$ 与 $y$ 满足：$x + y = 1$。"
    assert normalize_content(content) == content
