"""Apply the 20261201 function-figure patch on top of the editorial candidate.

Reads the 20261128 editorial JSONL, replaces/appends the figures listed in
``function_figures.json`` with the SVGs rendered by
``scripts/math_figures/render.mjs`` (same buildPlotSvg implementation as the
MathLab function board), revalidates every record through the strict contract
and writes a new revision plus manifest.

Verification flags are deliberately untouched: these rows stay ``pending``
because scoring is still unknown and difficulty is only estimated.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

REVISION = "20261201"


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def all_figures(row):
    stem = row["stem"]
    figures = list(stem.get("figures") or [])
    for option in stem.get("options") or []:
        if option.get("figure"):
            figures.append(option["figure"])
    figures.extend((row.get("explanation") or {}).get("figures") or [])
    return figures


def build(args):
    dir_path = Path(__file__).resolve().parent
    repo = Path(args.repo_root).resolve() if args.repo_root else dir_path.parents[5]
    base_path = Path(args.base) if args.base else repo / "data/seeds/math/gaokao/supplements/20261128/questions_20261128_editorial.jsonl"
    spec_path = Path(args.spec) if args.spec else dir_path / "function_figures.json"
    rendered_path = Path(args.rendered) if args.rendered else dir_path / "rendered.json"
    output = Path(args.output) if args.output else dir_path / "questions_20261201_function_figures.jsonl"

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    rendered = {item["path"]: item for item in json.loads(rendered_path.read_text(encoding="utf-8"))["rendered"]}
    specs = {item["source_key"]: item for item in spec["figures"]}
    if len(specs) != len(spec["figures"]):
        raise SystemExit("duplicate source_key in function_figures.json")

    sys.path.insert(0, str(repo / "backend"))
    from app.schemas.math_bank import GaokaoQuestionRecord

    rows = load_jsonl(base_path)
    if len(rows) != 869:
        raise SystemExit(f"unexpected record count: {len(rows)}")
    before = {row["source_key"]: row["stem"]["source"].get("content_hash") for row in rows}
    known_keys = {row["source_key"] for row in rows}
    missing = sorted(set(specs) - known_keys)
    if missing:
        raise SystemExit(f"unknown source_key: {missing}")

    changed = []
    for row in rows:
        key = row["source_key"]
        row["stem"]["source"]["revision"] = REVISION
        figure = specs.get(key)
        if figure is None:
            continue

        role = figure["role"]
        if role == "stem":
            target = row["stem"].setdefault("figures", [])
        elif role == "explanation":
            if not row.get("explanation"):
                raise SystemExit(f"{key} has no explanation")
            target = row["explanation"].setdefault("figures", [])
        else:
            raise SystemExit(f"{key} invalid role: {role}")

        rendered_item = rendered.get(figure["path"])
        if rendered_item is None:
            raise SystemExit(f"{key} missing rendered entry for {figure['path']}")
        asset = repo / "public" / figure["path"].lstrip("/")
        if not asset.is_file():
            raise SystemExit(f"{key} missing asset: {asset}")
        if sha256_file(asset) != rendered_item["sha256"]:
            raise SystemExit(f"{key} rendered hash mismatch for {figure['path']}")

        replace = set(figure.get("replace") or [])
        found = {item["path"] for item in target if item["path"] in replace}
        if replace - found:
            raise SystemExit(f"{key} replace path not found: {sorted(replace - found)}")

        entry = {
            "path": figure["path"],
            "alt": figure["alt"],
            "status": "ready",
            "source_ref": figure.get("source_ref"),
            "kind": "unknown",
            "sha256": rendered_item["sha256"],
        }
        target[:] = [item for item in target if item["path"] not in replace and item["path"] != figure["path"]]
        target.append(entry)

        if role == "stem" and figure.get("resolve_pending_warning"):
            stem = row["stem"]
            stem["warnings"] = [warning for warning in stem.get("warnings") or [] if warning != "figure_pending"]
            if not stem["warnings"]:
                stem["needs_review"] = False

        row["stem"]["source"].pop("content_hash", None)
        changed.append(key)

    revised = []
    for row in rows:
        record = GaokaoQuestionRecord.model_validate(row)
        revised.append(json.loads(json.dumps(record.model_dump(mode="json"))))
    revised.sort(key=lambda item: item["source_key"])

    if any(item["verification_status"] == "verified" for item in revised):
        raise SystemExit("patch must not introduce verified rows")
    drifted = [key for key in known_keys if key not in set(changed) and next(r for r in revised if r["source_key"] == key)["stem"]["source"]["content_hash"] != before[key]]
    if drifted:
        raise SystemExit(f"untouched rows changed content hash: {drifted[:5]}")

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for row in revised:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    figures = [figure for row in revised for figure in all_figures(row)]
    status_counts = {status: sum(1 for figure in figures if figure.get("status") == status) for status in ("ready", "pending", "missing")}
    unique_paths = {figure["path"] for figure in figures}
    unique_counts = {status: len({figure["path"] for figure in figures if figure.get("status") == status}) for status in ("ready", "pending", "missing")}
    output_sha = sha256_file(output)
    manifest = {
        "schema_version": 1,
        "dataset_revision": REVISION,
        "base": {
            "path": str(base_path.relative_to(repo)),
            "sha256": sha256_file(base_path),
            "record_count": 869,
        },
        "output": {
            "path": str(output.relative_to(repo)),
            "sha256": output_sha,
            "bytes": output.stat().st_size,
            "record_count": len(revised),
        },
        "changed_keys": changed,
        "verification_status": {
            "pending": sum(1 for row in revised if row["verification_status"] == "pending"),
            "verified": sum(1 for row in revised if row["verification_status"] == "verified"),
        },
        "figures": {
            "references": len(figures),
            "status": status_counts,
            "unique_paths": len(unique_paths),
            "unique_status": unique_counts,
            "note": "递归统计 stem.figures、options[].figure、explanation.figures；函数图仅覆盖能由题干解析式确定的题目。",
        },
        "method": spec["method"],
        "notes": [
            "9 张函数图由 buildPlotSvg 重绘，SVG 与 sha256 一一对应；不是上游原图或 PDF 裁图。",
            "3 道“给图选解析式”题以正确选项的解析式图替换 pending 题干图，并清除 figure_pending。",
            "5 道“选图象”题只补解析参考图，四个选项图仍缺原件，warning 保留。",
            "全部记录仍为 pending：难度仅 estimated、评分策略未知，不满足 verified 合同。",
        ],
    }
    manifest_path = dir_path / "manifest_20261201_function_figures.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dir_path / "SHA256SUMS").write_text(
        "\n".join(
            f"{sha256_file(path)}  {path.name}"
            for path in sorted([spec_path, rendered_path, output, manifest_path])
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(output), "sha256": output_sha, "bytes": output.stat().st_size, "changed": len(changed)}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root")
    parser.add_argument("--base")
    parser.add_argument("--spec")
    parser.add_argument("--rendered")
    parser.add_argument("--output")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
