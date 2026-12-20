from synapse_domain import Engine, PRESETS, generate_world
from synapse_domain.model import Resource, Role
from synapse_domain.policy import Planner
from synapse_domain.pathfinding import PathCache


def new_engine():
    return Engine(generate_world(PRESETS["baseline"].with_overrides(seed=11)))


def test_negotiation_candidate_offers_surplus_for_wood():
    engine = new_engine()
    s = engine.state
    mediator, needy = s.citizens[0], s.citizens[1]
    mediator.role = Role.MEDIATOR
    needy.home = mediator.home
    mediator.inventory[Resource.FOOD] = 6
    mediator.hunger = 0
    needy.inventory[Resource.FOOD] = 0
    needy.hunger = 500
    needy.inventory[Resource.WOOD] = 3

    planner = Planner(s, PathCache())
    candidate = planner.negotiation_candidate(mediator)

    assert candidate == {
        "from_id": mediator.id, "to_id": needy.id,
        "give_resource": "food", "give_qty": 2,
        "want_resource": "wood", "want_qty": 1,
        "expires_in": 10,
    }


def test_negotiation_candidate_falls_back_to_staple_when_no_wood():
    engine = new_engine()
    s = engine.state
    mediator, needy = s.citizens[0], s.citizens[1]
    mediator.role = Role.MEDIATOR
    needy.home = mediator.home
    mediator.inventory[Resource.FOOD] = 6
    mediator.hunger = 0
    needy.inventory[Resource.FOOD] = 0
    needy.hunger = 500
    needy.inventory[Resource.WOOD] = 0
    needy.inventory[Resource.WATER] = 2

    planner = Planner(s, PathCache())
    candidate = planner.negotiation_candidate(mediator)

    assert candidate is not None
    assert candidate["want_resource"] == "water"
    assert candidate["want_qty"] == 1


def test_negotiation_candidate_none_when_mediator_has_no_spare():
    engine = new_engine()
    s = engine.state
    mediator, needy = s.citizens[0], s.citizens[1]
    mediator.role = Role.MEDIATOR
    needy.home = mediator.home
    mediator.inventory[Resource.FOOD] = 1  # below spare threshold
    needy.inventory[Resource.FOOD] = 0
    needy.hunger = 500

    planner = Planner(s, PathCache())
    assert planner.negotiation_candidate(mediator) is None


def test_negotiation_candidate_none_when_no_one_in_settlement_needs_it():
    engine = new_engine()
    s = engine.state
    mediator = s.citizens[0]
    mediator.role = Role.MEDIATOR
    mediator.inventory[Resource.FOOD] = 6
    mediator.hunger = 0
    for other in s.citizens:
        if other.id != mediator.id:
            other.home = mediator.home
            other.inventory[Resource.FOOD] = 5  # nobody is short

    planner = Planner(s, PathCache())
    assert planner.negotiation_candidate(mediator) is None


def test_offer_response_accepts_when_needed_and_affordable():
    engine = new_engine()
    s = engine.state
    from synapse_domain.model import Offer

    c = s.citizens[0]
    c.inventory[Resource.FOOD] = 0
    c.hunger = 500
    c.inventory[Resource.WOOD] = 3
    c.pending_offer = Offer(
        from_id=1, to_id=c.id, give=Resource.FOOD, give_qty=2,
        want=Resource.WOOD, want_qty=1, counter_count=0, expires_tick=s.tick + 10,
    )
    planner = Planner(s, PathCache())
    assert planner.offer_response(c) == "accept"


def test_offer_response_rejects_when_not_needed():
    engine = new_engine()
    s = engine.state
    from synapse_domain.model import Offer

    c = s.citizens[0]
    c.inventory[Resource.FOOD] = 5  # already has plenty, doesn't need more
    c.hunger = 0
    c.inventory[Resource.WOOD] = 3
    c.pending_offer = Offer(
        from_id=1, to_id=c.id, give=Resource.FOOD, give_qty=2,
        want=Resource.WOOD, want_qty=1, counter_count=0, expires_tick=s.tick + 10,
    )
    planner = Planner(s, PathCache())
    assert planner.offer_response(c) == "reject"


def test_offer_response_rejects_when_cannot_spare_what_is_asked():
    engine = new_engine()
    s = engine.state
    from synapse_domain.model import Offer

    c = s.citizens[0]
    c.inventory[Resource.FOOD] = 0
    c.hunger = 500
    c.inventory[Resource.WOOD] = 0  # can't pay the ask
    c.pending_offer = Offer(
        from_id=1, to_id=c.id, give=Resource.FOOD, give_qty=2,
        want=Resource.WOOD, want_qty=1, counter_count=0, expires_tick=s.tick + 10,
    )
    planner = Planner(s, PathCache())
    assert planner.offer_response(c) == "reject"


def test_mediator_autonomously_trades_with_needy_settlement_mate_over_ticks():
    engine = new_engine()
    s = engine.state
    mediator, needy = s.citizens[0], s.citizens[1]
    mediator.role = Role.MEDIATOR
    needy.home = mediator.home
    needy.pos = mediator.pos
    mediator.inventory[Resource.FOOD] = 6
    mediator.hunger = 0
    needy.inventory[Resource.FOOD] = 0
    needy.hunger = 500
    needy.inventory[Resource.WOOD] = 3

    events = []
    for _ in range(5):
        events.extend(engine.step())

    kinds = [e.kind for e in events]
    assert "trade_offered" in kinds
    assert "trade_accepted" in kinds
    # The needy citizen actually received and used the food, not just a
    # logged event: either it's still held, or hunger dropped from eating it.
    assert needy.inventory[Resource.FOOD] >= 1 or needy.hunger < 500
    assert mediator.inventory[Resource.WOOD] >= 1
