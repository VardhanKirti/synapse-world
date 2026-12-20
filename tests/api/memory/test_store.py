import hashlib
import uuid

from synapse_domain.events import Event

from synapse_api.memory.embedder import EMBEDDING_DIM, Embedder
from synapse_api.memory.store import embed_pending, generate_memories, retrieve


class HashEmbedder(Embedder):
    """Test-only deterministic embedder (feature hashing). Never shipped as
    a production path — ``LocalEmbedder`` is the only real implementation,
    per the guide's specific model choice."""

    def available(self) -> bool:
        return True

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * EMBEDDING_DIM
            for word in text.lower().split():
                h = int(hashlib.sha256(word.encode()).hexdigest(), 16)
                vec[h % EMBEDDING_DIM] += 1.0
            norm = sum(v * v for v in vec) ** 0.5 or 1.0
            out.append([v / norm for v in vec])
        return out


def _event(seq, tick, kind, **payload):
    return Event(seq=seq, tick=tick, kind=kind, payload=payload)


def test_generate_memories_renders_known_templates():
    events = [
        _event(1, 5, "citizen_died", citizen_id=2, cause="starvation"),
        _event(2, 6, "plan_failed", citizen_id=2, action="gather", purpose="secure_food", consecutive=3),
        _event(3, 7, "gathered", citizen_id=2, resource="food", amount=4),  # not in TEMPLATES, skipped
    ]
    memories = generate_memories(uuid.uuid4(), events)
    assert len(memories) == 2
    assert "starvation" in memories[0].text
    assert memories[0].importance == 1000
    assert "gather" in memories[1].text


def test_generate_memories_skips_events_without_citizen_id():
    events = [_event(1, 1, "regeneration_changed", resource="water", before=2, after=4)]
    assert generate_memories(uuid.uuid4(), events) == []


async def test_embed_pending_fills_only_missing_vectors(sessionmaker):
    world_id = uuid.uuid4()
    memories = generate_memories(world_id, [
        _event(1, 1, "citizen_died", citizen_id=0, cause="thirst"),
        _event(2, 2, "citizen_died", citizen_id=1, cause="thirst"),
    ])
    async with sessionmaker() as session:
        for m in memories:
            session.add(m)
        await session.commit()

        embedder = HashEmbedder()
        filled = await embed_pending(session, embedder)
        await session.commit()
    assert filled == 2

    async with sessionmaker() as session:
        again = await embed_pending(session, embedder)
    assert again == 0  # nothing left to embed


async def test_retrieve_ranks_lexical_match_first(sessionmaker):
    world_id = uuid.uuid4()
    memories = generate_memories(world_id, [
        _event(1, 1, "sold", citizen_id=0, resource="food", quantity=3, settlement_id=0, credits=15),
        _event(2, 2, "repaired", citizen_id=0, settlement_id=0, before=800, after=900),
    ])
    async with sessionmaker() as session:
        for m in memories:
            session.add(m)
        await session.commit()

        embedder = HashEmbedder()
        await embed_pending(session, embedder)
        await session.commit()

        results = await retrieve(session, world_id, 0, "sold food", embedder, k=5)
    assert len(results) >= 1
    assert "sold" in results[0].text


async def test_retrieve_falls_back_to_importance_when_nothing_matches(sessionmaker):
    world_id = uuid.uuid4()
    memories = generate_memories(world_id, [
        _event(1, 1, "citizen_died", citizen_id=0, cause="starvation"),
        _event(2, 2, "repaired", citizen_id=0, settlement_id=0, before=100, after=200),
    ])
    async with sessionmaker() as session:
        for m in memories:
            session.add(m)
        await session.commit()

        embedder = HashEmbedder()
        results = await retrieve(session, world_id, 0, "zzz nonmatching query zzz", embedder, k=5)
    assert len(results) == 2
    assert results[0].importance >= results[1].importance  # most important first


async def test_retrieve_is_scoped_to_one_citizen(sessionmaker):
    world_id = uuid.uuid4()
    memories = generate_memories(world_id, [
        _event(1, 1, "citizen_died", citizen_id=0, cause="starvation"),
        _event(2, 2, "citizen_died", citizen_id=1, cause="thirst"),
    ])
    async with sessionmaker() as session:
        for m in memories:
            session.add(m)
        await session.commit()

        embedder = HashEmbedder()
        results = await retrieve(session, world_id, 0, "died", embedder, k=5)
    assert all(r.citizen_id == 0 for r in results)
