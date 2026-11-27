import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

DIFF_PREFIX = "题位启发式粗估，非官方；低置信；未做内容难度审校；question-position-heuristic-v1"
Q16_KEY = "gaokao-math:2023:new-2:q16"
Q16_STEM_PATH = "/math/figures/editorial/2023/new-2/q16-stem.svg"
Q16_SOL_PATH = "/math/figures/editorial/2023/new-2/q16-solution.svg"
Q16_STEM_SHA = "0274dfcbc408065cf40202f77da78a21fde36be349b5534fb1f10eef5653bbf9"
Q16_SOL_SHA = "eae77efbd2c4616bc41166c273a03f55c92b7b85bcaf5faaa2112234c673f278"
Q16_STEM_ALT = "函数曲线与直线 y=1/2 交于 A、B 两点，x 轴标有 2π/3 刻度的示意图"
Q16_SOL_ALT = "y=sin(4x−2π/3) 的曲线与直线 y=1/2 交于 A、B、C，A、B 间距 π/6，x 轴标有 2π/3 刻度的示意图"
Q16_PROVENANCE = ("[figure=self-derived MathLab algorithmic redraw 2026-11-27; "
                  "geometry=stored TikZ q16_fig1.tex/q16_solution_fig1.tex; "
                  "not upstream official artwork]")
REVISION = "20261128"


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def build(args):
    dir_path = Path(__file__).resolve().parent
    repo = Path(args.repo_root).resolve() if args.repo_root else dir_path.parents[5]
    release = Path(args.release) if args.release else repo / "data/seeds/math/gaokao/release/questions_20261123_release.jsonl"
    legacy_path = Path(args.legacy) if args.legacy else dir_path / "legacy31_20261128.jsonl"
    scores_path = Path(args.scores) if args.scores else dir_path / "difficulty_scores_20261128.json"
    estimates_path = Path(args.estimates) if args.estimates else dir_path / "difficulty_estimates_20261128.json"
    output = Path(args.output) if args.output else dir_path / "questions_20261128_editorial.jsonl"

    sys.path.insert(0, str(repo / "backend"))
    from app.schemas.math_bank import GaokaoQuestionRecord

    records = load_jsonl(release)
    legacy = {row["source_key"]: row for row in load_jsonl(legacy_path)}
    scores = json.loads(scores_path.read_text(encoding="utf-8"))
    estimates = json.loads(estimates_path.read_text(encoding="utf-8"))["estimates"]
    if len(records) != 869 or len(legacy) != 31:
        raise SystemExit(f"unexpected record counts: release={len(records)} legacy={len(legacy)}")
    if set(scores) != {row["source_key"] for row in records} or set(estimates) != set(scores):
        raise SystemExit("difficulty sidecar keys do not match release records")

    for row in records:
        key = row["source_key"]
        if key in legacy:
            row.clear()
            row.update(json.loads(json.dumps(legacy[key])))
        stem = row["stem"]
        stem["source"]["revision"] = REVISION
        score = scores[key]
        if not isinstance(score, int) or not 1 <= score <= 3:
            raise SystemExit(f"invalid score for {key}: {score!r}")
        source = f"{DIFF_PREFIX}；signals={'；'.join(estimates[key]['signals'])}"
        if len(source) > 1000:
            raise SystemExit(f"difficulty_source too long for {key}: {len(source)}")
        row["difficulty"] = score
        stem["difficulty_status"] = "estimated"
        stem["difficulty_source"] = source
        if key == Q16_KEY:
            if len(stem["figures"]) != 1 or len(row["explanation"]["figures"]) != 1:
                raise SystemExit("q16 figure shape changed")
            stem["figures"][0].update({
                "path": Q16_STEM_PATH,
                "alt": Q16_STEM_ALT,
                "status": "ready",
                "sha256": Q16_STEM_SHA,
            })
            row["explanation"]["figures"][0].update({
                "path": Q16_SOL_PATH,
                "alt": Q16_SOL_ALT,
                "status": "ready",
                "sha256": Q16_SOL_SHA,
            })
            stem["warnings"] = [w for w in stem["warnings"] if w != "figure_pending"]
            note = (stem["source"].get("scope_note") or "").strip()
            stem["source"]["scope_note"] = (note + " " + Q16_PROVENANCE).strip()
            stem["source"].pop("content_hash", None)
        rec = GaokaoQuestionRecord.model_validate(row)
        row.clear()
        row.update(json.loads(json.dumps(rec.model_dump(mode="json"))))

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fh:
        for row in sorted(records, key=lambda item: item["source_key"]):
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    digest = sha256_file(output)
    result = {"output": str(output), "record_count": len(records), "bytes": output.stat().st_size, "sha256": digest}
    if args.expected_sha and digest != args.expected_sha:
        print(json.dumps({**result, "expected_sha": args.expected_sha, "match": False}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    print(json.dumps({**result, "expected_sha": args.expected_sha, "match": bool(args.expected_sha)}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root")
    parser.add_argument("--release")
    parser.add_argument("--legacy")
    parser.add_argument("--scores")
    parser.add_argument("--estimates")
    parser.add_argument("--output")
    parser.add_argument("--expected-sha", default="40d6921f404f052ca3e925897927d72d0ab489aa9d2a1a0f08fbb48f2ed2b716")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
