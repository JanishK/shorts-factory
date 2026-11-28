# Decision log

## D1. PostgreSQL as the job queue (no Redis in Phase 1)
At 3-5 videos/day the system runs a few hundred stage executions daily. `SELECT … FOR UPDATE SKIP LOCKED` gives safe multi-worker claiming, and keeping jobs next to domain data means one transaction covers "stage succeeded + script saved + next stage queued". Redis stays an option behind the same engine API if volume grows 100×.

## D2. Plain-Python orchestrator; LangGraph only inside agents if useful
The spec suggested LangGraph for orchestration. The top-level workflow here is a fixed, mostly linear pipeline that must be durable across restarts, visible in a dashboard, and retryable per stage. A small engine over database rows does that with less machinery and is fully unit-tested. Where an individual agent needs multi-step tool-using reasoning (e.g. research), it can use LangGraph or the Claude tool-use loop internally without affecting the rest.

## D3. Agents communicate only through the database
No direct agent-to-agent calls or shared memory. Gives traceability (every video → research → sources), crash safety and a dashboard that reflects reality.

## D4. Discovery and production are separate pipelines
Discovery outputs a ranked shortlist; production runs per approved idea. This puts the human approval of ideas in a natural place, and a bad trend scan never wastes rendering time.

## D5. Secrets in environment only
API keys and OAuth client secrets live in `.env`; the database and API never hold or return them. The dashboard shows set/not set. Entering keys through the UI was rejected: it would put secrets in the DB and in browser traffic for little benefit on a single-operator system.

## D6. Honest status over polished emptiness
Agents, integrations and charts show *not built*, *not configured*, *no data yet* instead of placeholder numbers. Stats are computed only from recorded executions.

## D7. Approval-first publishing
`auto_publish` defaults to false. Production runs pause at the gate before publishing. Matches the spec and the YouTube unaudited-upload restriction.

## D8. Status columns are strings
Avoids enum migrations each phase. Valid values are documented in models and enforced in code.

## D9. Default Claude model is `claude-opus-5-5`, with spend caps
Highest-quality current model for research and scripts. Per-agent model selection arrives in Phase 2 so cheaper models can be used for simpler tasks once quality is measured. Budget caps are enforced by the engine before any paid call.

## D10. Short default duration (8 s) with a longer-format escape hatch
Matches the spec's 5-10 s start, but the Scriptwriter flags topics that cannot be told honestly in that time rather than compressing them.
