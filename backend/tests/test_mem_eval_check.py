import json
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND_ROOT.parent / "scripts" / "mem_eval_check.py"


def make_report(
    mode="real",
    recall=0.95,
    mrr=0.9,
    ndcg=0.9,
    no_result=0.0,
    p95=100.0,
    degraded=0,
):
    section = {
        "recall_at_20": recall,
        "mrr_at_10": mrr,
        "ndcg_at_5": ndcg,
        "no_result_rate": no_result,
        "degraded_count": degraded,
        "latency_ms_p50": 50.0,
        "latency_ms_p95": p95,
    }
    return {
        "mode": mode,
        "model": "BAAI/bge-m3",
        "generated_at": "2026-11-21T00:00:00+00:00",
        "corpus_size": 52,
        "query_count": 28,
        "dense_only": dict(section, degraded_count=28),
        "dense_rerank": section,
        "per_scenario": {"dense_rerank": {}, "dense_only": {}},
        "samples": {"dense_only": [], "dense_rerank": []},
        "notes": [],
        "db": "/tmp/opencode/mem_eval-x/eval.db",
    }


def run_check(report_path, *extra):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--report", str(report_path), *extra],
        capture_output=True,
        text=True,
        timeout=60,
    )


def write_json(tmp_path, name, body) -> Path:
    path = tmp_path / name
    if isinstance(body, str):
        path.write_text(body, encoding="utf-8")
    else:
        path.write_text(json.dumps(body), encoding="utf-8")
    return path


PASS_ARGS = (
    "--min-recall20", "0.8",
    "--min-mrr10", "0.7",
    "--min-ndcg5", "0.6",
    "--max-p95-ms", "500",
    "--max-no-result-rate", "0.05",
)


def test_fake_report_rejected_for_quality_gate(tmp_path):
    report = write_json(tmp_path, "fake.json", make_report(mode="fake"))
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 2
    assert "mode='fake'" in result.stdout
    assert "status=invalid" in result.stdout


def test_missing_report_file_is_invalid(tmp_path):
    result = run_check(tmp_path / "no-such.json", *PASS_ARGS)
    assert result.returncode == 2
    assert "not found" in result.stdout


def test_bad_json_is_invalid(tmp_path):
    report = write_json(tmp_path, "broken.json", "{not-json")
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 2
    assert "status=invalid" in result.stdout


def test_nan_metric_is_invalid(tmp_path):
    body = make_report()
    body["dense_rerank"]["mrr_at_10"] = float("nan")
    report = write_json(tmp_path, "nan.json", body)
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 2
    assert "not a finite number" in result.stdout


def test_out_of_range_metric_is_invalid(tmp_path):
    body = make_report()
    body["dense_rerank"]["mrr_at_10"] = 1.5
    report = write_json(tmp_path, "range.json", body)
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 2
    assert "out of range" in result.stdout


def test_missing_section_is_invalid(tmp_path):
    body = make_report()
    del body["dense_rerank"]
    report = write_json(tmp_path, "nosection.json", body)
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 2
    assert "missing metrics object" in result.stdout


def test_passing_thresholds_exit_zero(tmp_path):
    report = write_json(tmp_path, "good.json", make_report())
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 0, result.stdout
    assert "status=pass" in result.stdout
    assert "section=dense_rerank" in result.stdout


def test_metric_below_threshold_fails_with_alert(tmp_path):
    report = write_json(tmp_path, "low.json", make_report(mrr=0.55, p95=900.0))
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 1
    assert "ALERT check=min_mrr10" in result.stdout
    assert "ALERT check=max_p95_ms" in result.stdout
    assert "checks_failed=2" in result.stdout
    assert "status=fail" in result.stdout


def test_no_result_rate_over_limit_fails(tmp_path):
    report = write_json(tmp_path, "empty.json", make_report(no_result=0.2))
    result = run_check(report, *PASS_ARGS)
    assert result.returncode == 1
    assert "ALERT check=max_no_result_rate" in result.stdout


def test_baseline_regression_beyond_drop_limit_fails(tmp_path):
    baseline = write_json(tmp_path, "baseline.json", make_report(mrr=0.9, ndcg=0.9))
    current = write_json(tmp_path, "current.json", make_report(mrr=0.75, ndcg=0.7))
    result = run_check(
        current,
        "--baseline", str(baseline),
        "--max-mrr-drop", "0.05",
        "--max-ndcg-drop", "0.05",
    )
    assert result.returncode == 1
    assert "ALERT check=max_mrr_drop" in result.stdout
    assert "baseline_value=0.9" in result.stdout
    assert "ALERT check=max_ndcg_drop" in result.stdout


def test_baseline_regression_within_tolerance_passes(tmp_path):
    baseline = write_json(tmp_path, "baseline.json", make_report(mrr=0.9, ndcg=0.9))
    current = write_json(tmp_path, "current.json", make_report(mrr=0.85, ndcg=0.88))
    result = run_check(
        current,
        "--baseline", str(baseline),
        "--max-mrr-drop", "0.1",
        "--max-ndcg-drop", "0.1",
    )
    assert result.returncode == 0, result.stdout
    assert "status=pass" in result.stdout


def test_no_thresholds_reports_not_configured(tmp_path):
    report = write_json(tmp_path, "good.json", make_report())
    result = run_check(report)
    assert result.returncode == 2
    assert "no thresholds configured" in result.stdout
    assert "status=not_configured" in result.stdout


def test_baseline_without_drop_limits_is_not_configured(tmp_path):
    baseline = write_json(tmp_path, "baseline.json", make_report())
    current = write_json(tmp_path, "current.json", make_report())
    result = run_check(current, "--baseline", str(baseline))
    assert result.returncode == 2
    assert "status=not_configured" in result.stdout


def test_drop_limit_without_baseline_is_invalid(tmp_path):
    report = write_json(tmp_path, "good.json", make_report())
    result = run_check(report, "--max-mrr-drop", "0.05")
    assert result.returncode == 2
    assert "require --baseline" in result.stdout


def test_invalid_threshold_value_is_invalid(tmp_path):
    report = write_json(tmp_path, "good.json", make_report())
    result = run_check(report, "--min-mrr10", "1.5")
    assert result.returncode == 2
    assert "--min-mrr10 must be within [0,1]" in result.stdout
