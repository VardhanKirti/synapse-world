#!/usr/bin/env python3
"""Multi-seed, multi-scenario baseline comparison (guide §16 "Protocol" and
"Measures": "Compare mean and variability across seeds; do not
cherry-pick"). Runs ``run.run()`` once per (scenario, policy, seed)
combination and aggregates outcome metrics across seeds.

Only baselines A (random) and B (utility) are swept here — see
``run.py``'s own docstring for why C/D aren't run from a standalone script.
The guide's full protocol is 10 seeds x 3 scenarios x 4 baselines x 1,000
ticks; this defaults to the same seed/scenario/tick counts for A/B, which
is itself real, honest data (not the complete protocol, since C/D are
missing) — the manifest says so explicitly.

Usage:
    uv run python benchmarks/sweep.py --ticks 1000
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as benchmarks_run  # noqa: E402

OUTCOME_FIELDS = ["survival_pct", "avg_health_pct", "gini", "avg_integrity_pct"]


def _mean_std(values: list[float]) -> tuple[float, float]:
    if not values:
        return (float("nan"), float("nan"))
    mean = statistics.fmean(values)
    std = statistics.pstdev(values) if len(values) > 1 else 0.0
    return (round(mean, 4), round(std, 4))


def sweep(seeds: list[int], scenarios: list[str], policies: list[str], ticks: int, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    runs_dir = out_dir / "runs"
    aggregate: dict[str, dict] = {}

    for scenario in scenarios:
        for policy in policies:
            per_seed_final = []
            cooperation_rates = []
            for seed in seeds:
                run_dir = runs_dir / f"{scenario}_{policy}_seed{seed}"
                benchmarks_run.run(scenario, seed, ticks, policy, sample_every=max(ticks // 20, 1), out_dir=run_dir)
                manifest = json.loads((run_dir / "manifest.json").read_text())
                per_seed_final.append(manifest["final_metrics"])
                if manifest["cooperation_rate"] is not None:
                    cooperation_rates.append(manifest["cooperation_rate"])

            key = f"{scenario}/{policy}"
            stats = {}
            for field in OUTCOME_FIELDS:
                values = [m[field] for m in per_seed_final if m.get(field) is not None]
                mean, std = _mean_std(values)
                stats[field] = {"mean": mean, "std": std, "n": len(values)}
            stats["cooperation_rate"] = {
                "mean": _mean_std(cooperation_rates)[0] if cooperation_rates else None,
                "n_resolved": len(cooperation_rates),
            }
            aggregate[key] = stats

    report = {
        "seeds": seeds,
        "scenarios": scenarios,
        "policies": policies,
        "ticks": ticks,
        "note": (
            "Baselines C/D (LLM-driven) are not included — see run.py. This compares only "
            "A (random) and B (utility) across seeds/scenarios, which is real data, just not "
            "the guide's complete 4-baseline protocol."
        ),
        "results": aggregate,
    }
    (out_dir / "sweep_report.json").write_text(json.dumps(report, indent=2))
    _write_csv(report, out_dir / "sweep_report.csv")
    print(f"wrote {out_dir}/sweep_report.json and sweep_report.csv ({len(seeds)} seeds x "
          f"{len(scenarios)} scenarios x {len(policies)} policies)")
    return report


def _write_csv(report: dict, path: Path) -> None:
    import csv

    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario", "policy", *[f"{field}_mean" for field in OUTCOME_FIELDS],
                          *[f"{field}_std" for field in OUTCOME_FIELDS], "cooperation_rate_mean", "n_seeds"])
        for key, stats in report["results"].items():
            scenario, policy = key.split("/")
            writer.writerow([
                scenario, policy,
                *[stats[field]["mean"] for field in OUTCOME_FIELDS],
                *[stats[field]["std"] for field in OUTCOME_FIELDS],
                stats["cooperation_rate"]["mean"],
                stats[OUTCOME_FIELDS[0]]["n"],
            ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", default="1,2,3,4,5,6,7,8,9,10")
    parser.add_argument("--scenarios", default="baseline,water_crisis,trade_boom")
    parser.add_argument("--policies", default="random,utility")
    parser.add_argument("--ticks", type=int, default=1000)
    parser.add_argument("--out-dir", type=Path, default=Path("benchmarks/results/sweep"))
    args = parser.parse_args()

    seeds = [int(s) for s in args.seeds.split(",")]
    scenarios = args.scenarios.split(",")
    policies = args.policies.split(",")
    sweep(seeds, scenarios, policies, args.ticks, args.out_dir)


if __name__ == "__main__":
    main()
