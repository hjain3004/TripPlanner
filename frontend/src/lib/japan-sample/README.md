# Japan report handoff

This is a fixed, offline investor demonstration, not live travel inventory or current issuer
terms. The sample is for two travelers from Delhi to Tokyo, 4–8 April 2027. Its wallet is
HDFC Infinia and Axis Atlas; the optimization objective is `max_savings`. The flight is one
illustrative round-trip party total, the stay is one illustrative four-night total, and the return
stop links to the existing flight payment. Free walks are fixture assumptions, not verified claims.

The generator (`backend/agents/japan_sample.py`) and its input are not on this branch; they are in
commit `9fdc87c`. There, set the dates in the input and regenerate from the repository root:

```sh
cd backend && .venv/bin/python -m agents.japan_sample
```

The generator reads `backend/evals/fixtures/japan_landing/input.json` and the existing card,
reward-rule, offer and valuation YAML files under `backend/core/seeds/`. It builds a real
`FinalReport` using `run_kernel` and the report builder, checks the evidence allocation against
the resulting optimizer output, and writes `frontend/src/lib/japan-sample/report.json`. It does
not access the network, call a model, or write a database. The input amounts are illustrative INR
amounts. The seed card names and numerical rules are placeholders: their provenance retains the
actual `UNVERIFIED` and `needs_verification` values. No source in this sample is a verified issuer
fact. The fixture's `last_verified` date marks preparation only, as its provenance notes explain.

The ticket UI can lazy-load `@/lib/japan-sample`, call `readJapanSample()`, then
`getJapanTicket(report, stopId)`. For example:

```ts
const report = readJapanSample();
const ticket = getJapanTicket(report, "tokyo-stay");
// ticket.assignment.explanation contains the kernel's reason atoms;
// ticket.stop.evidence contains the matching source facts and provenance.
// ticket.payment supplies the public payment action.
```

The adapter validates the public artifact, stop order, unique assignments and payment rows. It
returns the original optimizer fields: use `optimizer_result.rewards_value_minor` and the report
currency for the trip's **Total estimated rewards value**. Render `cash_outlay_now_minor`,
`discounts_minor`, `forex_fees_minor`, and `deferred_value_minor` separately. Use
`assignment.runner_up.delta_minor` for the exact alternative difference; the kernel's legacy
human-readable summary rounds to whole rupees. Formatting is allowed; no rewards calculation
belongs in the frontend.

A `free` stop has no payment. An `included` stop links to an earlier payment and must not render
that payment or its reward as an additional charge. `cash_only` and `guidance_unavailable` are
separate states. `comparison` distinguishes another card, another channel on the same card, a
same-card/same-channel option, and no runner-up. `runner_up` itself does not identify a particular
same-channel offer, so the UI must not invent its identity.

The landing route and ticket controls are owned separately and are not wired by this data package.
