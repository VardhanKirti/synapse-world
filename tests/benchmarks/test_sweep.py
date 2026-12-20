import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("benchmarks_sweep", ROOT / "benchmarks" / "sweep.py")
benchmarks_sweep = importlib.util.module_from_spec(spec)
sys.modules["benchmarks_sweep"] = benchmarks_sweep
spec.loader.exec_module(benchmarks_sweep)


def test_sweep_aggregates_across_seeds(tmp_path):
    report = benchmarks_sweep.sweep(
        seeds=[1, 2, 3], scenarios=["baseline"], policies=["random", "utility"],
        ticks=40, out_dir=tmp_path,
    )
    assert set(report["results"]) == {"baseline/random", "baseline/utility"}
    for key in report["results"]:
        for field in benchmarks_sweep.OUTCOME_FIELDS:
            assert report["results"][key][field]["n"] == 3

    assert (tmp_path / "sweep_report.json").exists()
    assert (tmp_path / "sweep_report.csv").exists()
    # 3 seeds x 1 scenario x 2 policies = 6 individual run directories
    assert len(list((tmp_path / "runs").iterdir())) == 6


def test_sweep_report_is_valid_json_and_csv_matches(tmp_path):
    benchmarks_sweep.sweep(seeds=[1], scenarios=["baseline"], policies=["utility"], ticks=20, out_dir=tmp_path)
    report = json.loads((tmp_path / "sweep_report.json").read_text())
    csv_lines = (tmp_path / "sweep_report.csv").read_text().strip().splitlines()
    assert len(csv_lines) == 1 + len(report["results"])  # header + one row per scenario/policy
