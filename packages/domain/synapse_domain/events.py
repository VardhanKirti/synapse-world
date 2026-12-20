"""Domain events emitted by the engine. Payloads contain only JSON scalars."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Event:
    seq: int
    tick: int
    kind: str
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "tick": self.tick, "kind": self.kind, "payload": self.payload}


class EventSink:
    """Assigns gap-free sequence numbers from the world state."""

    def __init__(self, state) -> None:  # noqa: ANN001 - avoid import cycle
        self._state = state
        self.events: list[Event] = []

    def emit(self, kind: str, /, **payload: Any) -> Event:
        event = Event(self._state.next_seq, self._state.tick, kind, payload)
        self._state.next_seq += 1
        self.events.append(event)
        return event
