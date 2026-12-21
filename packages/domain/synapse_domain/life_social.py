"""Life mechanics: social."""
from __future__ import annotations

from .events import EventSink
from .model import SCALE, Citizen, Relation
from .life_common import NEWS_MAX, manhattan, clamp

class SocialLife:
    def relation(self, a: Citizen, b_id: int) -> Relation:
        r = a.relations.get(b_id)
        if r is None:
            other = self.s.citizens[b_id]
            r = Relation(affinity=0, trust=clamp(100 + (other.reputation - 500) // 4), familiarity=0, last_tick=self.s.tick)
            a.relations[b_id] = r
            if len(a.relations) > 28:  # forget the least familiar acquaintance
                drop = min((k for k in a.relations if k != b_id), key=lambda k: (a.relations[k].familiarity, k))
                del a.relations[drop]
        return r

    def bump(self, a: Citizen, b: Citizen, aff: int = 0, trust: int = 0, fam: int = 0, mutual: bool = False) -> None:
        for x, y in ((a, b), (b, a)) if mutual else ((a, b),):
            r = self.relation(x, y.id)
            r.affinity = clamp(r.affinity + aff, -SCALE, SCALE)
            r.trust = clamp(r.trust + trust)
            r.familiarity = clamp(r.familiarity + fam)
            r.last_tick = self.s.tick

    def add_news(self, kind: str, pos: int, witnesses: list[Citizen], **facts) -> dict:
        s = self.s
        item = {"id": s.next_id, "tick": s.tick, "kind": kind, "pos": pos, **facts}
        s.next_id += 1
        for w in witnesses:
            self.hear(w, item)
        return item

    def hear(self, c: Citizen, item: dict) -> None:
        if any(n["id"] == item["id"] for n in c.news):
            return
        c.news.append(dict(item))
        if len(c.news) > NEWS_MAX:
            c.news.pop(0)

    def bystanders(self, pos: int, exclude: tuple[int, ...] = (), radius: int = 6, awake_only: bool = True) -> list[Citizen]:
        out = []
        for w in self.s.citizens:
            if not w.alive or w.id in exclude or w.carried_by is not None:
                continue
            if awake_only and self.asleep(w):
                continue
            if manhattan(self.s, w.pos, pos) <= radius:
                out.append(w)
        return out

    def social_tick(self, sink: EventSink) -> None:
        """People who share a place get to know each other; temperament decides whether they like it."""
        s, tick = self.s, self.s.tick
        if tick % 12:
            return
        live = [c for c in s.citizens if c.alive and c.jailed_until <= tick and not self.asleep(c) and c.wound_until == 0]
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if manhattan(s, a.pos, b.pos) > 2:
                    continue
                aff = (a.traits.sociability + b.traits.sociability - 100) // 25
                shared = 2 if s.society_version and a.ambition and a.ambition == b.ambition else 0
                self.bump(a, b, aff=aff + shared, trust=1 + shared, fam=4, mutual=True)

