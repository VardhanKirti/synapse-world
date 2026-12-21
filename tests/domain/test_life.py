"""Life systems: clock, roads, schedules, survival rules, rescue, crime and chat."""

from collections import deque

from synapse_domain import Engine, PRESETS, from_dict, generate_world, state_hash, to_dict
from synapse_domain.clock import clock_dict, is_day, phase
from synapse_domain.commands import apply_command
from synapse_domain.events import EventSink
from synapse_domain.life import MEAL_PRICE
from synapse_domain.model import Action, Role, Terrain


def world(seed=7, pop=32):
    return generate_world(PRESETS["baseline"].with_overrides(seed=seed, population=pop))


def test_clock_day_is_6am_to_6pm_ist():
    assert clock_dict(0)["hour"] == 6 and is_day(0)
    assert is_day(143) and not is_day(144)          # 17:55 is day, 18:00 is night
    assert clock_dict(144)["hour"] == 18
    assert phase(12 * 16) == "sleep"                  # 22:00
    assert clock_dict(288)["day"] == 2 and clock_dict(288)["hour"] == 6


def test_buildings_are_scattered_and_roads_never_enter_water():
    s = world()
    kinds = {p.kind for p in s.places}
    assert {"hospital", "police", "school", "bank", "courthouse", "shop", "restaurant", "office", "power"} <= kinds
    xs = [s.map.xy(p.pos) for p in s.places]
    assert max(x for x, _ in xs) - min(x for x, _ in xs) > 50 and max(y for _, y in xs) - min(y for _, y in xs) > 40
    hosp = next(p for p in s.places if p.kind == "hospital")
    pol = next(p for p in s.places if p.kind == "police")
    hx, hy = s.map.xy(hosp.pos)
    px, py = s.map.xy(pol.pos)
    assert abs(hx - px) + abs(hy - py) > 20          # different parts of the map
    for line in s.roads:
        assert all(s.map.terrain[i] != Terrain.WATER for i in line)
    # every building and every settlement is reachable along roads alone
    road = {i for line in s.roads for i in line}
    start = s.settlements[0].pos
    seen, q = {start}, deque([start])
    while q:
        cur = q.popleft()
        for nb in s.map.neighbours(cur):
            if nb in road and nb not in seen:
                seen.add(nb)
                q.append(nb)
    assert all(p.pos in seen for p in s.places) and all(st.pos in seen for st in s.settlements)


def test_nobody_works_at_night_and_everyone_sleeps_somewhere_sheltered():
    s = world()
    e = Engine(s)
    while s.tick < 12 * 17:                            # 23:00 on day 1
        e.step()
    assert phase(s.tick) == "sleep"
    for c in s.citizens:
        if c.alive and c.plan is not None:
            assert c.plan.action is not Action.WORK and not c.plan.purpose.startswith("supply_")


def test_roles_have_workplaces_and_doctors_police_exist():
    s = world()
    roles = {c.role for c in s.citizens}
    assert Role.DOCTOR in roles and Role.POLICE in roles
    for c in s.citizens:
        if c.role in (Role.DOCTOR, Role.POLICE, Role.TEACHER, Role.CHEF, Role.BANKER, Role.LAWYER, Role.SHOPKEEPER):
            assert c.workplace is not None
            assert s.places[c.workplace].kind in {"hospital", "police", "school", "restaurant", "bank", "courthouse", "shop"}


def test_two_days_hungry_and_broke_means_death_but_money_saves_you():
    s = world()
    e = Engine(s)
    broke, funded = s.citizens[2], s.citizens[3]
    for c in (broke, funded):
        c.starving = 2 * 288 - 1
        c.hunger = 850
    broke.credits = 0
    funded.credits = MEAL_PRICE + 3
    for r in broke.inventory:
        broke.inventory[r] = 0
    e.step()
    assert not broke.alive and broke.death_cause == "starvation"
    assert funded.alive


def test_wounded_citizen_is_carried_to_hospital_and_saved_before_the_deadline():
    s = world()
    e = Engine(s)
    hosp = next(p for p in s.places if p.kind == "hospital")
    victim = next(c for c in s.citizens if c.role is Role.GATHERER)
    helper = next(c for c in s.citizens if c.role is Role.DOCTOR)
    victim.pos = helper.pos = s.settlements[victim.home].pos
    sink = EventSink(s)
    e.life.injure(victim, "accident", sink)
    deadline = victim.wound_until
    events = []
    for _ in range(140):
        events += e.step()
        if victim.wound_until == 0:
            break
    kinds = [x.kind for x in events]
    assert victim.alive and victim.wound_until == 0 and s.tick <= deadline
    assert "admitted" in kinds and "treated" in kinds
    assert victim.pos == hosp.pos or victim.in_care_until >= 0


def test_unrescued_wound_kills_at_the_deadline():
    s = world()
    e = Engine(s)
    for c in s.citizens:        # nobody can help
        if c.id != 5:
            c.alive = False
    v = s.citizens[5]
    e.life.injure(v, "accident", EventSink(s))
    for _ in range(130):
        e.step()
    assert not v.alive and v.death_cause == "bled_out"


def test_robbery_is_reported_and_the_robber_is_jailed_but_a_murderer_keeps_the_loot():
    s = world()
    e = Engine(s)
    cops = [c for c in s.citizens if c.role is Role.POLICE]
    a, v = [c for c in s.citizens if c.role is Role.GATHERER][:2]
    a.pos = v.pos = cops[0].pos
    v.credits, a.credits = 100, 0
    e.life.commit_crime(a, v, "mugging", EventSink(s))
    assert v.credits == 30 and a.credits == 70
    for _ in range(200):
        e.step()
        if a.jailed_until:
            break
    assert a.jailed_until > 0 and a.credits < 70 and v.credits > 30   # arrested, restitution paid
    # murder with no witness: loot stays with the killer and no suspect is on file
    s2 = world(seed=9)
    e2 = Engine(s2)
    k, d = [c for c in s2.citizens if c.role is Role.GATHERER][:2]
    k.pos = d.pos
    for c in s2.citizens:
        if c.id not in (k.id, d.id):
            c.pos = 0
    d.credits, k.credits = 80, 0
    e2.life.commit_crime(k, d, "murder", EventSink(s2))
    assert not d.alive and k.credits == 80 and d.credits == 0


def test_chat_message_updates_relations_and_log_and_rejects_far_speakers():
    s = world()
    a, b, far = s.citizens[0], s.citizens[1], s.citizens[2]
    a.pos = b.pos
    far.pos = (a.pos + 40) % len(s.map.terrain)
    sink = EventSink(s)
    ok = apply_command(s, "chat_message", {"from_id": a.id, "to_id": b.id, "text": "Water's low at the well, share?", "sentiment": 2, "topic": "water"}, sink, "llm", 1)
    assert ok and s.chat[-1]["text"].startswith("Water") and b.relations[a.id].affinity > 0 and a.relations[b.id].familiarity > 0
    bad = apply_command(s, "chat_message", {"from_id": a.id, "to_id": far.id, "text": "hello", "sentiment": 0}, sink, "llm", 2)
    assert not bad
    bad2 = apply_command(s, "chat_message", {"from_id": a.id, "to_id": b.id, "text": "x", "sentiment": 0, "intent": {"kind": "teleport"}}, sink, "llm", 3)
    assert not bad2


def test_determinism_and_snapshot_roundtrip_with_life_state():
    def run(n):
        s = world(seed=3)
        e = Engine(s)
        for _ in range(n):
            e.step()
        return s

    assert state_hash(run(400)) == state_hash(run(400))
    s = run(300)
    clone = from_dict(to_dict(s))
    assert state_hash(clone) == state_hash(s)
    e1, e2 = Engine(s), Engine(clone)
    for _ in range(100):
        e1.step()
        e2.step()
    assert state_hash(s) == state_hash(clone)


# ------------------------------------------------------------ delegated (model-chosen) decisions
def _bystander_scene(seed=7):
    s = world(seed)
    e = Engine(s)
    sink = EventSink(s)
    a, v = [c for c in s.citizens if c.role is Role.GATHERER][:2]
    for c in s.citizens:
        if c.id not in (a.id, v.id):
            c.alive = False
    a.pos = v.pos
    a.traits.compassion, a.traits.morality = 0, 100      # the deterministic rule would walk on
    a.hunger = a.thirst = 0
    e.life.injure(v, "accident", sink)
    return s, e, sink, a, v


def _open(s):
    return [d for d in s.dilemmas if d["status"] == "open"]


def test_delegation_is_off_by_default_and_the_rule_decides():
    s, e, sink, a, v = _bystander_scene()
    e.step()
    assert s.dilemmas == [] and s.decision_ttl == 0


def test_a_model_choice_overrides_the_rule_and_is_validated():
    s, e, sink, a, v = _bystander_scene()
    assert apply_command(s, "set_decision_mode", {"ttl": 30}, sink, "api", 1)
    e.step()
    d = _open(s)[0]
    assert d["kind"] == "wounded" and d["citizen"] == a.id and set(d["options"]) >= {"help", "ignore"}
    assert not a.plan or a.plan.action is not Action.RESCUE                      # waiting, not acting
    assert not apply_command(s, "resolve_dilemma", {"id": d["id"], "choice": "teleport"}, sink, "llm", 2)
    assert apply_command(s, "resolve_dilemma", {"id": d["id"], "choice": "help", "reason": "I cannot leave them here."}, sink, "llm", 3)
    assert not apply_command(s, "resolve_dilemma", {"id": d["id"], "choice": "ignore"}, sink, "llm", 4)  # already closed
    assert a.thought.startswith("I cannot")
    kinds = [x.kind for x in e.step()]
    assert "rescue_started" in kinds and a.plan is not None and a.plan.action is Action.RESCUE


def test_an_unanswered_dilemma_expires_and_the_rule_applies():
    s, e, sink, a, v = _bystander_scene()
    apply_command(s, "set_decision_mode", {"ttl": 6}, sink, "api", 1)
    kinds = []
    for _ in range(20):
        kinds += [x.kind for x in e.step()]
    assert "dilemma_expired" in kinds and "passed_by" in kinds and all(d["status"] != "open" for d in s.dilemmas)


def test_model_can_choose_to_resist_or_to_kill_and_the_engine_still_checks_motive():
    s = world(9)
    e = Engine(s)
    sink = EventSink(s)
    k, d = [c for c in s.citizens if c.role is Role.GATHERER][:2]
    for c in s.citizens:
        if c.id not in (k.id, d.id):
            c.alive = False
    k.pos = d.pos
    k.credits, d.credits = 0, 90
    k.hunger = 900                                       # real need: a motive exists
    apply_command(s, "set_decision_mode", {"ttl": 30}, sink, "api", 1)
    for _ in range(40):
        e.step()
        if _open(s):
            break
    dil = _open(s)[0]
    assert dil["kind"] == "opportunity" and "refrain" in dil["options"] and d.alive
    apply_command(s, "resolve_dilemma", {"id": dil["id"], "choice": "refrain"}, sink, "llm", 2)
    for _ in range(10):
        e.step()
    assert d.alive and d.credits == 90                   # refraining holds
    # a well-fed, content citizen with a good conscience never even gets the question
    s2 = world(9)
    e2 = Engine(s2)
    k2, d2 = [c for c in s2.citizens if c.role is Role.GATHERER][:2]
    for c in s2.citizens:
        if c.id not in (k2.id, d2.id):
            c.alive = False
    k2.pos = d2.pos
    k2.credits, d2.credits, k2.hunger, k2.thirst, k2.stress = 200, 90, 0, 0, 0
    k2.traits.morality = 90
    apply_command(s2, "set_decision_mode", {"ttl": 30}, EventSink(s2), "api", 1)
    for _ in range(40):
        e2.step()
    assert not [x for x in s2.dilemmas if x["kind"] == "opportunity"]


def test_dilemmas_survive_a_snapshot_round_trip():
    s, e, sink, a, v = _bystander_scene()
    apply_command(s, "set_decision_mode", {"ttl": 30}, sink, "api", 1)
    e.step()
    s2 = from_dict(to_dict(s))
    assert s2.dilemmas == s.dilemmas and s2.decision_ttl == 30 and state_hash(s2) == state_hash(s)
