"""Headless runner: ``python -m synapse_domain.cli --scenario water_crisis --ticks 1000``."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from . import PRESETS, Engine, generate_world, state_hash
from .metrics import sample


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a Synapse World scenario headlessly.")
    parser.add_argument("--scenario", choices=sorted(PRESETS), default="baseline")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--ticks", type=int, default=1000)
    parser.add_argument("--population", type=int, default=None)
    parser.add_argument("--sample-every", type=int, default=100)
    args = parser.parse_args(argv)

    config = PRESETS[args.scenario]
    overrides = {}
    if args.seed is not None:
        overrides["seed"] = args.seed
    if args.population is not None:
        overrides["population"] = args.population
    if overrides:
        config = config.with_overrides(**overrides)

    engine = Engine(generate_world(config))
    kinds: Counter[str] = Counter()
    for _ in range(args.ticks):
        for e in engine.step():
            kinds[e.kind] += 1
        if engine.state.tick % args.sample_every == 0:
            print(json.dumps(sample(engine.state).to_dict()))
    print(json.dumps({"final_hash": state_hash(engine.state), "events": dict(sorted(kinds.items()))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
