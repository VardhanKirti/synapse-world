#!/usr/bin/env python3
"""Headless benchmark harness (guide §16), independent of the API/UI.

Runs the domain engine directly under a chosen policy and scenario, and
writes a manifest + per-tick metrics (CSV/JSONL) + a summary plot. Every
number in the output comes from actually running the simulation for the
requested number of ticks — nothing here is estimated or invented.

Baselines implemented: A (random legal actions) and B (the real utility
policy). C ("hybrid event-triggered LLM without retrieval") and D ("hybrid
with retrieval and budget routing") need the live AI pipeline in
``apps/api`` (provider keys, a running Postgres, the orchestrator) and are
not meaningful to run from this standalone script against real providers —
see ROADMAP.md for why. ``--policy hybrid_llm_fake`` is offered for
structural testing only (uses ``FakeProvider``, produces no evidence about
real model quality) and says so in its own manifest.

Usage:
    uv run python benchmarks/run.py --scenario baseline --seed 1 --ticks 1000 --policy utility
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from synapse_domain import PRESETS, Engine, Planner, RandomPolicy, generate_world
from synapse_domain.metrics import sample

POLICIES = {"random": RandomPolicy, "utility": Planner}


def _commit_hash() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent.parent,
            capture_output=True, text=True, check=True, timeout=5,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _cooperation_rate(events_by_kind: dict[str, int]) -> float | None:
    accepted = events_by_kind.get("trade_accepted", 0)
    rejected = events_by_kind.get("trade_rejected", 0)
    resolved = accepted + rejected
    return None if resolved == 0 else round(accepted / resolved, 4)


def run(scenario_id: str, seed: int, ticks: int, policy: str, sample_every: int, out_dir: Path) -> None:
    if policy not in POLICIES:
        raise SystemExit(
            f"--policy must be one of {sorted(POLICIES)}; "
            f"C/D (LLM-driven baselines) require the live apps/api stack, not this script"
        )
    config = PRESETS[scenario_id].with_overrides(seed=seed)
    state = generate_world(config)
    engine = Engine(state, policy_factory=POLICIES[policy])

    samples = []
    events_by_kind: dict[str, int] = {}
    for tick in range(ticks):
        events = engine.step()
        for ev in events:
            events_by_kind[ev.kind] = events_by_kind.get(ev.kind, 0) + 1
        if tick % sample_every == 0 or tick == ticks - 1:
            samples.append(sample(engine.state))

    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "scenario_id": scenario_id,
        "seed": seed,
        "ticks": ticks,
        "policy": policy,
        "sample_every": sample_every,
        "commit_hash": _commit_hash(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hardware": {"platform": platform.platform(), "python": platform.python_version()},
        "final_metrics": asdict(samples[-1]) if samples else None,
        "cooperation_rate": _cooperation_rate(events_by_kind),
        "event_counts": dict(sorted(events_by_kind.items())),
        "limitations": [
            "Baselines C/D (LLM-driven) are not run by this script; they need the live "
            "apps/api orchestrator, a real Postgres, and real provider keys.",
            "cooperation_rate is null when zero trade offers were resolved during the run "
            "(no citizen behavior proposes trades autonomously yet — see ROADMAP.md).",
        ],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    fieldnames = list(asdict(samples[0]).keys()) if samples else []
    with (out_dir / "metrics.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for s in samples:
            writer.writerow(asdict(s))
    with (out_dir / "metrics.jsonl").open("w") as f:
        for s in samples:
            f.write(json.dumps(asdict(s)) + "\n")

    _plot(samples, out_dir)
    print(f"wrote {out_dir}/manifest.json, metrics.csv, metrics.jsonl, summary.png")


def _plot(samples: list, out_dir: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed (uv sync --group benchmarks) — skipping summary.png", file=sys.stderr)
        return
    if not samples:
        return
    ticks = [s.tick for s in samples]
    fig, axes = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    axes[0].plot(ticks, [s.survival_pct for s in samples], label="survival %")
    axes[0].plot(ticks, [s.avg_health_pct for s in samples], label="avg health %")
    axes[0].set_ylabel("%")
    axes[0].legend()
    axes[1].plot(ticks, [s.gini if s.gini is not None else float("nan") for s in samples], label="gini")
    axes[1].set_ylabel("gini")
    axes[1].set_xlabel("tick")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(out_dir / "summary.png", dpi=120)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", default="baseline", choices=sorted(PRESETS))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--ticks", type=int, default=1000)
    parser.add_argument("--policy", default="utility", choices=sorted(POLICIES))
    parser.add_argument("--sample-every", type=int, default=20)
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    out_dir = args.out_dir or Path("benchmarks/results") / (
        f"{args.scenario}_{args.policy}_seed{args.seed}_"
        f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    )
    run(args.scenario, args.seed, args.ticks, args.policy, args.sample_every, out_dir)


if __name__ == "__main__":
    main()
