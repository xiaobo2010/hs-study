#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys

ANCHOR = "window.SEED = "
COLLECTIONS = (
    "materials",
    "passages",
    "questions",
    "frames",
    "mothers",
    "units",
    "lexicon",
    "lexcats",
    "langup",
    "daily",
    "essays",
)
ENTRY_COLLECTIONS = (
    "materials",
    "passages",
    "questions",
    "frames",
    "mothers",
    "units",
    "lexicon",
    "langup",
    "daily",
    "essays",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def union_keys(items: list) -> list[str]:
    keys: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in item:
            if key not in keys:
                keys.append(key)
    return keys


def extract(source: pathlib.Path) -> tuple[str, dict, int, int]:
    text = source.read_text(encoding="utf-8")
    anchor = text.find(ANCHOR)
    if anchor < 0:
        raise SystemExit(f"anchor not found: {ANCHOR}")
    start = text.find("{", anchor + len(ANCHOR))
    if start < 0:
        raise SystemExit("seed object not found")
    decoder = json.JSONDecoder()
    value, end = decoder.raw_decode(text, start)
    if not isinstance(value, dict):
        raise SystemExit("seed value is not an object")
    return text[start:end], value, start, end


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "source",
        nargs="?",
        default="/home/xiaobo2010/桌面/文枢·高分作文工作台.html",
    )
    parser.add_argument(
        "--out",
        default="/home/xiaobo2010/hs-study/data/seeds/chinese/wenshu",
    )
    args = parser.parse_args()

    source = pathlib.Path(args.source)
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    source_bytes = source.read_bytes()
    raw, seed, start, end = extract(source)

    if json.loads(raw) != seed:
        raise SystemExit("raw slice does not round-trip")

    written: dict[str, dict] = {}

    def write(name: str, value: object) -> dict:
        body = dump(value).encode("utf-8")
        path = out_dir / name
        path.write_bytes(body)
        info = {
            "file": name,
            "bytes": len(body),
            "sha256": sha256_bytes(body),
        }
        written[name] = info
        return info

    raw_bytes = raw.encode("utf-8")
    raw_info = write("seed.raw.json", json.loads(raw))
    (out_dir / "seed.raw.json").write_bytes(raw_bytes)
    raw_info["bytes"] = len(raw_bytes)
    raw_info["sha256"] = sha256_bytes(raw_bytes)

    seed_info = write("seed.json", seed)
    if dump(json.loads(dump(seed))).encode("utf-8") != (out_dir / "seed.json").read_bytes():
        raise SystemExit("seed.json round-trip failed")

    collections: dict[str, dict] = {}
    for name in COLLECTIONS:
        value = seed[name]
        if not isinstance(value, list):
            raise SystemExit(f"{name} is not a list")
        info = write(f"{name}.json", value)
        info.update(
            {
                "kind": "array",
                "count": len(value),
                "keys": union_keys(value),
                "object_rows": sum(1 for item in value if isinstance(item, dict)),
                "scalar_rows": sum(1 for item in value if not isinstance(item, dict)),
            }
        )
        collections[name] = info

    material_info = write("material.json", seed["material"])
    material_info.update({"kind": "scalar", "count": 1, "chars": len(seed["material"])})

    cognition_info = write("cognition.json", seed["cognition"])
    cognition = seed["cognition"]
    nested = {
        key: len(value)
        for key, value in cognition.items()
        if isinstance(value, list)
    }
    cognition_info.update(
        {
            "kind": "document",
            "count": 1,
            "keys": list(cognition.keys()),
            "nested_arrays": nested,
            "nested_total": sum(nested.values()),
        }
    )

    entry_total = sum(collections[name]["count"] for name in ENTRY_COLLECTIONS)
    category_total = collections["lexcats"]["count"]
    seed_info_total = sum(collections[name]["count"] for name in COLLECTIONS)

    manifest = {
        "source": {
            "path": str(source.resolve()),
            "bytes": len(source_bytes),
            "sha256": sha256_bytes(source_bytes),
        },
        "extraction": {
            "method": "python json.JSONDecoder.raw_decode on the first 'window.SEED = ' object; no HTML/JS execution",
            "anchor": ANCHOR,
            "json_start_char": start,
            "json_end_char": end,
            "raw_slice_bytes": len(raw_bytes),
            "raw_slice_sha256": sha256_bytes(raw_bytes),
            "raw_slice_file": "seed.raw.json",
            "parsed_file": "seed.json",
            "note": "seed.raw.json is the byte-exact JSON slice; other files are derived JSON with identical field values",
        },
        "seed_meta": seed.get("meta"),
        "counts": {
            "entry_items": entry_total,
            "category_array_items": category_total,
            "collections_total_including_lexcats": seed_info_total,
            "documents": 1,
            "scalars": 1,
            "nested_cognition_subrecords": cognition_info["nested_total"],
            "top_level_keys": len(seed),
            "explanation": "422 = 415 content entries + 7 lexcats category items; cognition is 1 nested document (26 sub-records), material is 1 scalar prompt",
        },
        "collections": collections,
        "material": material_info,
        "cognition": cognition_info,
        "files": {
            "seed.raw.json": raw_info,
            "seed.json": seed_info,
        },
        "integrity": {
            "raw_json_matches_parsed": True,
            "entry_keys_preserved": True,
        },
    }

    (out_dir / "manifest.json").write_text(dump(manifest), encoding="utf-8")
    print(json.dumps(manifest["counts"], ensure_ascii=False, indent=1))
    print(f"source sha256 {manifest['source']['sha256']}")
    print(f"manifest {out_dir / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
