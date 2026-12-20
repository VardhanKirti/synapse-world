# ADR-0001: Modular monolith with a separate inference worker

**Status:** Accepted
**Date:** 2026-12-20

## Context

The guide (§03 System architecture) specifies: "Use a modular monolith plus
a separate inference worker. Avoid premature microservices." It requires one
authoritative writer per world (a PostgreSQL advisory lock), clear
domain/application/infrastructure/presentation boundaries, and a scale path
that adds partitions/workers only after measuring contention.

## Decision

- One Python process (the "world runner") owns all mutation of a given
  world's state, serialized through a per-world advisory lock.
- API (FastAPI) processes are stateless and never mutate simulation state
  directly — they submit commands to a durable queue and read snapshots/events.
- A separate inference worker process handles network calls to AI providers,
  decoupling LLM latency from the simulation tick loop.
- The domain layer (`packages/domain/synapse_domain`) has zero third-party
  dependencies and performs no I/O, so it is portable, unit-testable in
  isolation, and could in principle run inside a different host process
  without change.
- Valkey/Redis is optional, for transient fan-out only; PostgreSQL remains
  the durable source of truth.

## Consequences

- Simple to reason about and deploy locally (the guide's "local-first, no
  mandatory paid infrastructure" requirement); a single `docker compose up`
  can run the whole stack.
- The advisory-lock-per-world design means horizontal scaling happens by
  adding world *partitions*, not by splitting this world's logic into
  services — avoids the premature-microservices trap explicitly warned
  against in the guide.
- Risk: a single world runner is a single point of contention for a given
  world. Mitigation (per guide): measure before adding partitions/workers;
  do not pre-optimize.
- The domain package's zero-dependency constraint is enforced structurally
  (its `pyproject.toml` declares no dependencies), not just by code review
  discipline.
