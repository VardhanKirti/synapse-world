# Synapse World — Master Implementation Prompt

## 1. Role and objective

Act as a senior full-stack engineer, AI/ML engineer, system architect and UI/UX designer. Build **Synapse World**, an interactive AI civilization simulator and multi-agent experimentation platform, following the attached engineering guide.

This must be a production-quality, capstone-level project demonstrating advanced AI engineering, system design, software architecture and interactive visualization. Do not simplify it into a generic AI wrapper or basic college project.

## 2. Implementation strategy

- Read the complete attached document before writing code. Treat it as the primary source of truth.
- Inspect the existing repository, dependencies and environment before making changes.
- Divide development into manageable phases with clear dependencies, deliverables and acceptance criteria.
- Maintain `ROADMAP.md`, `PROGRESS.md` and `ARCHITECTURE.md` throughout development.
- Implement complete, functional features incrementally. Test each phase before proceeding.
- Resolve minor technical decisions independently. Request clarification only for significant architectural conflicts or missing requirements.
- Do not silently skip, downgrade or replace planned features.

## 3. Architecture and engineering standards

Follow modular, maintainable and scalable architecture using SOLID principles, separation of concerns, dependency injection and clearly defined interfaces where appropriate.

Use the technologies specified in the engineering guide, primarily:

- **Frontend:** React, TypeScript, PixiJS, Cytoscape.js and Apache ECharts.
- **Backend:** Python, FastAPI, asynchronous processing and WebSockets.
- **Data:** PostgreSQL, pgvector and local embedding models.
- **Infrastructure:** Docker, open-source observability and automated testing tools.

Start with a modular monolith. Introduce additional services only when justified by actual architectural requirements.

Implement concurrency, caching, event-driven processing, persistent state, error recovery, input validation, structured logging, API documentation and graceful degradation.

Avoid unnecessary abstractions, premature optimization and overengineering.

## 4. Simulation and AI intelligence

Build a deterministic, event-driven simulation engine that operates independently of external AI services.

Clearly separate:

- World simulation and environmental mechanics.
- Citizen agents, personalities, goals and behavioural policies.
- Agent memory and relationship management.
- Strategic reasoning and social interactions.
- AI orchestration and model routing.
- Experimentation, evaluation and analytics.

Use deterministic logic for routine actions and LLMs for decisions that genuinely require contextual reasoning.

Implement structured AI outputs, semantic memory retrieval, context compression, decision validation, bounded agent autonomy and reproducible simulation replay.

Never allow an LLM to directly modify authoritative world state without validation.

## 5. AI inference and affordability

Use Groq, Gemini and Claude through a centralized, provider-independent inference gateway.

Follow this provisional daily budget:

| Model | Maximum calls/day |
|---|---:|
| Groq GPT-OSS 20B | 72 |
| Groq GPT-OSS 120B | 12 |
| Gemini Flash | 12 |
| Claude | 2 |
| Total | 98 |

Distribute inference opportunities evenly across 24 hours. Treat these allocations as configurable application ceilings, not guaranteed provider quotas.

Implement:

- Persistent request and token accounting.
- Per-provider and per-agent budgets.
- Rate limiting, inference queues and backpressure.
- Context limits, response caching and bounded retries.
- Priority-based scheduling and provider fallback.
- Circuit breakers and deterministic fallback behaviour.
- A configurable spending cap for paid APIs.

All requests, including retries, must respect the configured budget. Never hardcode API keys or expose them to the frontend.

The simulation must remain fully operational when every AI provider is unavailable or its quota is exhausted.

## 6. UI/UX and visual identity

Create a distinctive, professional civilization simulation interface, inspired by strategy games, scientific simulation tools and modern engineering dashboards.

The interactive world must be the central experience, not a chatbot or generic dashboard.

Provide intuitive onboarding, scenario presets, simulation controls, agent inspection, environmental interventions, relationship graphs, heatmaps, event timelines and experiment comparisons.

Ensure that:

- First-time users immediately understand what to do.
- Every control has a clear purpose and visible feedback.
- Complex information is revealed progressively.
- Graphs have meaningful labels, legends and interactive inspection.
- Loading, empty, error and disconnected states are handled properly.
- Animations communicate actual simulation activity.
- Accessibility, responsiveness and rendering performance are considered.

Avoid excessive gradients, glassmorphism, decorative cards, unnecessary animations, oversized headings and generic AI-generated dashboard aesthetics.

Use consistent typography, spacing, colour semantics and reusable design components.

## 7. Technical depth and benchmarking

Make engineering and AI performance measurable rather than relying on subjective claims.

Implement controlled experiments comparing:

- Rule-based agents against hybrid AI agents.
- Different memory retrieval strategies.
- Different models and reasoning policies.
- Optimized versus unoptimized inference.
- Different population sizes and environmental conditions.

Measure simulation throughput, decision latency, token consumption, API usage, memory retrieval quality, invalid decisions, resource consumption and agent outcomes.

Use seeded scenarios, versioned configurations and repeatable evaluation pipelines. Clearly distinguish recorded replay from live AI inference.

Do not fabricate benchmark results or claim performance improvements without measurement.

## 8. Testing, security and reliability

Write meaningful unit, integration, property-based and end-to-end tests.

Validate simulation invariants, concurrent operations, API contracts, persistence, WebSocket reconnection, budget enforcement and provider failures.

Protect secrets, validate external inputs, prevent unauthorized state mutations and ensure that AI-generated content cannot execute arbitrary commands.

Never suppress errors merely to make tests pass. Fix root causes rather than symptoms.

## 9. Development and learning workflow

For every implementation phase:

1. Explain the objective and architectural approach briefly.
2. Identify the files, dependencies and components involved.
3. Implement the feature completely.
4. Run relevant tests and resolve failures.
5. Verify the acceptance criteria.
6. Update project documentation and progress.
7. Explain important technical decisions, trade-offs and interview-relevant concepts.

Use official documentation and maintained open-source references. Verify dependency compatibility and avoid deprecated APIs.

Keep explanations concise, technically accurate and directly related to implementation.

## 10. Definition of done

The completed project must include:

- A functional, interactive civilization simulator.
- Budget-controlled multi-agent intelligence.
- Persistent memory and world state.
- Real-time visualization and experimentation.
- Reproducible benchmarks and evaluation results.
- Automated tests and observability.
- Local setup and deployment instructions.
- Architecture diagrams and comprehensive documentation.
- A professional GitHub README with demonstration instructions.

Prioritize correctness, usability, affordability and maintainability over feature quantity.

Do not present mock functionality, placeholder interfaces, fabricated data or incomplete integrations as finished features.

Begin by reviewing the attached engineering guide and existing repository. Produce a concise implementation roadmap, identify technical dependencies and risks, and then start the first development phase.
