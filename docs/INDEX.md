# Documentation index

This is the navigation page for the current TripPlanner repository. It is a map, not a second
specification. When documents disagree, use the authority order below and record a deviation before
changing behavior.

**Real numbers only from 1 January 2027:** see that section in `CLAUDE.md`. It wins over any older page here that
mentions sample prices.

## Read in this order

1. [Current state](CURRENT_STATE.md) — what is actually on this reconciliation branch, what is enabled, and what is
   still planned.
2. [Infrastructure](INFRASTRUCTURE.md) — runtime boundaries, persistence, provider profile, and
   verification surfaces.
   Deployment (D1, single-instance stack, no live prices yet): [Deployment guide](DEPLOYMENT.md) and `reports/d1_deployment_foundation.md`.
   AWS deployment (files written, nothing provisioned): [setup](../infra/terraform/README.md),
   [AWS deployment plan](AWS_DEPLOYMENT_PLAN.md),
   [AWS cost and capacity](AWS_COST_AND_CAPACITY.md), [AWS operations runbook](AWS_OPERATIONS_RUNBOOK.md), [launch deploy brief](LAUNCH_DEPLOY_BRIEF.md),
   [films and pictures on AWS](AWS_MEDIA_PLAN.md);
   infrastructure research: [brief](AWS_RESEARCH_BRIEF.md) and [report](AWS_RESEARCH_REPORT.md).
   AI side: [research brief](LLM_RESEARCH_BRIEF.md) (what exists, known problems, open questions).
3. [Frontend architecture](../frontend/ARCHITECTURE.md) — the implemented Next.js structure and
   its backend contract boundary.
4. [Fable handoff](../frontend/FABLE_HANDOFF.md) — the short execution brief for a fresh frontend
   model.
5. [Frontend visual contract](../frontend/design/CONTRACT.md) — the reconciled Japan-first contract
   for the shipped direction, with known code deviations called out.
6. [Visual baseline](../frontend/design/refs/current/README.md) — what was captured, what could not
   be captured, and why.
7. [Architecture orientation](ARCHITECTURE.md) — the one-page product and system overview.
8. [Decision protocol](specs/06_implementation_protocol.md) — gates, authority, and deviation rules.
9. [Authoritative specs](specs/) — read only; the specs win over orientation and handoff prose.

## Authority map

| Question | Source of truth |
|---|---|
| Product scope, target platform, provider profile | `docs/specs/08_product_vision.md`, `09_target_platform_architecture.md`, `16_data_gateway_and_adapters.md` |
| Kernel money, optimizer, transfer, and provenance behavior | `docs/specs/00`–`07` and the committed tests/goldens |
| API wire contract | `contract/openapi.json` and generated client output |
| Implemented backend behavior | `backend/`, its tests, and the current milestone reports |
| Implemented frontend behavior | `frontend/src/`, `frontend/e2e/`, frontend tests, and [frontend architecture](../frontend/ARCHITECTURE.md) |
| Approved Japan visual direction | `docs/superpowers/specs/2026-08-09-japan-frontend-foundation-design.md`, then the reconciled `frontend/design/CONTRACT.md` |
| Historical milestone claims | The named report for that milestone; do not promote a report's planned work to current behavior |

`AGENTS.md` and `CLAUDE.md` are synchronized agent briefs. They are onboarding context, not a
replacement for the specs or for the evidence-linked current-state page.

## Deliberately untracked inputs

The following existing files were inspected and preserved without absorbing them into this docs
commit. They remain invisible to a fresh clone until deliberately committed:

| Path | Classification | Treatment |
|---|---|---|
| `docs/examples/` | User-owned or unclear image set | untouched and untracked |
| `docs/superpowers/plans/2026-08-22-japan-philatelic-landing-handoff.md` | Valuable historical/planned Japan handoff | committed on this branch; retained as historical context, not current authority |
| `docs/superpowers/plans/2026-08-22-japan-philatelic-split-landing.md` | Valuable historical/planned implementation plan | committed on this branch; useful for deferred plan-page work, not current authority |
| `docs/superpowers/plans/2026-10-07-robust-financial-ingestion.md` | Valuable planned FI0–FI6 design input | committed; FI0–FI3 are implemented offline (`backend/ingestion/`, see their reports), FI4 onward is not started |

This classification is intentional: the two Japan plans are already committed historical inputs;
the image set remains user-owned/untracked and is not absorbed here; the financial-ingestion plan is committed with FI0.

## Historical and planned references

- [Japan foundation design](superpowers/specs/2026-08-09-japan-frontend-foundation-design.md) is
  the approved design input; it is not a statement that every J-phase item is implemented.
- [Gondola acceptance report](../reports/g3_2_gondola_live_acceptance.md) records partial live
  schema/argument verification and the still-open structured-normalization proof.
- [Japan landing handoff](superpowers/plans/2026-08-22-japan-philatelic-landing-handoff.md) and
  [Japan split-landing plan](superpowers/plans/2026-08-22-japan-philatelic-split-landing.md) are
  committed historical/planned records; the implemented CP2/Japan branch is the current evidence.
- [Robust financial ingestion plan](superpowers/plans/2026-10-07-robust-financial-ingestion.md)
  remains the design input; FI0–FI3 are implemented offline, and it does not authorize FI4/FI5
  (applying facts to the knowledge base) or any live crawler activation.
- [FI3, welcome-status and PDF integration report](../reports/integration_fi3_welcome_pdf.md)
  is the combined-tree evidence for the FI3 operator review tool
  ([source report](../reports/fi3_review_activation_dry_run.md)), the backend-only held-card
  welcome-status route ([source report](../reports/held_card_welcome_status.md)) and real-library
  PDF compatibility ([source report](../reports/pdf_real_library_compatibility.md)).
