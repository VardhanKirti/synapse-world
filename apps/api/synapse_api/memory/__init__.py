"""Memory and retrieval (guide §08): episodic storage + hybrid search.

Only the episodic tier is implemented as its own storage: timestamped
observed events with importance, turned into text by deterministic
templates (never a paid summarization call). The "working" tier (current
needs, last few events) doesn't need separate storage — it's already live
on ``WorldState``/``DecisionRequest.needs`` by the time a decision is
requested. The "semantic" tier (stable summarized facts, e.g. trusted
trade partners) is not implemented yet — a later pass, not faked here.
"""
