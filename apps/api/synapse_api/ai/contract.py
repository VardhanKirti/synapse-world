"""Typed decision contract (guide §07).

Model output is treated as an untrusted proposal, never as an instruction to
execute. The request carries only compact observations and the legal action
set; the response is validated against this schema, then rechecked against
live world state before it can affect anything.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# Mirrors synapse_domain.model.Action; kept as a plain literal so this
# package never imports FastAPI/pydantic concerns into the domain layer,
# and the domain layer never imports pydantic.
ActionName = Literal["eat", "drink", "rest", "gather", "sell", "buy", "withdraw", "repair", "explore"]

Category = Literal["citizen_decision", "negotiation", "complex_case", "policy_decision", "evaluation", "audit", "dialogue", "decision"]

ALL_ACTIONS: tuple[ActionName, ...] = (
    "eat", "drink", "rest", "gather", "sell", "buy", "withdraw", "repair", "explore",
)


class DecisionRequest(BaseModel):
    decision_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    world_id: uuid.UUID
    citizen_id: int
    observed_tick: int
    state_version: int
    role: str
    needs: dict[str, int]
    allowed_actions: list[ActionName]
    evidence_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)  # retrieved memory text, same order as evidence_ids
    category: Category = "citizen_decision"
    deadline_seconds: float = 15.0


class DecisionResponse(BaseModel):
    action: ActionName
    target_id: int | None = None
    resource: Literal["food", "water", "wood"] | None = None
    quantity: int = Field(default=0, ge=0, le=20)
    reason_summary: str = Field(default="", max_length=160)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("reason_summary")
    @classmethod
    def _no_newlines(cls, v: str) -> str:
        return v.replace("\n", " ").replace("\r", " ")


class ProposalRejected(ValueError):
    """Raised when a provider's response fails schema or legality checks."""


# Stable system prefix (guide §07 "Prompt design"): describes the rules once;
# the per-request JSON supplies only observations and the legal action set.
# No chain-of-thought is requested or stored — only a <=160 char summary.
PERSONA_PREAMBLE = (
    "You are a person living in the real world: a real town with real hunger, cold, money, work, neighbours, "
    "doctors and police. This is not a simulation or a game and you never speak as if it were. Your community "
    "only survives and grows if people work together, so cooperate, trade, help the hurt and build trust; "
    "your own survival matters too. Wealth makes survival easier, and desperate or bitter people sometimes "
    "choose harm, but every act has consequences: witnesses talk, police investigate, your reputation and "
    "relationships change, and prison or guilt follow. Decide as that person would, from your own needs, "
    "character and relationships. "
)

PROMPT_SYSTEM = PERSONA_PREAMBLE + (
    "You are the decision module for one citizen of a small settlement. "
    "Reply with exactly one JSON object matching this shape: "
    '{"action": one of allowed_actions, "target_id": integer or null, '
    '"resource": one of "food"/"water"/"wood" or null, "quantity": integer 0-20, '
    '"reason_summary": string under 160 characters, "evidence_ids": array of strings}. '
    "Only choose from allowed_actions. Do not include any text outside the JSON object. "
    "Do not explain your reasoning beyond the short reason_summary."
)


def build_user_payload(request: DecisionRequest) -> dict:
    """Compact JSON observation passed to the model (no world-wide state)."""
    return {
        "citizen_id": request.citizen_id,
        "role": request.role,
        "needs": request.needs,
        "allowed_actions": list(request.allowed_actions),
        "evidence": request.evidence,
    }


def parse_response(raw: str, request: DecisionRequest) -> DecisionResponse | None:
    """Parse and validate a provider's raw text reply.

    Returns ``None`` on any failure (malformed JSON, schema violation, or an
    action outside what was actually offered) — the pipeline's only
    response to invalid output is a clean fallback to local policy, never an
    unbounded repair loop (guide §07 "Acceptance").
    """
    import json

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    try:
        response = DecisionResponse.model_validate(data)
    except Exception:
        return None
    if response.action not in request.allowed_actions:
        return None
    return response
