"""Civilian conversations (free-will dialogue) - the "talk" half of the AI layer.

How it fits the architecture
  * The deterministic engine never calls a model. This module runs on the API side, once per tick, and only
    *schedules* work in the background, exactly like ``DeliberationOrchestrator``.
  * It picks pairs of citizens who are standing near each other, builds a compact first-person briefing for each
    (needs, money, relationship history, things they have seen or heard, time and place) and asks one provider
    for several conversations in a single batched call, so a handful of requests per minute keeps the whole
    town talking and stays inside the budget in ``config.py`` (``chat_slot_seconds`` / ``chat_daily_cap``).
  * The model writes the words. Nothing it says is a command. Every line is turned into a ``chat_message`` command
    that the engine validates (distance, length, sentiment range, legal intent kinds) and replays from the command
    log, so conversations are deterministic to replay and an invalid reply can only be ignored.
  * What a conversation *does* is structured: sentiment moves the relationship, gossip spreads what the speaker
    knows, and an optional ``intent`` (approach, visit, help, ignore, loot, steal, mug, murder) is stored as a
    proposal. The engine still checks motive, distance and opportunity before acting on it (see life.py), so a
    model cannot conjure a crime out of nothing and a conscience-free citizen still needs a real reason.
  * Free thinking: each speaker may also return a one-line inner thought, shown in their dossier.
  * When no provider has budget (or no key is configured) a small local fallback writes short state-grounded lines
    and flags them ``source: "fallback"``; the UI labels them so they are never mistaken for model output.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from synapse_domain import WorldState
from synapse_domain.clock import clock_dict, phase
from synapse_domain.model import Citizen

from .. import repo
from ..config import settings
from .contract import PERSONA_PREAMBLE
from .gateway import AIGateway
from .providers.base import Provider

logger = logging.getLogger("synapse.ai.dialogue")

TALK_RADIUS = 3
MIN_GAP_TICKS = 30           # a pair (and each person) rests this long between conversations
LINE_DELAY_SECONDS = 1.2     # lines are delivered one by one so the chat reads like a conversation
INTENT_KINDS = ("approach", "visit", "help", "ignore", "loot", "steal", "mug", "murder")

SYSTEM = PERSONA_PREAMBLE + (
    "You write short, natural, spoken exchanges between pairs of townspeople who are standing near each other. "
    "Reply with exactly one JSON object: "
    '{"exchanges":[{"pair":<index>,"lines":[{"from":<citizen id>,"text":"<what they say>"}],'
    '"sentiment":<-2..2, how the talk left them feeling about each other>,"topic":"<2-3 words>",'
    '"thoughts":{"<citizen id>":"<one private thought, first person, under 140 chars>"},'
    '"intents":{"<citizen id>":{"kind":"approach|visit|help|ignore|loot|steal|mug|murder","target":<id or null>,"place":<place id or null>}}}]}. '
    "Rules: 2 to 4 lines per pair, speakers alternate, each line under 150 characters, spoken in that person's own "
    "voice (a teacher, a banker and a labourer do not talk alike) and grounded in the briefing: their feelings about "
    "food, water, cold, money, stress, health, what they know or heard, the time of day, the place and their history "
    "with the other person. Turn numbers into feelings, never quote them, and never mention a simulation, game, AI, "
    "scores or JSON. People may ask for help, trade, gossip, warn, plan, comfort, flirt, argue, apologise, bargain, "
    "boast, confess or threaten. Desperate, bitter or greedy people may talk about taking what others have; kind "
    "people notice the hurt and offer help. Intents are optional and only when the talk truly leads there; "
    "help/ignore/loot refer to a wounded person nearby, steal/mug/murder need real motive and carry consequences "
    "(witnesses, police, reputation). Omit anything you have no reason to include."
)


# ------------------------------------------------------------------ selection
def _eligible(state: WorldState, c: Citizen) -> bool:
    t = state.tick
    if not c.alive or c.wound_until or c.carried_by is not None or c.jailed_until > t or c.in_care_until > t:
        return False
    if c.plan is not None and c.plan.purpose == "sleep":
        return False
    return t - c.last_chat >= MIN_GAP_TICKS


def _dist(state: WorldState, a: int, b: int) -> int:
    w = state.map.width
    return abs(a % w - b % w) + abs(a // w - b // w)


def select_pairs(state: WorldState, limit: int) -> list[tuple[Citizen, Citizen]]:
    """Deterministic, priority-ordered, citizen-disjoint pairs of people who are close enough to talk."""
    pool = [c for c in state.citizens if _eligible(state, c)]
    hurt = [c for c in state.citizens if c.alive and c.wound_until]
    social = phase(state.tick) in ("evening", "lunch", "commute", "wake")
    scored: list[tuple[int, int, int]] = []
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if _dist(state, a.pos, b.pos) > TALK_RADIUS:
                continue
            ra = a.relations.get(b.id)
            score = (ra.familiarity // 20 + abs(ra.affinity) // 40) if ra else 0
            score += 30 if max(a.hunger, a.thirst, b.hunger, b.thirst) >= 600 else 0
            score += 15 if max(a.stress, b.stress) >= 600 else 0
            score += 50 if any(_dist(state, h.pos, a.pos) <= 8 for h in hurt) else 0
            score += 20 if (a.news and not b.news) or (b.news and not a.news) else 0
            score += 15 if social else 5
            score += 25 if a.wanted or b.wanted else 0
            score += hash((state.tick // 12, a.id, b.id)) % 10
            scored.append((-score, a.id, b.id))
    scored.sort()
    used: set[int] = set()
    out: list[tuple[Citizen, Citizen]] = []
    for _, ai, bi in scored:
        if ai in used or bi in used:
            continue
        used.update((ai, bi))
        out.append((state.citizens[ai], state.citizens[bi]))
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------ briefing
def where(state: WorldState, pos: int) -> str:
    spots = [(p.name, p.pos) for p in state.places] + [(s.name, s.pos) for s in state.settlements]
    name, _ = min(spots, key=lambda x: _dist(state, pos, x[1]))
    near = _dist(state, pos, min(spots, key=lambda x: _dist(state, pos, x[1]))[1])
    return f"at {name}" if near <= 3 else f"near {name}"


def describe_news(state: WorldState, n: dict) -> str:
    def nm(i):
        return state.citizens[i].name if isinstance(i, int) and 0 <= i < len(state.citizens) else "someone"

    ago = max(0, state.tick - n["tick"]) * 5
    when = f"{ago} minutes ago" if ago < 120 else f"{ago // 60} hours ago"
    at = where(state, n["pos"])
    k = n["kind"]
    if k == "injured":
        return f"{nm(n.get('who'))} was badly hurt ({n.get('how')}) {at}, {when}"
    if k == "crime":
        return f"{nm(n.get('who'))} committed {n.get('crime')} against {nm(n.get('victim'))} {at}, {when}"
    if k == "death":
        return f"{nm(n.get('who'))} died ({n.get('cause')}) {at}, {when}"
    if k == "rescue":
        return f"{nm(n.get('helper'))} carried {nm(n.get('who'))} to the hospital, {when}"
    if k == "arrest":
        return f"{nm(n.get('who'))} was arrested by {nm(n.get('officer'))}, {when}"
    return f"something happened {at}, {when}"


def _pct(v: int) -> int:
    return round(v / 10)


def card(state: WorldState, c: Citizen, other: Citizen) -> dict:
    rel = c.relations.get(other.id)
    log = [m for m in state.chat if {m["from"], m["to"]} == {c.id, other.id}][-3:]
    t = c.traits
    return {
        "id": c.id, "name": c.name, "role": c.role.value, "gender": "woman" if c.gender == "f" else "man",
        "temperament": {"diligence": t.diligence, "caution": t.caution, "sociability": t.sociability, "thrift": t.thrift,
                        "conscience": t.morality, "compassion": t.compassion, "aggression": t.aggression},
        "feels": {"hunger": _pct(c.hunger), "thirst": _pct(c.thirst), "tiredness": _pct(1000 - c.energy), "cold": _pct(max(0, 500 - c.heat) * 2),
                  "stress": _pct(c.stress), "health": _pct(c.health)},
        "money": c.credits, "debt": c.debt, "standing_in_town": _pct(c.reputation),
        "doing": (c.plan.purpose if c.plan else "nothing in particular").replace("_", " "),
        "is_wanted_by_police": c.wanted,
        "knows": [describe_news(state, n) for n in c.news[-3:]],
        "toward_the_other": {"affection": (rel.affinity // 10) if rel else 0, "trust": _pct(rel.trust) if rel else 10,
                             "familiarity": _pct(rel.familiarity) if rel else 0},
        "last_said_between_you": [f'{state.citizens[m["from"]].name}: {m["text"]}' for m in log],
        "last_private_thought": c.thought,
    }


def briefing(state: WorldState, pairs: list[tuple[Citizen, Citizen]]) -> dict:
    hurt = [c for c in state.citizens if c.alive and c.wound_until]
    return {
        "time": clock_dict(state.tick),
        "places": [{"id": p.id, "kind": p.kind, "name": p.name} for p in state.places],
        "pairs": [
            {"pair": i, "setting": where(state, a.pos),
             "hurt_people_close_by": [h.name for h in hurt if _dist(state, h.pos, a.pos) <= 8],
             "a": card(state, a, b), "b": card(state, b, a)}
            for i, (a, b) in enumerate(pairs)
        ],
    }


# -------------------------------------------------------------------- output
def parse_exchanges(raw: str, pairs: list[tuple[Citizen, Citizen]], n_citizens: int, n_places: int) -> list[dict]:
    """Validate the model's JSON into [{pair, lines, sentiment, topic, thoughts, intents}]. Anything malformed is
    dropped; nothing is repaired."""
    try:
        data = json.loads(raw)
        exchanges = data["exchanges"]
    except (TypeError, ValueError, KeyError):
        return []
    out = []
    for ex in exchanges if isinstance(exchanges, list) else []:
        try:
            idx = int(ex["pair"])
            a, b = pairs[idx]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        lines = []
        for ln in ex.get("lines", [])[:5]:
            try:
                who, text = int(ln["from"]), str(ln["text"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            if who in (a.id, b.id) and 1 <= len(text) <= 280:
                lines.append((who, text[:200]))
        if len(lines) < 1:
            continue
        try:
            sentiment = max(-2, min(2, int(ex.get("sentiment", 0))))
        except (TypeError, ValueError):
            sentiment = 0
        intents = {}
        for k, v in (ex.get("intents") or {}).items() if isinstance(ex.get("intents"), dict) else []:
            try:
                who = int(k)
                kind = v.get("kind")
            except (TypeError, ValueError, AttributeError):
                continue
            if who not in (a.id, b.id) or kind not in INTENT_KINDS:
                continue
            it: dict = {"kind": kind}
            if kind == "visit":
                pl = v.get("place")
                if not isinstance(pl, int) or not 0 <= pl < n_places:
                    continue
                it["place"] = pl
            else:
                tg = v.get("target")
                if not isinstance(tg, int) or not 0 <= tg < n_citizens or tg == who:
                    continue
                it["target"] = tg
            intents[who] = it
        thoughts = {}
        for k, v in (ex.get("thoughts") or {}).items() if isinstance(ex.get("thoughts"), dict) else []:
            try:
                who = int(k)
            except (TypeError, ValueError):
                continue
            if who in (a.id, b.id) and isinstance(v, str) and v.strip():
                thoughts[who] = v.strip()[:160]
        out.append({"pair": idx, "a": a.id, "b": b.id, "lines": lines, "sentiment": sentiment,
                    "topic": str(ex.get("topic", ""))[:32], "thoughts": thoughts, "intents": intents})
    return out


def fallback_exchange(state: WorldState, a: Citizen, b: Citizen) -> dict:
    """Minimal state-grounded lines, used only when no provider can be reached. Flagged ``fallback`` in the log."""
    hurt = [h for h in state.citizens if h.alive and h.wound_until and _dist(state, h.pos, a.pos) <= 8]
    if hurt:
        l1, l2, topic, s = f"{hurt[0].name} is hurt over there, we should get them to the hospital!", "Yes, quickly, grab their other arm.", "emergency", 1
    elif max(a.thirst, b.thirst) >= 600:
        thirsty, other = (a, b) if a.thirst >= b.thirst else (b, a)
        l1, l2, topic, s = "I'm parched. Do you know where I can get water?", f"The town store has some, {thirsty.name}.", "water", 1
    elif max(a.hunger, b.hunger) >= 600:
        l1, l2, topic, s = "I haven't eaten properly all day.", "Come with me, I'll show you where food is cheapest.", "food", 1
    elif a.news:
        l1, l2, topic, s = f"Did you hear? {describe_news(state, a.news[-1])}.", "I hadn't heard that. We should be careful.", "news", 0
    else:
        l1, l2, topic, s = f"Good to see you, {b.name}. How is the work going?", "Steady enough. Yours?", "small talk", 1
    return {"pair": -1, "a": a.id, "b": b.id, "lines": [(a.id, l1), (b.id, l2)], "sentiment": s, "topic": topic,
            "thoughts": {}, "intents": {}}


# ---------------------------------------------------------------- orchestrator
class DialogueOrchestrator:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], provider_factory: Callable[[], dict[str, Provider]]) -> None:
        self._sessionmaker = sessionmaker
        self._provider_factory = provider_factory
        self._last_attempt = 0.0
        self._busy = False
        self.status: dict = {"enabled": settings.chat_enabled, "last_source": None, "last_provider": None,
                             "llm_exchanges": 0, "fallback_exchanges": 0, "last_error": None}

    def maybe_trigger(self, state: WorldState, world_id: uuid.UUID) -> list[asyncio.Task]:
        if not settings.chat_enabled or self._busy:
            return []
        now = time.monotonic()
        if now - self._last_attempt < settings.chat_slot_seconds + 2:
            return []
        pairs = select_pairs(state, settings.chat_max_pairs)
        if not pairs:
            return []
        self._last_attempt = now
        self._busy = True
        payload = json.dumps(briefing(state, pairs), ensure_ascii=False)
        tick = state.tick
        snapshot = [(a.id, b.id) for a, b in pairs]
        n_c, n_p = len(state.citizens), len(state.places)
        fallbacks = [fallback_exchange(state, a, b) for a, b in pairs] if settings.chat_fallback else []
        return [asyncio.create_task(self._run(world_id, tick, pairs, snapshot, payload, n_c, n_p, fallbacks),
                                    name=f"dialogue-{world_id}-{tick}")]

    async def _run(self, world_id, tick, pairs, snapshot, payload, n_c, n_p, fallbacks) -> None:  # noqa: ANN001
        try:
            exchanges: list[dict] = []
            source, provider = "llm", None
            async with self._sessionmaker() as session:
                gateway = AIGateway(session, self._provider_factory())
                result = await gateway.complete("dialogue", SYSTEM, payload, world_id, max_tokens=650)
                await session.commit()  # persists the budget ledger bookkeeping
            if result is not None:
                raw, provider = result
                exchanges = parse_exchanges(raw, pairs, n_c, n_p)
                if not exchanges:
                    self.status["last_error"] = "model reply had no usable exchanges"
            if not exchanges and fallbacks:
                source, provider, exchanges = "fallback", None, fallbacks[:2]
            if not exchanges:
                return
            self.status.update(last_source=source, last_provider=provider)
            self.status["llm_exchanges" if source == "llm" else "fallback_exchanges"] += len(exchanges)
            for ex_no, ex in enumerate(exchanges):
                last_by = {who: i for i, (who, _) in enumerate(ex["lines"])}
                for i, (who, text) in enumerate(ex["lines"]):
                    to = ex["b"] if who == ex["a"] else ex["a"]
                    params: dict = {"from_id": who, "to_id": to, "text": text, "topic": ex["topic"], "source": source,
                                    "exchange": tick * 10 + ex_no,
                                    "sentiment": ex["sentiment"] if i == len(ex["lines"]) - 1 else 0}
                    if last_by[who] == i:
                        if who in ex["intents"]:
                            params["intent"] = ex["intents"][who]
                        if who in ex["thoughts"]:
                            params["thought"] = ex["thoughts"][who]
                    async with self._sessionmaker() as session:
                        await repo.enqueue_command(session, world_id, "chat_message", params,
                                                   idempotency_key=f"chat:{world_id}:{tick}:{ex_no}:{i}")
                    await asyncio.sleep(LINE_DELAY_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a chat failure must never touch the world loop
            self.status["last_error"] = repr(exc)[:160]
            logger.exception("dialogue round failed for world %s", world_id)
        finally:
            self._busy = False
