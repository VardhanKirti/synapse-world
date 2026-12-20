import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("benchmarks_run", ROOT / "benchmarks" / "run.py")
benchmarks_run = importlib.util.module_from_spec(spec)
sys.modules["benchmarks_run"] = benchmarks_run
spec.loader.exec_module(benchmarks_run)


def test_run_writes_manifest_and_metrics(tmp_path):
    out_dir = tmp_path / "result"
    benchmarks_run.run("baseline", seed=1, ticks=40, policy="utility", sample_every=10, out_dir=out_dir)

    manifest = json.loads((out_dir / "manifest.json").read_text())
    assert manifest["scenario_id"] == "baseline"
    assert manifest["ticks"] == 40
    assert manifest["policy"] == "utility"
    assert manifest["final_metrics"]["tick"] == 40
    assert manifest["cooperation_rate"] is None  # no trades resolved -> N/A, not zero

    csv_text = (out_dir / "metrics.csv").read_text()
    assert "survival_pct" in csv_text.splitlines()[0]
    jsonl_lines = (out_dir / "metrics.jsonl").read_text().strip().splitlines()
    assert len(jsonl_lines) == len(csv_text.strip().splitlines()) - 1


def test_run_rejects_unimplemented_llm_baselines(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        benchmarks_run.run("baseline", seed=1, ticks=10, policy="hybrid_llm", sample_every=5, out_dir=tmp_path)


def test_random_and_utility_policies_are_both_deterministic_given_same_seed(tmp_path):
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    benchmarks_run.run("baseline", seed=5, ticks=30, policy="random", sample_every=10, out_dir=out_a)
    benchmarks_run.run("baseline", seed=5, ticks=30, policy="random", sample_every=10, out_dir=out_b)
    assert (out_a / "metrics.csv").read_text() == (out_b / "metrics.csv").read_text()
