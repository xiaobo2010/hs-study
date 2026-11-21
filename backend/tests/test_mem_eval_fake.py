import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND_ROOT.parent / "scripts" / "mem_eval.py"


def test_mem_eval_fake_mode_produces_metric_report(tmp_path):
    out = tmp_path / "report.json"
    db = tmp_path / "eval.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--fake",
            "--db",
            str(db),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"

    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["mode"] == "fake"
    assert report["corpus_size"] >= 40
    assert report["query_count"] >= 20
    for mode in ("dense_only", "dense_rerank"):
        metrics = report[mode]
        for key in (
            "recall_at_20",
            "mrr_at_10",
            "ndcg_at_5",
            "no_result_rate",
            "latency_ms_p50",
            "latency_ms_p95",
        ):
            assert key in metrics, f"{mode}.{key} missing"
        assert 0.0 <= metrics["mrr_at_10"] <= 1.0
        assert 0.0 <= metrics["ndcg_at_5"] <= 1.0
    # Dense-only 走 rerank 不可用降级路径，全部 degraded；Dense+Rerank 正常
    assert report["dense_only"]["degraded_count"] == report["query_count"]
    assert report["dense_rerank"]["degraded_count"] == 0
    # 场景覆盖计划要求
    assert set(report["per_scenario"]["dense_rerank"]) == {
        "cn_semantic_rewrite",
        "math_concept",
        "english_learning",
        "cross_topic",
        "short_query",
        "long_query",
    }


def test_mem_eval_real_mode_requires_env_key():
    env = {**os.environ, "SILICONFLOW_API_KEY": ""}
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    assert result.returncode == 2
    assert "SILICONFLOW_API_KEY" in result.stderr


def _run_fake(db_arg: list[str], tmp_path) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path}/unused.db"}
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--fake", "--out", str(tmp_path / "report.json"), *db_arg],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )


def test_mem_eval_refuses_existing_db_even_under_tmp(tmp_path):
    # 已有文件一律拒绝覆盖，不看路径前缀（含 /tmp 下与名字带 tmp 的路径）
    suspicious = tmp_path / "tmpfoo"
    suspicious.mkdir()
    db = suspicious / "eval.db"
    db.write_text("KEEP-ME", encoding="utf-8")

    result = _run_fake(["--db", str(db)], tmp_path)
    assert result.returncode == 2, result.stderr
    assert "已存在" in result.stderr
    assert db.read_text(encoding="utf-8") == "KEEP-ME"


def test_mem_eval_refuses_symlink_db_and_keeps_target_intact(tmp_path):
    real = tmp_path / "real.db"
    real.write_text("KEEP-ME", encoding="utf-8")
    link = tmp_path / "link.db"
    link.symlink_to(real)

    result = _run_fake(["--db", str(link)], tmp_path)
    assert result.returncode == 2, result.stderr
    assert "symlink" in result.stderr
    assert real.read_text(encoding="utf-8") == "KEEP-ME"
    assert not link.exists() or link.is_symlink()

    # 悬空 symlink 同样拒绝，不落盘
    dangling = tmp_path / "dangling.db"
    dangling.symlink_to(tmp_path / "no-such-target.db")
    result = _run_fake(["--db", str(dangling)], tmp_path)
    assert result.returncode == 2, result.stderr
    assert dangling.is_symlink()
    assert not (tmp_path / "no-such-target.db").exists()


def test_mem_eval_default_db_is_unique_temp_and_reusable_runs(tmp_path):
    # 缺省 --db：每次唯一临时目录（/tmp/opencode 下），两次运行互不冲突
    first = _run_fake([], tmp_path)
    assert first.returncode == 0, first.stderr
    second = _run_fake([], tmp_path)
    assert second.returncode == 0, second.stderr

    first_db = Path(_extract_line_value(first.stdout, "评测库"))
    second_db = Path(_extract_line_value(second.stdout, "评测库"))
    assert first_db != second_db
    assert first_db.parent != second_db.parent
    for db in (first_db, second_db):
        assert str(db).startswith("/tmp/opencode/mem_eval-")
        assert db.exists()
    for report in (tmp_path / "report.json",):
        assert report.exists()


def _extract_line_value(stdout: str, marker: str) -> str:
    for line in stdout.splitlines():
        if marker in line:
            return line.split(marker)[1].strip()
    raise AssertionError(f"marker {marker!r} not in stdout:\n{stdout}")
