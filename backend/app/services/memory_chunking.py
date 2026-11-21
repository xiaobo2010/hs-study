from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.models.memory import MEMORY_KINDS

MIN_CHUNK_CHARS = 300
MAX_CHUNK_CHARS = 600
CHUNK_OVERLAP_CHARS = 40
MAX_CONTENT_CHARS = 20000
MAX_CHUNKS = 50

_BLANK_RUN = re.compile(r"\n{3,}")
_SPACE_RUN = re.compile(r"[ \t]{2,}")
_SENTENCE_SPLIT = re.compile(r"[^。！？!?；;]*[。！？!?；;]|[^。！？!?；;]+")
_MATH_HEADING = re.compile(r"^(定义|定理|命题|引理|推论|例|例题|注|注意|易错点?)[：:，,\s]")
_LATEX_HINTS = ("$", "\\begin")


class ChunkingError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class MemoryChunkData:
    index: int
    content: str
    embed_input: str
    content_hash: str
    token_count: int


def normalize_content(content: str) -> str:
    text = content.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    text = _SPACE_RUN.sub(" ", text)
    text = _BLANK_RUN.sub("\n\n", text)
    return text.strip()


def chunk_memory(
    *,
    kind: str,
    title: str,
    content: str,
    subject: str | None = None,
    metadata: dict | None = None,
) -> list[MemoryChunkData]:
    if kind not in MEMORY_KINDS:
        raise ChunkingError("MEM_CHUNK_BAD_KIND", f"unknown memory kind: {kind}")
    if not title or not title.strip():
        raise ChunkingError("MEM_CHUNK_TITLE_REQUIRED", "title must not be empty")
    text = normalize_content(content)
    if not text:
        raise ChunkingError("MEM_CHUNK_EMPTY", "content is empty after normalization")
    if len(text) > MAX_CONTENT_CHARS:
        raise ChunkingError(
            "MEM_CHUNK_CONTENT_TOO_LARGE",
            f"content length {len(text)} exceeds limit {MAX_CONTENT_CHARS}",
        )

    if kind == "personal" and len(text) <= MAX_CHUNK_CHARS:
        pieces = [text]
    else:
        pieces = _pack_paragraphs(_paragraphs_for_kind(kind, text), kind)
    if len(pieces) > MAX_CHUNKS:
        raise ChunkingError(
            "MEM_CHUNK_TOO_MANY", f"produced {len(pieces)} chunks, limit is {MAX_CHUNKS}"
        )

    prefix = _context_prefix(kind, title, subject, metadata)
    return [
        MemoryChunkData(
            index=index,
            content=piece,
            embed_input=f"{prefix}\n{piece}",
            content_hash=hashlib.sha256(piece.encode("utf-8")).hexdigest(),
            token_count=len(piece),
        )
        for index, piece in enumerate(pieces)
    ]


def _paragraphs_for_kind(kind: str, text: str) -> list[str]:
    if kind == "math_note":
        lines: list[str] = []
        for line in text.split("\n"):
            if _MATH_HEADING.match(line):
                lines.extend(["", ""])
            lines.append(line)
        text = "\n".join(lines)
    return [part.strip() for part in text.split("\n\n") if part.strip()]


def _pack_paragraphs(paragraphs: list[str], kind: str) -> list[str]:
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > MAX_CHUNK_CHARS:
            if kind == "math_note" and any(hint in paragraph for hint in _LATEX_HINTS):
                # 含 LaTeX 的段不做硬切，整段成块；TODO: 超长公式段需按公式边界细化
                if current:
                    chunks.append(current)
                    current = ""
                chunks.append(paragraph)
                continue
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_hard_split(paragraph))
            continue
        if current and len(current) + 2 + len(paragraph) > MAX_CHUNK_CHARS:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def _hard_split(paragraph: str) -> list[str]:
    pieces: list[str] = []
    current = ""
    for sentence in _SENTENCE_SPLIT.findall(paragraph):
        if not sentence:
            continue
        if len(sentence) > MAX_CHUNK_CHARS:
            if current:
                pieces.append(current)
                current = ""
            step = MAX_CHUNK_CHARS - CHUNK_OVERLAP_CHARS
            start = 0
            while start < len(sentence):
                pieces.append(sentence[start : start + MAX_CHUNK_CHARS])
                start += step
            continue
        if current and len(current) + len(sentence) > MAX_CHUNK_CHARS:
            pieces.append(current)
            if CHUNK_OVERLAP_CHARS and len(sentence) + CHUNK_OVERLAP_CHARS <= MAX_CHUNK_CHARS:
                current = current[-CHUNK_OVERLAP_CHARS:] + sentence
            else:
                current = sentence
        else:
            current += sentence
    if current:
        pieces.append(current)
    return pieces


def _context_prefix(
    kind: str, title: str, subject: str | None, metadata: dict | None
) -> str:
    parts = [f"[{title}]"]
    if subject:
        parts.append(subject)
    meta = metadata or {}
    if kind == "writing_material":
        themes = _join_list(meta.get("themes"))
        if themes:
            parts.append(f"主题：{themes}")
        angles = _join_list(meta.get("angles"))
        if angles:
            parts.append(f"适用角度：{angles}")
        if meta.get("source"):
            parts.append(f"来源：{meta['source']}")
        if meta.get("verification"):
            parts.append(f"状态：{meta['verification']}")
    if kind == "math_note":
        codes = _join_list(meta.get("knowledge_codes"))
        if codes:
            parts.append(f"知识点：{codes}")
    if kind == "personal" and meta.get("topic"):
        parts.append(f"主题：{meta['topic']}")
    return "｜".join(parts)


def _join_list(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return "、".join(str(item) for item in value if item)
    return ""
