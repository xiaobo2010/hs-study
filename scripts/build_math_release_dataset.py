#!/usr/bin/env python3
"""Build the publishable math-bank dataset and prune PDF-derived golden figures.

The source dataset/worktree keep the five owner-approved ``ready`` figures as
evidence.  This release copy is intentionally weaker: every golden figure that
was extracted from the copyrighted compilation PDF is downgraded to ``pending``
and its asset is removed from ``public/`` so ``vite build`` cannot publish it.
No answer, score, status, or unrelated figure is changed.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = DEFAULT_ROOT / "data/seeds/math/gaokao/questions_20261123.jsonl"
DEFAULT_GOLDEN = DEFAULT_ROOT / "data/seeds/math/gaokao/golden-figures.json"
DEFAULT_MANIFEST = DEFAULT_ROOT / "data/seeds/math/gaokao/manifest.json"
DEFAULT_OUT = DEFAULT_ROOT / "data/seeds/math/gaokao/release/questions_20261123_release.jsonl"
DEFAULT_MANIFEST_OUT = DEFAULT_ROOT / "data/seeds/math/gaokao/release/manifest.release.json"
DEFAULT_PUBLIC = DEFAULT_ROOT / "public"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def restricted_paths(golden_path: Path) -> list[str]:
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    paths = []
    for item in golden.get("items") or []:
        url_path = item.get("url_path")
        if isinstance(url_path, str) and url_path.startswith("/math/figures/"):
            paths.append(url_path)
    return sorted(set(paths))


def downgrade_figures(record: dict, restricted: set[str]) -> int:
    changed = 0

    def walk(value: object) -> None:
        nonlocal changed
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "figures" and isinstance(item, list):
                    for figure in item:
                        if isinstance(figure, dict) and figure.get("path") in restricted:
                            if figure.get("status") != "pending":
                                figure["status"] = "pending"
                                changed += 1
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(record)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--manifest-out", type=Path, default=DEFAULT_MANIFEST_OUT)
    parser.add_argument("--public", type=Path, default=DEFAULT_PUBLIC)
    parser.add_argument("--prune-public", action="store_true")
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()

    restricted = set(restricted_paths(args.golden))
    if len(restricted) != 5:
        raise SystemExit(f"expected 5 PDF-derived golden figures, got {len(restricted)}: {restricted}")

    records: list[dict] = []
    changed = 0
    for line in args.source.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        changed += downgrade_figures(record, restricted)
        records.append(record)
    if len(records) != 869:
        raise SystemExit(f"expected 869 records, got {len(records)}")
    if changed != 5:
        raise SystemExit(f"expected exactly 5 ready figures downgraded, got {changed}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    manifest["files"]["questions_20261123_release.jsonl"] = {
        "sha256": sha256(args.out),
        "bytes": args.out.stat().st_size,
        "derived_from": "questions_20261123.jsonl",
    }
    manifest["figures"] = {
        "ready": 0,
        "pending": 229,
        "missing": 4,
        "golden_sample": None,
        "restricted_assets_removed": True,
        "note": "PDF-derived golden figures are downgraded to pending and excluded from public/; source dataset unchanged.",
    }
    manifest.setdefault("notes", []).append(
        "Release copy removes five PDF-derived golden PNG assets; corresponding figure status is pending."
    )
    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    args.manifest_out.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    assets = []
    for url_path in sorted(restricted):
        asset = args.public / url_path.lstrip("/")
        if not asset.is_file():
            raise SystemExit(f"restricted asset missing: {asset}")
        digest = sha256(asset)
        assets.append({"path": url_path, "sha256": digest, "bytes": asset.stat().st_size})
        if args.prune_public:
            asset.unlink()

    report = {
        "source": {"path": str(args.source), "sha256": sha256(args.source), "records": 869},
        "release": {"path": str(args.out), "sha256": sha256(args.out), "records": len(records)},
        "figures_downgraded": changed,
        "restricted_assets": assets,
        "assets_pruned": bool(args.prune_public),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
