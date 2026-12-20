"""Smoke test for the headless CLI runner used for demos and benchmarks."""

import json

from synapse_domain.cli import main


def test_cli_runs_and_prints_final_hash(capsys):
    rc = main(["--scenario", "baseline", "--seed", "1", "--ticks", "40", "--sample-every", "20"])
    assert rc == 0
    lines = capsys.readouterr().out.strip().splitlines()
    *samples, final = lines
    assert len(samples) == 2
    for line in samples:
        payload = json.loads(line)
        assert "survival_pct" in payload
    final_payload = json.loads(final)
    assert "final_hash" in final_payload
    assert isinstance(final_payload["events"], dict)
