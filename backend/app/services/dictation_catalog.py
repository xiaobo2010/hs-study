from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from app.seeds import DEFAULT_DATA_DIR, ClassicPiece, parse_gushiwen

GENRE_PROSE = "prose"
GENRE_POETRY = "poetry"
GENRE_COMPOSITE = "composite"
GENRE_CLASSES = (GENRE_PROSE, GENRE_POETRY, GENRE_COMPOSITE)

TEXTBOOK_VOLUMES = ("必修上册", "必修下册", "选择性必修上册", "选择性必修中册", "选择性必修下册")
EXTENSION_VOLUME = "课标拓展"
FALLBACK_VOLUME = "综合"
COMPOSITE_PIECE = ""
RECITAL_SECTION = "古诗词诵读"

TEXT_TYPE_GENRE_CLASS = {
    "语录体": GENRE_PROSE,
    "论说文": GENRE_PROSE,
    "史传文": GENRE_PROSE,
    "奏疏": GENRE_PROSE,
    "赋": GENRE_PROSE,
    "书信": GENRE_PROSE,
    "记": GENRE_PROSE,
    "儒家经典": GENRE_PROSE,
    "表": GENRE_PROSE,
    "辞": GENRE_PROSE,
    "传记": GENRE_PROSE,
    "史论": GENRE_PROSE,
    "先秦散文": GENRE_PROSE,
    "序": GENRE_PROSE,
    "文论": GENRE_PROSE,
    "四言诗（《诗经》）": GENRE_POETRY,
    "五言古诗（《古诗十九首》）": GENRE_POETRY,
    "五言古诗": GENRE_POETRY,
    "乐府诗": GENRE_POETRY,
    "七言歌行": GENRE_POETRY,
    "五言律诗": GENRE_POETRY,
    "七言律诗": GENRE_POETRY,
    "词": GENRE_POETRY,
    "曲": GENRE_POETRY,
    "散曲": GENRE_POETRY,
    "楚辞": GENRE_POETRY,
}

TEXTBOOK_PLACEMENTS = (
    ("必修上册", "第3单元", "第7课", ("短歌行", "归园田居（其一）")),
    ("必修上册", "第3单元", "第8课", ("梦游天姥吟留别", "登高", "琵琶行（并序）")),
    ("必修上册", "第3单元", "第9课", ("念奴娇·赤壁怀古", "永遇乐·京口北固亭怀古", "声声慢·寻寻觅觅")),
    ("必修上册", "第6单元", "第10课", ("劝学", "师说")),
    ("必修上册", "第7单元", "第16课", ("赤壁赋", "登泰山记")),
    ("必修上册", RECITAL_SECTION, "", ("静女", "涉江采芙蓉", "虞美人·春花秋月何时了", "鹊桥仙·纤云弄巧")),
    ("必修下册", "第1单元", "第1课", ("子路、曾皙、冉有、公西华侍坐",)),
    ("必修下册", "第5单元", "第11课", ("谏逐客书",)),
    ("必修下册", "第8单元", "第15课", ("谏太宗十思疏", "答司马谏议书")),
    ("必修下册", "第8单元", "第16课", ("阿房宫赋", "六国论")),
    ("必修下册", RECITAL_SECTION, "", ("登岳阳楼", "桂枝香·金陵怀古", "念奴娇·过洞庭")),
    ("选择性必修上册", "第2单元", "第5课", ("《论语》十二章", "大学")),
    ("选择性必修上册", RECITAL_SECTION, "", ("无衣", "春江花月夜", "将进酒", "江城子·乙卯正月二十日夜记梦")),
    ("选择性必修中册", "第3单元", "第9课", ("屈原列传",)),
    ("选择性必修中册", "第3单元", "第11课", ("过秦论（上）", "五代史伶官传序")),
    ("选择性必修中册", RECITAL_SECTION, "", ("燕歌行", "李凭箜篌引", "锦瑟", "书愤")),
    ("选择性必修下册", "第1单元", "第1课", ("离骚",)),
    ("选择性必修下册", "第1单元", "第3课", ("蜀道难", "蜀相")),
    ("选择性必修下册", "第1单元", "第4课", ("望海潮·东南形胜", "扬州慢·淮左名都")),
    ("选择性必修下册", "第3单元", "第9课", ("陈情表", "项脊轩志")),
    ("选择性必修下册", "第3单元", "第10课", ("兰亭集序", "归去来兮辞（并序）")),
    ("选择性必修下册", "第3单元", "第11课", ("种树郭橐驼传",)),
    ("选择性必修下册", "第3单元", "第12课", ("石钟山记",)),
    ("选择性必修下册", RECITAL_SECTION, "", ("拟行路难（其四）", "客至", "登快阁", "临安春雨初霁")),
)


@dataclass(frozen=True)
class TextbookPlacement:
    volume: str
    unit: str
    lesson: str
    order: int


@dataclass(frozen=True)
class DictationCategory:
    piece: str
    volume: str
    unit: str
    lesson: str
    genre_class: str


@dataclass(frozen=True)
class CatalogEntry:
    piece: str
    author: str
    volume: str
    unit: str
    lesson: str
    genre_class: str


def _build_placements() -> dict[str, TextbookPlacement]:
    placements: dict[str, TextbookPlacement] = {}
    counters = {volume: 0 for volume in TEXTBOOK_VOLUMES}
    for volume, unit, lesson, titles in TEXTBOOK_PLACEMENTS:
        for title in titles:
            placements[title] = TextbookPlacement(
                volume=volume, unit=unit, lesson=lesson, order=counters[volume]
            )
            counters[volume] += 1
    return placements


PLACEMENT_BY_TITLE = _build_placements()

_CATALOG_CACHE: dict[Path, tuple[ClassicPiece, ...]] = {}


def load_catalog(path: Path | None = None) -> tuple[ClassicPiece, ...]:
    source = path or (DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    cached = _CATALOG_CACHE.get(source)
    if cached is None:
        try:
            pieces = parse_gushiwen(source)
        except OSError:
            pieces = []
        cached = tuple(piece for piece in pieces if piece.title.strip())
        _CATALOG_CACHE[source] = cached
    return cached


def _core_title(title: str) -> str:
    core = title.strip().strip("《》").split("（", 1)[0].split("(", 1)[0]
    return core.split("·", 1)[0].strip()


def resolve_piece(title: str, catalog: tuple[ClassicPiece, ...]) -> ClassicPiece | None:
    cleaned = title.strip()
    if not cleaned:
        return None
    exact = [piece for piece in catalog if piece.title == cleaned]
    if len(exact) == 1:
        return exact[0]
    normalized = [piece for piece in catalog if piece.title.strip("《》") == cleaned.strip("《》")]
    if len(normalized) == 1:
        return normalized[0]
    core = _core_title(cleaned)
    if not core:
        return None
    fuzzy = [piece for piece in catalog if _core_title(piece.title) == core]
    if len(fuzzy) == 1:
        return fuzzy[0]
    return None


def _classify(stem: Mapping[str, Any] | None, catalog: tuple[ClassicPiece, ...]) -> tuple[DictationCategory, ClassicPiece | None]:
    data = stem or {}
    title = str(data.get("title") or "").strip()
    text_type = str(data.get("genre") or "").strip()
    piece = resolve_piece(title, catalog)
    genre_class = TEXT_TYPE_GENRE_CLASS.get(text_type)
    if genre_class is None and piece is not None:
        genre_class = TEXT_TYPE_GENRE_CLASS.get(piece.genre.strip())
    if genre_class is None:
        genre_class = GENRE_COMPOSITE
    placement = PLACEMENT_BY_TITLE.get(piece.title) if piece is not None else None
    if piece is None:
        volume = FALLBACK_VOLUME
    elif placement is None:
        volume = EXTENSION_VOLUME
    else:
        volume = placement.volume
    category = DictationCategory(
        piece=piece.title if piece is not None else COMPOSITE_PIECE,
        volume=volume,
        unit=placement.unit if placement is not None else "",
        lesson=placement.lesson if placement is not None else "",
        genre_class=genre_class,
    )
    return category, piece


def classify(stem: Mapping[str, Any] | None) -> DictationCategory:
    return _classify(stem, load_catalog())[0]


def volume_rank(volume: str) -> int:
    if volume in TEXTBOOK_VOLUMES:
        return TEXTBOOK_VOLUMES.index(volume)
    if volume == EXTENSION_VOLUME:
        return len(TEXTBOOK_VOLUMES)
    if volume == FALLBACK_VOLUME:
        return len(TEXTBOOK_VOLUMES) + 2
    return len(TEXTBOOK_VOLUMES) + 1


def build_catalog(rows: Iterable[tuple[str | None, str | None, str | None]]) -> list[CatalogEntry]:
    catalog = load_catalog()
    order = {piece.title: index for index, piece in enumerate(catalog)}
    entries: dict[str, CatalogEntry] = {}
    composite = False
    for title, _module, genre in rows:
        category, piece = _classify({"title": title or "", "genre": genre or ""}, catalog)
        if category.piece == COMPOSITE_PIECE:
            composite = True
            continue
        if category.piece in entries:
            continue
        entries[category.piece] = CatalogEntry(
            piece=category.piece,
            author=piece.author if piece is not None else "",
            volume=category.volume,
            unit=category.unit,
            lesson=category.lesson,
            genre_class=category.genre_class,
        )

    def sort_key(entry: CatalogEntry) -> tuple[int, int, int, str]:
        placement = PLACEMENT_BY_TITLE.get(entry.piece)
        within = placement.order if placement is not None else order.get(entry.piece, len(order))
        return (volume_rank(entry.volume), within, order.get(entry.piece, len(order)), entry.piece)

    ordered = sorted(entries.values(), key=sort_key)
    if composite:
        ordered.append(
            CatalogEntry(
                piece=COMPOSITE_PIECE,
                author="",
                volume=FALLBACK_VOLUME,
                unit="",
                lesson="",
                genre_class=GENRE_COMPOSITE,
            )
        )
    return ordered
