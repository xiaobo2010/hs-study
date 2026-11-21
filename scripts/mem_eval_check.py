#!/usr/bin/env python3
"""记忆评测报告离线质量门检查器（M5）。参数口径与退出码语义由主文档维护。

用法：
  backend/.venv/bin/python scripts/mem_eval_check.py --report mem_eval_report.json \
    --min-recall20 0.8 --min-mrr10 0.7 --min-ndcg5 0.6 \
    --max-p95-ms 2000 --max-no-result-rate 0.05
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

RATE_METRICS = ("recall_at_20", "mrr_at_10", "ndcg_at_5", "no_result_rate")
LATENCY_METRICS = ("latency_ms_p50", "latency_ms_p95")
SECTION_KEYS = ("dense_only", "dense_rerank")
GATE_SECTION = "dense_rerank"
STATUS_LINE = "MEM_EVAL_CHECK status={status} exit={code}"


class ReportInvalid(Exception):
    pass


def _invalid(detail: str) -> int:
    print(f"ERROR detail={detail}")
    print(STATUS_LINE.format(status="invalid", code=2))
    return 2


def _load_report(path: str, label: str) -> dict:
    file = Path(path)
    if not file.is_file():
        raise ReportInvalid(f"{label} file not found: {path}")
    try:
        body = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportInvalid(f"{label} is not readable JSON: {exc}") from None
    if not isinstance(body, dict):
        raise ReportInvalid(f"{label} root must be a JSON object")
    return body


def _is_finite_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _validate_report(report: dict, label: str) -> None:
    if report.get("mode") != "real":
        raise ReportInvalid(
            f"{label}: mode={report.get('mode')!r} != 'real'; "
            "fake 报告显式拒绝用于质量门"
        )
    for key in ("corpus_size", "query_count"):
        value = report.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ReportInvalid(f"{label}: {key} must be a positive integer")
    for section in SECTION_KEYS:
        metrics = report.get(section)
        if not isinstance(metrics, dict):
            raise ReportInvalid(f"{label}: missing metrics object '{section}'")
        for key in RATE_METRICS:
            if key not in metrics or not _is_finite_number(metrics[key]):
                raise ReportInvalid(
                    f"{label}: {section}.{key} missing or not a finite number"
                )
            if not 0.0 <= float(metrics[key]) <= 1.0:
                raise ReportInvalid(
                    f"{label}: {section}.{key} out of range [0,1]: {metrics[key]}"
                )
        for key in LATENCY_METRICS:
            if key not in metrics or not _is_finite_number(metrics[key]):
                raise ReportInvalid(
                    f"{label}: {section}.{key} missing or not a finite number"
                )
            if float(metrics[key]) < 0.0:
                raise ReportInvalid(f"{label}: {section}.{key} must be >= 0")
        degraded = metrics.get("degraded_count")
        if not isinstance(degraded, int) or isinstance(degraded, bool) or degraded < 0:
            raise ReportInvalid(
                f"{label}: {section}.degraded_count must be a non-negative integer"
            )


def _validate_threshold_args(args: argparse.Namespace) -> None:
    for name in ("min_recall20", "min_mrr10", "min_ndcg5", "max_no_result_rate"):
        value = getattr(args, name)
        if value is not None and not 0.0 <= value <= 1.0:
            raise ReportInvalid(f"--{name.replace('_', '-')} must be within [0,1]")
    if args.max_p95_ms is not None and (
        not math.isfinite(args.max_p95_ms) or args.max_p95_ms < 0
    ):
        raise ReportInvalid("--max-p95-ms must be finite and >= 0")
    for name in ("max_mrr_drop", "max_ndcg_drop"):
        value = getattr(args, name)
        if value is not None and not 0.0 <= value <= 1.0:
            raise ReportInvalid(f"--{name.replace('_', '-')} must be within [0,1]")


def _has_any_check(args: argparse.Namespace) -> bool:
    thresholds = (
        args.min_recall20,
        args.min_mrr10,
        args.min_ndcg5,
        args.max_p95_ms,
        args.max_no_result_rate,
    )
    if any(value is not None for value in thresholds):
        return True
    if args.baseline is not None and any(
        value is not None for value in (args.max_mrr_drop, args.max_ndcg_drop)
    ):
        return True
    return False


def _threshold_failures(report: dict, args: argparse.Namespace) -> list[dict]:
    metrics = report[GATE_SECTION]
    failures: list[dict] = []

    def check(name: str, key: str, limit: float, op: str, worse) -> None:
        value = float(metrics[key])
        if worse(value, limit):
            failures.append(
                {
                    "check": name,
                    "section": GATE_SECTION,
                    "op": op,
                    "value": value,
                    "threshold": limit,
                }
            )

    if args.min_recall20 is not None:
        check("min_recall20", "recall_at_20", args.min_recall20, "min", lambda v, t: v < t)
    if args.min_mrr10 is not None:
        check("min_mrr10", "mrr_at_10", args.min_mrr10, "min", lambda v, t: v < t)
    if args.min_ndcg5 is not None:
        check("min_ndcg5", "ndcg_at_5", args.min_ndcg5, "min", lambda v, t: v < t)
    if args.max_p95_ms is not None:
        check(
            "max_p95_ms",
            "latency_ms_p95",
            args.max_p95_ms,
            "max",
            lambda v, t: v > t,
        )
    if args.max_no_result_rate is not None:
        check(
            "max_no_result_rate",
            "no_result_rate",
            args.max_no_result_rate,
            "max",
            lambda v, t: v > t,
        )
    return failures


def _baseline_failures(
    report: dict, baseline: dict, args: argparse.Namespace
) -> list[dict]:
    failures: list[dict] = []
    current = report[GATE_SECTION]
    previous = baseline[GATE_SECTION]
    for name, key in (
        ("max_mrr_drop", "mrr_at_10"),
        ("max_ndcg_drop", "ndcg_at_5"),
    ):
        limit = getattr(args, name)
        if limit is None:
            continue
        drop = float(previous[key]) - float(current[key])
        if drop > limit:
            failures.append(
                {
                    "check": name,
                    "section": GATE_SECTION,
                    "op": "drop_max",
                    "value": round(drop, 6),
                    "threshold": limit,
                    "baseline_value": float(previous[key]),
                }
            )
    return failures


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="记忆评测报告质量门检查（离线，不触运行时/外部通知）"
    )
    parser.add_argument("--report", required=True, help="待检评测报告 JSON 路径")
    parser.add_argument("--baseline", default=None, help="基线评测报告 JSON 路径")
    parser.add_argument("--min-recall20", type=float, default=None, help="Recall@20 下限")
    parser.add_argument("--min-mrr10", type=float, default=None, help="MRR@10 下限")
    parser.add_argument("--min-ndcg5", type=float, default=None, help="nDCG@5 下限")
    parser.add_argument("--max-p95-ms", type=float, default=None, help="p95 延迟上限（毫秒）")
    parser.add_argument(
        "--max-no-result-rate", type=float, default=None, help="无结果率上限"
    )
    parser.add_argument(
        "--max-mrr-drop",
        type=float,
        default=None,
        help="相对基线允许的 MRR@10 下降幅度（需配合 --baseline）",
    )
    parser.add_argument(
        "--max-ndcg-drop",
        type=float,
        default=None,
        help="相对基线允许的 nDCG@5 下降幅度（需配合 --baseline）",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        if (
            args.max_mrr_drop is not None or args.max_ndcg_drop is not None
        ) and args.baseline is None:
            return _invalid("baseline drop limits require --baseline")
        if not _has_any_check(args):
            print("ERROR detail=no thresholds configured; quality gate not evaluated")
            print(STATUS_LINE.format(status="not_configured", code=2))
            return 2
        _validate_threshold_args(args)
        report = _load_report(args.report, "report")
        _validate_report(report, "report")
        baseline = None
        if args.baseline is not None:
            baseline = _load_report(args.baseline, "baseline")
            _validate_report(baseline, "baseline")
        failures = _threshold_failures(report, args)
        if baseline is not None:
            failures.extend(_baseline_failures(report, baseline, args))
    except ReportInvalid as exc:
        return _invalid(str(exc))

    if failures:
        for failure in failures:
            baseline_note = (
                f" baseline_value={failure['baseline_value']}"
                if "baseline_value" in failure
                else ""
            )
            print(
                f"ALERT check={failure['check']} section={failure['section']} "
                f"op={failure['op']} value={failure['value']} "
                f"threshold={failure['threshold']}{baseline_note}"
            )
        print(
            STATUS_LINE.format(status="fail", code=1)
            + f" checks_failed={len(failures)}"
        )
        return 1
    print(f"MEM_EVAL_CHECK status=pass section={GATE_SECTION} exit=0")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
