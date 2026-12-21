"""Episodic memory generation and hybrid retrieval (guide §08).

Generation is deterministic templates over committed domain events — no
paid summarization loop. Retrieval combines lexical (Postgres full-text
`ts_rank`) and semantic (pgvector cosine distance) rankings via reciprocal
rank fusion, filtered to one world/citizen before ranking (guide: "Filter
by world and citizen visibility before ranking").
"""

from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from synapse_domain.events import Event

from ..models import Memory, TrustCounter
from .embedder import Embedder

# A pair is "trusted" once this many trades between them have been accepted
# (guide §08: "local summaries of stable facts, such as trusted partners").
TRUST_THRESHOLD = 2

# Only a deliberately small subset of event kinds become memories — frequent,
# low-signal events (every gather/eat/drink/move) would blow up both storage
# and retrieval noise for no benefit. Each entry maps a kind to
# (text_template, base_importance); payload fields fill the template.
TEMPLATES: dict[str, tuple[str, int]] = {
    "career_changed": ("became a {role}", 650),
    "business_opened": ("opened a business at place {place_id}", 800),
    "leader_elected": ("was elected leader of settlement {settlement_id}", 900),
    "public_relief": ("received {amount} public assistance credits", 500),
    "savings_goal_reached": ("achieved a savings milestone of {amount} credits", 650),
    "loan_granted": ("borrowed {amount} credits", 450),

    "citizen_died": ("citizen {citizen_id} died (cause: {cause})", 1000),
    "plan_failed": ("failed to {action} while trying to {purpose} ({consecutive} times in a row)", 300),
    "sold": ("sold {quantity} {resource} at settlement {settlement_id} for {credits} credits", 200),
    "bought": ("bought {quantity} {resource} at settlement {settlement_id} for {credits} credits", 200),
    "repaired": ("repaired settlement {settlement_id} storage ({before} -> {after} integrity)", 250),
    "directive_issued": ("was told by the AI advisor to {action}: \"{reason_summary}\"", 400),
}


def generate_memories(world_id: uuid.UUID, events: list[Event]) -> list[Memory]:
    """Pure function: committed events in, candidate Memory rows out (not
    yet persisted — caller adds them to a session)."""
    out: list[Memory] = []
    for ev in events:
        spec = TEMPLATES.get(ev.kind)
        if spec is None:
            continue
        payload = ev.payload
        citizen_id = payload.get("citizen_id")
        if citizen_id is None:
            continue
        template, base_importance = spec
        try:
            rendered = template.format(**payload)
        except KeyError:
            continue  # a payload missing an expected field is skipped, not guessed at
        importance = base_importance
        if ev.kind == "plan_failed":
            importance = min(900, base_importance + 50 * int(payload.get("consecutive", 1)))
        out.append(Memory(
            world_id=world_id, citizen_id=citizen_id, tick=ev.tick,
            text=rendered[:500], importance=importance,
            embedding=None, source_event_seq=ev.seq,
        ))
    return out


async def _bump_trust(session: AsyncSession, world_id: uuid.UUID, citizen_id: int, partner_id: int) -> int:
    stmt = (
        insert(TrustCounter)
        .values(world_id=world_id, citizen_id=citizen_id, partner_id=partner_id, successful_trades=1)
        .on_conflict_do_update(
            index_elements=[TrustCounter.world_id, TrustCounter.citizen_id, TrustCounter.partner_id],
            set_={"successful_trades": TrustCounter.successful_trades + 1},
        )
        .returning(TrustCounter.successful_trades)
    )
    return (await session.execute(stmt)).scalar_one()


async def generate_semantic_facts(session: AsyncSession, world_id: uuid.UUID, events: list[Event]) -> int:
    """Semantic memory tier (guide §08): "local summaries of stable facts,
    such as trusted partners", built with a deterministic template — never
    a paid summarization call. Each accepted trade bumps a persisted
    per-pair counter; once a pair crosses ``TRUST_THRESHOLD`` this upserts
    *one* standing fact per citizen (never a new row per trade), so the
    tier stays a small set of summaries rather than growing unbounded like
    the episodic tier. Returns how many facts were created or updated."""
    changed = 0
    for ev in events:
        if ev.kind != "trade_accepted":
            continue
        a, b = ev.payload.get("from_id"), ev.payload.get("to_id")
        if a is None or b is None:
            continue
        for citizen_id, partner_id in ((a, b), (b, a)):
            count = await _bump_trust(session, world_id, citizen_id, partner_id)
            if count < TRUST_THRESHOLD:
                continue
            rendered = f"citizen {partner_id} has become a trusted trade partner ({count} successful trades)"
            existing = (await session.execute(
                select(Memory).where(
                    Memory.world_id == world_id, Memory.citizen_id == citizen_id,
                    Memory.kind == "semantic", Memory.subject_id == partner_id,
                )
            )).scalar_one_or_none()
            if existing is None:
                session.add(Memory(
                    world_id=world_id, citizen_id=citizen_id, tick=ev.tick, text=rendered,
                    importance=600, embedding=None, source_event_seq=ev.seq,
                    kind="semantic", subject_id=partner_id,
                ))
            else:
                existing.text = rendered
                existing.tick = ev.tick
                existing.importance = min(900, 600 + 20 * (count - TRUST_THRESHOLD))
                existing.embedding = None  # wording changed; re-embed on the next pass
            changed += 1
    await session.flush()
    return changed


async def embed_pending(session: AsyncSession, embedder: Embedder, batch_size: int = 32) -> int:
    """Fill in ``embedding`` for rows that don't have one yet. Safe to call
    repeatedly (e.g. once per tick) — a no-op once everything is embedded,
    and a permanent no-op if no embedder is available (lexical search still
    works without it)."""
    if not embedder.available():
        return 0
    rows = (
        await session.execute(
            select(Memory).where(Memory.embedding.is_(None)).limit(batch_size)
        )
    ).scalars().all()
    if not rows:
        return 0
    vectors = embedder.embed_batch([r.text for r in rows])
    for row, vec in zip(rows, vectors):
        row.embedding = vec
    await session.flush()
    return len(rows)


async def retrieve(
    session: AsyncSession,
    world_id: uuid.UUID,
    citizen_id: int,
    query_text: str,
    embedder: Embedder,
    k: int = 5,
    candidate_pool: int = 20,
) -> list[Memory]:
    """Top-k memories for one citizen's current dilemma, by reciprocal rank
    fusion of lexical and (if available) semantic rankings, each weighted
    toward higher importance and more recent ticks as a tiebreak."""
    lexical_stmt = (
        select(Memory.id)
        .where(
            Memory.world_id == world_id, Memory.citizen_id == citizen_id,
            text("to_tsvector('english', text) @@ plainto_tsquery('english', :q)"),
        )
        .params(q=query_text)
        .order_by(text("ts_rank(to_tsvector('english', text), plainto_tsquery('english', :q)) DESC"))
        .limit(candidate_pool)
    )
    lexical_ids = list((await session.execute(lexical_stmt)).scalars())

    semantic_ids: list[uuid.UUID] = []
    if embedder.available() and query_text.strip():
        [query_vec] = embedder.embed_batch([query_text])
        semantic_stmt = (
            select(Memory.id)
            .where(Memory.world_id == world_id, Memory.citizen_id == citizen_id, Memory.embedding.is_not(None))
            .order_by(Memory.embedding.cosine_distance(query_vec))
            .limit(candidate_pool)
        )
        semantic_ids = list((await session.execute(semantic_stmt)).scalars())

    if not lexical_ids and not semantic_ids:
        # Nothing matched either ranking; fall back to the most important
        # recent memories so retrieval degrades gracefully rather than
        # returning nothing at all.
        fallback_stmt = (
            select(Memory)
            .where(Memory.world_id == world_id, Memory.citizen_id == citizen_id)
            .order_by(Memory.importance.desc(), Memory.tick.desc())
            .limit(k)
        )
        return list((await session.execute(fallback_stmt)).scalars())

    rrf: dict[uuid.UUID, float] = {}
    for rank, mid in enumerate(lexical_ids):
        rrf[mid] = rrf.get(mid, 0.0) + 1.0 / (60 + rank)
    for rank, mid in enumerate(semantic_ids):
        rrf[mid] = rrf.get(mid, 0.0) + 1.0 / (60 + rank)

    ordered_ids = sorted(rrf, key=lambda mid: -rrf[mid])[:k]
    if not ordered_ids:
        return []
    rows = (await session.execute(select(Memory).where(Memory.id.in_(ordered_ids)))).scalars().all()
    by_id = {r.id: r for r in rows}
    return [by_id[mid] for mid in ordered_ids if mid in by_id]


async def checkpoint_intelligence(session: AsyncSession, world_id: uuid.UUID) -> dict:
    """Capture memory and trade counters at the same transaction boundary as a snapshot."""
    memories = (await session.scalars(select(Memory).where(Memory.world_id == world_id))).all()
    counters = (await session.scalars(select(TrustCounter).where(TrustCounter.world_id == world_id))).all()
    return {
        "memories": [
            dict(citizen_id=m.citizen_id, tick=m.tick, text=m.text, importance=m.importance,
                 embedding=list(map(float, m.embedding)) if m.embedding is not None else None,
                 source_event_seq=m.source_event_seq, kind=m.kind, subject_id=m.subject_id)
            for m in memories
        ],
        "trust": [dict(citizen_id=c.citizen_id, partner_id=c.partner_id,
                       successful_trades=c.successful_trades) for c in counters],
    }


async def restore_checkpoint_intelligence(session: AsyncSession, world_id: uuid.UUID, intelligence: dict) -> None:
    for memory in intelligence.get("memories", []):
        session.add(Memory(world_id=world_id, **memory))
    for counter in intelligence.get("trust", []):
        session.add(TrustCounter(world_id=world_id, **counter))
