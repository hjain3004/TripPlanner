# Infrastructure and runtime boundaries

This page describes the implemented shape and the safe target seams. It is intentionally explicit
about disabled or planned pieces so a new model cannot mistake an adapter fixture for a live
provider.

## Request-time path

```text
Browser (Next.js + MSW by default)
        │  OpenAPI-shaped HTTP
        ▼
FastAPI API (`backend/api`)
        │
        ├── in-process job manager / bounded pipeline
        ├── `/plan/recompute` and `/plan/refresh-prose`
        └── `/places/search`
                │
                ▼
        Agents/orchestration
                │  typed values only
                ▼
        Deterministic kernel (`backend/core`)
```

The CP2 conversation path is a separate authenticated request-time flow:

```text
Browser `/plan/conversation` or `/profile`
        │  typed OpenAPI request + CSRF
        ▼
`/planning/preferences` and `/planning/sessions`
        │
        ├── SQLite user scoping, CAS versions, idempotent client events, audit events
        └── explicit confirmation → existing non-live planning job
```

Owned planning jobs (a confirmed brief, a saved-trip re-run) are rows in the accounts database: a finished job's
status and report survive a restart, and a job whose process died reads `failed` / `JOB_INTERRUPTED` and is never
resumed. Execution stays single-process (one thread per job); there is no distributed queue. Anonymous
`POST /plan` jobs remain process-local. See `reports/durable_planning_jobs.md`.

CP3's separate interview assistant uses `agents/interview_assistant.py` behind the authenticated
session adapter. Every semantic call is reserved in SQLite before dispatch; failed/interrupted
attempts retain their spent slot and identical client events reuse their request fingerprint.
Typed controls make no semantic call except the adaptive checkpoint after the eighth core answer.
The maximum is two calls: one adaptive review and at most one optional interpretation. Results
remain user-reviewed proposals; contradictions must be reviewed before explicit confirmation.
This role uses a separately configured model with no provider/schema retry. It is disabled unless
`TRIPWISE_INTERVIEW_LLM_ZERO_SPEND_CONFIRMED=1` and declared cost is zero; see
`backend/.env.example`. All automated CP3 acceptance uses scripted/replay clients.

CP4's post-plan interpreter follows the same guarded pattern with separate
`TRIPWISE_POST_PLAN_LLM_*` variables. It allows one semantic call with no tools, fallback model,
transport retry, or automatic repair. It remains disabled by default and is rejected by the
production sample-mode startup guard; all CP4 acceptance uses scripted/replay clients.

A trip uses sourced card facts, live prices when the live sources are on (`make dev-live`), and the configured LLM call
sites. Without live sources it has no prices; it never falls back to made-up ones. The kernel is
not allowed to import the gateway or reach the network. Provider I/O belongs behind
`backend/gateway/`; the orchestrator must map normalized evidence into kernel inputs.

## Gateway boundary

```text
Typed workflow
  ├─ travel registry ── Kiwi, Trivago, Seats.aero (no key; off until switched on)
  │                    └─ Gondola (needs a sign-in; off until switched on)
  ├─ places registry ── sample/snapshot (enabled)
  │                    └─ Tripadvisor Terra (disabled by default)
  ├─ reference importers (offline commands)
  └─ evidence/catalog stores (provenance, freshness, lineage, cache/fixture rules)
```

The active profile is `student_noncommercial` with a hard zero-dollar external-spend ceiling.
Every enabled provider needs a reviewed registry entry, bounded budget, typed failure behavior,
source/freshness metadata, and a fallback. Installing an SDK or having a fixture does not activate
the provider. Booking, payment, points transfer execution, arbitrary URL fetches, dynamic MCP
discovery, and credentials in frontend/LLM context are outside the boundary.

## Persistence and evidence

- The Kernel knowledge base is seed-oriented/read-oriented; it is not a request-time crawler
  store.
- Gateway evidence stores keep source, artifact, claim, lineage, freshness, and invariant data
  separate from approved financial facts.
- Raw/live provider content is not silently promoted into the financial knowledge base. Offline
  financial ingestion (FI0 foundation under `backend/ingestion/`, offline contracts and a separate SQLite review queue only) remains a human-reviewed proposal/approval workflow under spec 05.
- Account and planning persistence is user-scoped and uses the existing SQLite/CAS/audit patterns;
  it is separate from gateway quote/cache evidence. A3 adds the authenticated wallet API/UI,
  additive wallet-entry version migration, durable mutation idempotency, privacy export/delete and
  session-snapshotted wallet projection. CP2/A3 do not authorize provider activation or autonomous
  financial writes.

## Deployment profile (D1)

A production-like local stack (nginx same-origin proxy → FastAPI + Next.js standalone, named data volume, backend
and frontend on a network with no outbound access) is defined in `deploy/compose.yaml` and documented in
[DEPLOYMENT.md](DEPLOYMENT.md). It is **single-instance by design** (SQLite files, process-local planning jobs and
locks, anonymous-plan jobs) and has no prices yet: every live provider is refused at startup in production. `make compose-up` builds
and starts it; `make d1-smoke` drives a genuine browser → proxy → backend journey including a backend restart.
The planned move to PostgreSQL and a planning queue for 100 users and 50 plans at once is in
[AWS_COST_AND_CAPACITY.md § 8](AWS_COST_AND_CAPACITY.md#8-what-the-code-must-change-not-started) (not built).

**AWS (written, not provisioned):** [AWS_DEPLOYMENT_PLAN.md](AWS_DEPLOYMENT_PLAN.md) plans this same stack on one
EC2 instance behind CloudFront; [AWS_COST_AND_CAPACITY.md](AWS_COST_AND_CAPACITY.md) carries the estimates and
[AWS_OPERATIONS_RUNBOOK.md](AWS_OPERATIONS_RUNBOOK.md) the procedures. The private-staging files are in
[infra/terraform/](../infra/terraform/README.md) and `deploy/aws/`. No cloud resource exists.

## Environment matrix

| Surface | Default | Explicit live mode |
|---|---|---|
| Frontend API | the real backend at `NEXT_PUBLIC_API_BASE_URL` | the same; `NEXT_PUBLIC_API_MODE=mock` is for tests only |
| Travel gateway | no prices | `make dev-live` turns on every source; kill switches and call limits still apply |
| Places gateway | sample/snapshot evidence | Tripadvisor requires explicit injected live transport, persistent billable ledger, and activation review |
| Weather context | disabled (`TRIPWISE_OPEN_METEO_ENABLED` unset); planning returns typed unavailable context | third-party `community_mcp`; operator-provisioned pinned server, `TRIPWISE_OPEN_METEO_KILL_SWITCH` always wins; shared file-backed call ledger; no itinerary rewrite |
| Financial ingestion | offline FI0 contracts/queue only (`backend/ingestion/`) | no fetcher, crawler, scheduler or network exists; FI1 not started |

## Package boundaries

The intended dependency direction is one-way: `core/` is deterministic and provider-free;
`agents/` coordinates workflows; `api/` exposes request-time contracts; `gateway/` owns external
evidence. The documentation task verifies the boundary structurally but does not alter imports.

The frontend crosses into the backend only through `contract/openapi.json` and the generated/API
facade. It does not import Python packages or compute financial values.

## Operationally important gaps

- `/plan` is not wired to Gondola; the gateway seam is proven separately.
- G3.4 confirmed-brief gateway integration is implemented on the isolated branch with
  sample-only runtime construction, explicit inventory price-scope/freshness validation, and
  authenticated owner/session-bound job interactions. Its acceptance was closed on 2026-10-16 once the integrated tree
  passed `make gate` with the approved catalogs; live Gondola structured responses are still
  unverified and no live transport is enabled. Evidence is in
  `reports/g3_4_confirmed_brief_gateway.md`.
- Full structured Gondola response capture and normalization proof remain open in the G3.2 report.
- Live Tripadvisor activation remains pending.
- FI0 (offline ingestion foundation) is implemented; the rest of the robust financial-ingestion plan
  (FI1/Crawl4AI/Firecrawl) is not part of this handoff.
