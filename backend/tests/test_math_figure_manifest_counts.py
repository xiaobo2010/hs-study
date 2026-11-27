from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GAOKAO = ROOT / "data" / "seeds" / "math" / "gaokao"
SOURCE = GAOKAO / "questions_20261123.jsonl"
SOURCE_MANIFEST = GAOKAO / "manifest.json"
RELEASE = GAOKAO / "release" / "questions_20261123_release.jsonl"
RELEASE_MANIFEST = GAOKAO / "release" / "manifest.release.json"
FIGURE_KEYS = ("ready", "pending", "missing")


def _collect(path: Path) -> tuple[list[dict], list[tuple[object, object, str]]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    refs: list[tuple[object, object, str]] = []

    def walk(value: object, path: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                child = f"{path}.{key}" if path else key
                if key == "figures" and isinstance(item, list):
                    for figure in item:
                        if isinstance(figure, dict):
                            refs.append((figure.get("path"), figure.get("status"), path))
                elif key == "figure" and isinstance(item, dict):
                    refs.append((item.get("path"), item.get("status"), child))
                else:
                    walk(item, child)
        elif isinstance(value, list):
            for item in value:
                walk(item, f"{path}[]")

    for row in rows:
        walk(row, "")
    return rows, refs


def _by_status(paths: list[object], statuses: list[object]) -> dict[str, int]:
    buckets: dict[object, set[object]] = defaultdict(set)
    for path, status in zip(paths, statuses):
        buckets[status].add(path)
    return {key: len(buckets.get(key, set())) for key in FIGURE_KEYS}


@pytest.mark.parametrize(
    ("jsonl_path", "manifest_path", "reference_counts", "unique_counts"),
    [
        (
            SOURCE,
            SOURCE_MANIFEST,
            {"ready": 5, "pending": 224, "missing": 4},
            {"ready": 5, "pending": 196, "missing": 4},
        ),
        (
            RELEASE,
            RELEASE_MANIFEST,
            {"ready": 0, "pending": 229, "missing": 4},
            {"ready": 0, "pending": 201, "missing": 4},
        ),
    ],
)
def test_recursive_figure_references_and_unique_paths(
    jsonl_path: Path,
    manifest_path: Path,
    reference_counts: dict[str, int],
    unique_counts: dict[str, int],
) -> None:
    rows, refs = _collect(jsonl_path)
    paths = [path for path, _, _ in refs]
    statuses = [status for _, status, _ in refs]
    locations = Counter(location for _, _, location in refs)

    assert len(rows) == 869
    assert len(refs) == 233
    reference_status = Counter(statuses)
    assert {key: reference_status.get(key, 0) for key in FIGURE_KEYS} == reference_counts
    assert _by_status(paths, statuses) == unique_counts
    assert sum(unique_counts.values()) == 205
    assert len(refs) - sum(unique_counts.values()) == 28
    assert locations == {"stem": 128, "stem.options[].figure": 28, "explanation": 77}

    option_refs = [ref for ref in refs if ref[2] == "stem.options[].figure"]
    assert len(option_refs) == 28
    assert all(status == "pending" for _, status, _ in option_refs)
    non_option_paths = {path for path, _, location in refs if location != "stem.options[].figure"}
    assert all(path in non_option_paths for path, _, _ in option_refs)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    figures = manifest["figures"]
    assert figures["counting_unit"] == "figure_references"
    assert {key: figures[key] for key in FIGURE_KEYS} == reference_counts
    assert sum(reference_counts.values()) == 233
    assert figures["unique_path_counts"] == unique_counts
    assert "options[].figure" in figures["definition"]
    assert "alias" in figures["definition"]
