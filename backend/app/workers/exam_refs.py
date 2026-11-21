from __future__ import annotations

import logging
from pathlib import Path

_logger = logging.getLogger(__name__)
_SEEDS_DIR = Path(__file__).resolve().parents[2].parent / "data" / "seeds"


def _extract_sections(path: Path, anchors: tuple[str, ...]) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        _logger.warning("exam reference unavailable: %s", path)
        return ""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            current = next((a for a in anchors if title.startswith(a)), None)
            if current is not None:
                sections.setdefault(current, []).append(line)
            continue
        if current is not None:
            sections[current].append(line)
    parts = ["\n".join(sections.get(anchor, [])).strip() for anchor in anchors]
    for anchor, part in zip(anchors, parts):
        if not part:
            _logger.warning("exam reference anchor not found: %s in %s", anchor, path.name)
    return "\n\n".join(part for part in parts if part)


MATH_VARIANT_BRIEF = _extract_sections(
    _SEEDS_DIR / "math" / "exercise-patterns.md",
    ("6. 易错点总清单",),
)

ENGLISH_FRAMEWORK_BRIEF = _extract_sections(
    _SEEDS_DIR / "english" / "continuation-guide.md",
    ("5. 伏笔—照应技巧", "6. 段首句反推法"),
)

ENGLISH_SUBMIT_BRIEF = _extract_sections(
    _SEEDS_DIR / "english" / "continuation-guide.md",
    ("2. 评分维度", "9. 描写分类与配比"),
)

GRAMMAR_CLOZE_SPEC = _extract_sections(
    _SEEDS_DIR / "english" / "grammar-cloze.md",
    ("1. 题型规格", "2. 考点分布", "3. 命题惯例", "7. 出题质量自检清单"),
)

READING_CLOZE_SPEC = _extract_sections(
    _SEEDS_DIR / "english" / "reading-cloze.md",
    ("1. 题型规格", "2. 考查维度", "3. 命题惯例", "6. 出题质量自检清单"),
)
