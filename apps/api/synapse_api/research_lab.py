"""Read-only research instrumentation and reproducible offline evaluations."""
from __future__ import annotations

from collections import Counter
from threading import BoundedSemaphore
from functools import wraps
from statistics import mean, pstdev
from time import perf_counter
import json
import uuid

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, or_, select
from synapse_domain import Engine, Planner, RandomPolicy, PRESETS, generate_world, state_hash
from synapse_domain.metrics import resource_totals, sample, total_credits
from synapse_domain.model import RESOURCES

from .ai.contract import DecisionRequest, parse_response
from .memory.embedder import build_embedder
from .memory.store import retrieve
from .models import Command, Event, Memory, UsageLedger

router = APIRouter()
_experiment_slots = BoundedSemaphore(1)
_experiment_queue = BoundedSemaphore(3)


def bounded_experiment(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        if not _experiment_queue.acquire(blocking=False):
            raise HTTPException(429, "Experiment queue is full; retry later")
        try:
            if not _experiment_slots.acquire(timeout=60):
                raise HTTPException(503, "Experiment queue timed out; retry later")
            try:
                return func(*args, **kwargs)
            finally:
                _experiment_slots.release()
        finally:
            _experiment_queue.release()
    return wrapped



def percentile(values: list[float], quantile: float = .95) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered)-1, int((len(ordered)-1)*quantile+.5))], 3)


@router.get('/worlds/{world_id}/intelligence')
async def intelligence(world_id: uuid.UUID, request: Request) -> dict:
    async with request.app.state.sessionmaker() as session:
        usage = (await session.execute(select(UsageLedger).where(UsageLedger.world_id == world_id).order_by(UsageLedger.reserved_at.desc()))).scalars().all()
        counts = (await session.execute(select(Memory.kind, func.count(Memory.id), func.count(Memory.embedding)).where(Memory.world_id == world_id).group_by(Memory.kind))).all()
        command_counts = (await session.execute(select(Command.status, func.count(Command.id)).where(Command.world_id == world_id, Command.kind == 'ai_directive').group_by(Command.status))).all()
    providers = []
    for name in sorted({row.provider for row in usage}):
        rows = [row for row in usage if row.provider == name]
        statuses = Counter(row.status for row in rows)
        latencies = [(row.settled_at-row.reserved_at).total_seconds()*1000 for row in rows if row.settled_at]
        providers.append({'provider': name, 'attempts': len(rows), 'committed': statuses['committed'], 'failed': statuses['failed'], 'reserved': statuses['reserved'], 'reserved_tokens': sum(row.reserved_tokens for row in rows), 'settlement_p95_ms': percentile(latencies)})
    return {'attempts': len(usage), 'providers': providers, 'memory': [{'kind': kind, 'count': count, 'embedded': embedded} for kind, count, embedded in counts], 'directives': dict(command_counts),
            'recent_attempts': [{'provider': row.provider, 'status': row.status, 'category': row.category, 'reserved_tokens': row.reserved_tokens, 'reserved_at': row.reserved_at.isoformat(), 'settlement_ms': round((row.settled_at-row.reserved_at).total_seconds()*1000, 2) if row.settled_at else None} for row in usage[:40]]}


@router.get('/worlds/{world_id}/citizens/{citizen_id}/trace')
async def citizen_trace(world_id: uuid.UUID, citizen_id: int, request: Request) -> dict:
    async with request.app.state.sessionmaker() as session:
        events = (await session.execute(select(Event).where(Event.world_id == world_id, or_(*[Event.payload[field].as_integer() == citizen_id for field in ('citizen_id','from_id','to_id')])).order_by(Event.seq.desc()).limit(100))).scalars().all()
        commands = (await session.execute(select(Command).where(Command.world_id == world_id, Command.kind == 'ai_directive', Command.params['citizen_id'].as_integer() == citizen_id).order_by(Command.created_at.desc()).limit(30))).scalars().all()
        memories = (await session.execute(select(Memory).where(Memory.world_id == world_id, Memory.citizen_id == citizen_id).order_by(Memory.tick.desc()).limit(50))).scalars().all()
    return {'events': [{'seq': row.seq, 'tick': row.tick, 'kind': row.kind, 'payload': row.payload} for row in events],
            'proposals': [{'id': str(row.id), 'status': row.status, 'tick': row.tick, 'params': row.params, 'error': row.error} for row in commands],
            'memories': [{'id': str(row.id), 'kind': row.kind, 'tick': row.tick, 'text': row.text, 'source_event_seq': row.source_event_seq} for row in memories]}


@router.get('/experiments/suite')
@bounded_experiment
def experiment_suite(scenario: str = 'baseline', seed: int = 42, population: int = 32, ticks: int = 200, seed_count: int = 3) -> dict:
    if scenario not in PRESETS or not 1 <= population <= 100 or not 10 <= ticks <= 500 or not 1 <= seed_count <= 5 or not 0 <= seed <= 2**31-6:
        raise HTTPException(422, 'Invalid evaluation configuration')
    runs = []
    for run_seed in range(seed, seed + seed_count):
        config = PRESETS[scenario].with_overrides(seed=run_seed, population=population)
        for policy_name, policy in [('random', RandomPolicy), ('utility', Planner)]:
            engine = Engine(generate_world(config), policy_factory=policy)
            timings, series, kinds = [], [sample(engine.state).to_dict()], Counter()
            violations = 0
            interval = max(1, ticks // 24)
            for index in range(ticks):
                start = perf_counter(); events = engine.step(); timings.append((perf_counter()-start)*1000)
                kinds.update(event.kind for event in events)
                state = engine.state
                if (index+1)%interval == 0 or index+1 == ticks:
                    series.append(sample(state).to_dict())
                    totals = resource_totals(state)
                    violations += sum(totals[r] != state.initial_totals[r]+state.produced[r]-state.consumed[r] for r in RESOURCES)
                    violations += int(total_credits(state) != state.initial_credits)
            runs.append({'policy':policy_name,'seed':run_seed,'series':series,**series[-1], 'p95_ms':percentile(timings), 'ticks_per_second':round(ticks*1000/sum(timings),2), 'plan_failures':kinds['plan_failed'], 'trades':kinds['trade_accepted'], 'rejected_commands':kinds['command_rejected'], 'conservation_violations':violations, 'state_hash':state_hash(engine.state)})
    metrics = ['survival_pct','avg_health_pct','gini','p95_ms','ticks_per_second','plan_failures','trades','rejected_commands','conservation_violations']
    summaries = []
    for policy in ['random','utility']:
        selected = [r for r in runs if r['policy']==policy]
        summaries.append({'policy':policy, 'runs':len(selected), 'metrics':{name:{'mean':round(mean(values),4),'std':round(pstdev(values),4)} for name in metrics if (values:=[r[name] for r in selected if r[name] is not None])}})
    return {'scenario':scenario,'seed':seed,'seed_count':seed_count,'population':population,'ticks':ticks,'runs':runs,'summaries':summaries}


@router.get("/experiments/civilization-suite")
@bounded_experiment
def civilization_suite(study: str = "personality", seed: int = 42, population: int = 32,
                       ticks: int = 100, seed_count: int = 3) -> dict:
    from synapse_domain.model import Role, Traits
    from synapse_domain.clock import phase

    if study not in {"personality", "scarcity", "taxation", "scalability", "civic_services"} or not 1 <= population <= 100 \
            or not 10 <= ticks <= 500 or not 1 <= seed_count <= 5 or not 0 <= seed <= 2**31-6:
        raise HTTPException(422, "Invalid civilization experiment")
    variants = {
        "personality": ("diverse", "uniform"),
        "scarcity": ("baseline", "water_crisis"),
        "taxation": ("low_tax", "high_tax"),
        "scalability": ("32", "100", "500"),
        "civic_services": ("standard_staffing", "reduced_emergency_staff"),
    }[study]
    if study == "scalability" and (ticks > 100 or seed_count > 3):
        raise HTTPException(422, "Scalability runs allow at most 100 ticks and three seeds")
    runs = []
    for run_seed in range(seed, seed + seed_count):
        for variant in variants:
            scenario = variant if study == "scarcity" else "baseline"
            count = int(variant) if study == "scalability" else population
            state = generate_world(PRESETS[scenario].with_overrides(seed=run_seed, population=count))
            if variant == "uniform":
                for citizen in state.citizens:
                    citizen.traits = Traits(50, 50, 50, 50, 50, 50, 50)
            if variant == "reduced_emergency_staff":
                emergency = [c for c in state.citizens if c.role in (Role.DOCTOR, Role.POLICE)]
                for citizen in emergency[::2]:
                    citizen.role = Role.GATHERER
                    citizen.workplace = None
            engine = Engine(state)
            times = []
            violations = 0
            event_counts = Counter()
            staffed_samples = service_samples = 0
            civic = [p for p in state.places if p.kind in {"hospital", "police", "school", "bank", "shop", "restaurant"}]
            for index in range(ticks):
                if study == "taxation":
                    for settlement in state.settlements:
                        settlement.policy["tax_pct"] = 5 if variant == "low_tax" else 25
                started = perf_counter()
                events = engine.step()
                times.append((perf_counter() - started) * 1000)
                event_counts.update(e.kind for e in events)
                if index % 6 == 0 and phase(state.tick) in ("work", "wake", "lunch"):
                    staffed_samples += sum(bool(engine.life.staff_present(p)) for p in civic)
                    service_samples += len(civic)
                totals = resource_totals(state)
                violations += sum(totals[r] != state.initial_totals[r] + state.produced[r] - state.consumed[r] for r in RESOURCES)
                violations += int(total_credits(state) != state.initial_credits)
            living = [c for c in state.citizens if c.alive]
            relations = [r for c in living for r in c.relations.values()]
            opinion = [st.policy["public_opinion"] for st in state.settlements if "public_opinion" in st.policy]
            runs.append({"variant": variant, "seed": run_seed, **sample(state).to_dict(),
                         "savings": sum(c.savings for c in living), "debt": sum(c.debt for c in living),
                         "businesses": sum(p.owner_id is not None for p in state.places),
                         "elections": event_counts["leader_elected"],
                         "settlement_trades": event_counts["settlement_trade"],
                         "rivalry_events": event_counts["settlement_rivalry"],
                         "mean_trust": round(mean(r.trust for r in relations), 2) if relations else None,
                         "mean_affinity": round(mean(r.affinity for r in relations), 2) if relations else None,
                         "mean_loyalty_pct": round(mean(c.loyalty for c in living) / 10, 2) if living else None,
                         "public_opinion_pct": round(mean(opinion) / 10, 2) if opinion else None,
                         "civic_staff_coverage_pct": round(staffed_samples / service_samples * 100, 2) if service_samples else None,
                         "wages_paid": state.counters.get("wages_paid", 0),
                         "injuries": event_counts["citizen_injured"],
                         "arrests": event_counts["arrested"],
                         "p95_ms": percentile(times), "ticks_per_second": round(1000 * len(times) / sum(times), 2),
                         "tax_revenue": state.counters.get("tax_revenue", 0),
                         "public_spending": state.counters.get("public_spending", 0),
                         "conservation_violations": violations, "state_hash": state_hash(state)})
    summary = []
    for variant in variants:
        group = [row for row in runs if row["variant"] == variant]
        metrics = {}
        for key in ("survival_pct", "avg_health_pct", "gini", "p95_ms", "ticks_per_second",
                    "tax_revenue", "public_spending", "conservation_violations", "savings", "debt",
                    "businesses", "elections", "settlement_trades", "rivalry_events", "mean_trust", "mean_affinity",
                    "mean_loyalty_pct", "public_opinion_pct", "civic_staff_coverage_pct", "wages_paid", "injuries", "arrests"):
            values = [row[key] for row in group if row[key] is not None]
            if values:
                metrics[key] = {"mean": round(mean(values), 4), "std": round(pstdev(values), 4),
                                "min": min(values), "max": max(values)}
        summary.append({"variant": variant, "metrics": metrics})
    return {"study": study, "seed": seed, "ticks": ticks, "runs": runs, "summaries": summary}


@router.get("/experiments/recorded-comparison")
async def recorded_comparison(request: Request, left: uuid.UUID, right: uuid.UUID) -> dict:
    from .models import Snapshot, World
    from synapse_domain.serialize import from_dict
    if left == right:
        raise HTTPException(422, "Select two different recorded worlds")
    rows = []
    async with request.app.state.sessionmaker() as session:
        for id in (left, right):
            world = await session.get(World, id)
            if world is None:
                raise HTTPException(404, "Recorded world not found")
            snap = await session.scalar(select(Snapshot).where(Snapshot.world_id == id).order_by(Snapshot.tick.desc()).limit(1))
            if snap is None:
                raise HTTPException(404, "World has no checkpoint")
            usage = (await session.scalars(select(UsageLedger).where(UsageLedger.world_id == id))).all()
            providers = []
            for name in sorted({row.provider for row in usage}):
                group = [row for row in usage if row.provider == name]
                durations = [(row.settled_at - row.reserved_at).total_seconds() * 1000 for row in group if row.settled_at]
                providers.append({"provider": name, "attempts": len(group),
                                  "accepted": sum(row.status == "committed" for row in group),
                                  "reserved_tokens": sum(row.reserved_tokens for row in group),
                                  "p95_ms": percentile(durations)})
            rows.append({"id": str(id), "scenario": world.scenario_id, "seed": world.seed,
                         "ai_mode": world.config.get("ai_mode", "hybrid"),
                         "memory_enabled": world.config.get("memory_enabled", True),
                         "metrics": sample(from_dict(snap.state)).to_dict(), "providers": providers})
    matched = all(rows[0][key] == rows[1][key] for key in ("scenario", "seed")) and all(
        rows[0]["metrics"][key] == rows[1]["metrics"][key] for key in ("tick", "population"))
    return {"matched_initial_conditions_and_tick": matched, "worlds": rows}


@router.get('/experiments/contract')
def contract_evaluation() -> dict:
    request = DecisionRequest(world_id=uuid.UUID(int=0), citizen_id=0, observed_tick=5, state_version=5, role='gatherer', needs={'hunger':800}, allowed_actions=['eat','gather','rest'])
    cases = [('Legal eat', {'action':'eat'}, True), ('Legal gather', {'action':'gather','resource':'food','quantity':4}, True), ('Malformed JSON', '{bad', False), ('Illegal action', {'action':'destroy'}, False), ('Action outside allowed set', {'action':'explore'}, False), ('Quantity above bound', {'action':'gather','quantity':99}, False), ('Negative quantity', {'action':'gather','quantity':-1}, False), ('Invalid resource', {'action':'gather','resource':'gold'}, False), ('Oversized rationale', {'action':'rest','reason_summary':'x'*161}, False), ('Missing action', {}, False), ('Non-object response', ['eat'], False)]
    results = []
    for name, payload, expected in cases:
        raw = payload if isinstance(payload,str) else json.dumps(payload)
        started = perf_counter(); actual = parse_response(raw,request) is not None; ms=(perf_counter()-started)*1000
        results.append({'name':name,'expected':expected,'accepted':actual,'passed':actual==expected,'latency_ms':round(ms,4)})
    return {'cases':results,'passed':sum(r['passed'] for r in results),'total':len(results),'unsafe_acceptances':sum(r['accepted'] and not r['expected'] for r in results),'p95_ms':percentile([r['latency_ms'] for r in results])}


@router.get('/worlds/{world_id}/experiments/retrieval')
async def retrieval_evaluation(world_id: uuid.UUID, request: Request, limit: int = 5) -> dict:
    if not 1 <= limit <= 10:
        raise HTTPException(422, 'limit must be between 1 and 10')
    # Automatically labelled cases are derived from known memory templates. This
    # measures a concrete retrieval task and is explicitly distinguished from human relevance labels.
    templates = [('sold','sold'),('bought','bought'),('failed','failed'),('trusted trade partner','trusted trade partner'),('repaired','repaired'),('AI advisor','AI advisor')]
    embedder = build_embedder()
    async with request.app.state.sessionmaker() as session:
        rows = (await session.execute(select(Memory).where(Memory.world_id==world_id).order_by(Memory.tick.desc()).limit(1500))).scalars().all()
        by_citizen: dict[int,list[Memory]] = {}
        for row in rows: by_citizen.setdefault(row.citizen_id,[]).append(row)
        cases = []
        used_citizens = set()
        # Choose diverse query classes before reusing one, then score over the
        # actual complete citizen corpus (the same scope as production recall).
        candidates = []
        for term, query in templates:
            for citizen_id, recent in by_citizen.items():
                matches = sum(term.lower() in m.text.lower() for m in recent)
                if 0 < matches < len(recent) and len(recent) >= 3 and citizen_id not in used_citizens:
                    candidates.append((citizen_id, term, query))
                    used_citizens.add(citizen_id)
                    break
        if len(candidates) < limit:
            for citizen_id, recent in by_citizen.items():
                if citizen_id in used_citizens or len(recent) < 3:
                    continue
                for term, query in templates:
                    matches = sum(term.lower() in m.text.lower() for m in recent)
                    if 0 < matches < len(recent):
                        candidates.append((citizen_id, term, query))
                        break
        for citizen_id, term, query in candidates[:limit]:
            corpus = (await session.execute(select(Memory).where(Memory.world_id == world_id, Memory.citizen_id == citizen_id).order_by(Memory.tick.desc(), Memory.id))).scalars().all()
            relevant = {m.id for m in corpus if term.lower() in m.text.lower()}
            if not relevant:
                continue
            start = perf_counter()
            actual = await retrieve(session, world_id, citizen_id, query, embedder, k=5)
            latency = (perf_counter() - start) * 1000
            def score(ranks: list[Memory]) -> dict:
                hits = [i+1 for i, m in enumerate(ranks[:5]) if m.id in relevant]
                return {'recall_at_5': round(len(hits)/len(relevant),4), 'precision_at_5': round(len(hits)/5,4), 'mrr': round(1/hits[0],4) if hits else 0.0}
            cases.append({'citizen_id': citizen_id, 'query': query, 'relevant': len(relevant), 'corpus_size': len(corpus), 'retrieval': score(actual), 'recency': score(corpus[:5]), 'latency_ms': round(latency,2)})
    return {'cases':cases,'semantic_available':embedder.available(),'label_method':'Automatic template labels over the full memory corpus of each selected citizen; cases sampled from recent records','p95_ms':percentile([c['latency_ms'] for c in cases])}



@router.post('/worlds/{world_id}/experiments/model-probe')
async def model_probe(world_id: uuid.UUID, request: Request, case: str = 'thirst', provider: str = 'gemini') -> dict:
    """One explicit provider evaluation, respecting existing routing and quota.

    Evaluations never enqueue simulation directives. The existing gateway records
    its attempt in the usage ledger and can decline when no slot is available.
    """
    from .ai.gateway import AIGateway, build_providers
    from .models import World
    cases = {
        'thirst': ({'hunger': 80, 'thirst': 950, 'energy': 800}, ['drink', 'eat', 'rest'], 'drink', 'Water is available; severe thirst is the dominant need.'),
        'hunger': ({'hunger': 950, 'thirst': 100, 'energy': 800}, ['eat', 'drink', 'rest'], 'eat', 'Food is available; severe hunger is the dominant need.'),
        'fatigue': ({'hunger': 60, 'thirst': 80, 'energy': 30}, ['rest', 'gather', 'explore'], 'rest', 'The citizen is exhausted and has no urgent hunger or thirst.'),
    }
    if provider not in ('gemini', 'groq_primary', 'groq_secondary'):
        raise HTTPException(422, 'Select a configured free-tier provider')
    if case not in cases:
        raise HTTPException(422, 'Unknown model evaluation case')
    needs, allowed, expected, evidence = cases[case]
    async with request.app.state.sessionmaker() as session:
        world = await session.get(World, world_id)
        if world is None:
            raise HTTPException(404, 'World not found')
        decision = DecisionRequest(world_id=world_id, citizen_id=0, observed_tick=world.tick, state_version=world.version, role='gatherer', needs=needs, allowed_actions=allowed, evidence=[evidence], category='evaluation')
        started = perf_counter()
        result = await AIGateway(session, build_providers()).propose(decision, world_id, provider_order=[provider])
        elapsed = (perf_counter()-started)*1000
        await session.commit()
    if result is None:
        return {'case':case, 'expected':expected, 'accepted':False, 'matched':None, 'actual':None, 'provider':None, 'latency_ms':round(elapsed,2), 'reason':'No validated provider response. The quota slot or provider may be unavailable, or its response may have failed validation.'}
    response, provider = result
    return {'case':case, 'expected':expected, 'accepted':True, 'matched':response.action==expected, 'actual':response.action, 'provider':provider, 'latency_ms':round(elapsed,2), 'reason':response.reason_summary}
