"""Synapse World domain layer: pure, deterministic simulation rules.

This package has no third-party dependencies and performs no I/O, so it can
be unit-tested in isolation and replayed anywhere.
"""

from .commands import Command, CommandRejected
from .engine import Engine
from .events import Event
from .model import Action, Resource, Role, Terrain, WorldState
from .policy import Planner, RandomPolicy
from .scenarios import PRESETS, ScenarioConfig, ScheduledCommand
from .serialize import from_dict, state_hash, to_dict
from .worldgen import generate_world

__all__ = [
    "Action",
    "Command",
    "CommandRejected",
    "Engine",
    "Event",
    "PRESETS",
    "Planner",
    "RandomPolicy",
    "Resource",
    "Role",
    "ScenarioConfig",
    "ScheduledCommand",
    "Terrain",
    "WorldState",
    "from_dict",
    "generate_world",
    "state_hash",
    "to_dict",
]
__version__ = "0.1.0"
