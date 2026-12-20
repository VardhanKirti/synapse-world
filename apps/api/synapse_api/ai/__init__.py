"""Phase 3 AI gateway: typed decision contract, budget, providers, orchestrator.

Model output is never executed directly. A provider's response is validated
against :mod:`synapse_api.ai.contract`, then (if legal) submitted as an
``ai_directive`` domain command, which the engine validates *again* before
the citizen's next decision realizes it (see ``synapse_domain.policy``).
"""
