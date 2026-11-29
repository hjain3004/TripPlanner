# Global Deal-Finder Engine (`core/awards`)

## Capability Summary
Travelers and orchestrators can run `find_best_point_deals()` against a local `KnowledgeBase` and the expanded global reference catalog to discover and rank point-redemption and buy-points strategies across origins, regions, and programs in one deterministic integer pass — replacing manual multi-tab award searches.

- **Expanded reference charts & hubs (`backend/core/awards/global_charts.py`):**
  - 16 unverified airline partner award charts (`GLOBAL_PARTNER_CHARTS`) combining the 6 starter charts (including a refined `qatar-avios` band split separating 70k USA→DOH from 85k USA→India) with `aeroplan`, `ana-mileage-club`, `alaska-mileage-plan`, `aa-aadvantage`, `ba-avios`, `emirates-skywards`, `finnair-avios`, `krisflyer`, `turkish-miles-and-smiles`, and `united-mileageplus`.
  - 4 unverified hotel award reference profiles (`HOTEL_AWARD_REFERENCE_CHARTS`: World of Hyatt, Hilton Honors, Marriott Bonvoy, ALL - Accor Live Limitless).
  - Global airport catalog (`GLOBAL_AIRPORTS`) adding `MXP`, `ATH`, `MAD`, `IST`, `YYZ`, `YVR`, `BKK`, and `KUL`, plus region-to-hub expansion (`expand_location_gateways`, including `USA`, `CANADA`, `EUROPE`, `INDIA`, `MIDDLE_EAST`, `JAPAN`, `SOUTHEAST_ASIA`) and deterministic verification deep-link builder (`build_award_verification_url`).
- **Unified deal-finder engine (`backend/core/awards/deal_finder.py` & ISO 4217 minor scaling in `buy_points.py`):**
  - Evaluates `EXISTING_BALANCE`, `DIRECT_TRANSFER` (including active transfer bonuses anchored at `booking_date`), `TWO_HOP_BRIDGE` (bank → bridge → target carrier), OPT-2 `POOLED_TRANSFER` (`solve_pooled_transfer`, including partial existing balances and provenance warnings), and `BUY_POINTS` promos.
  - Ranks candidates deterministically using pure integer math (minor units with ISO 4217 1/100/1000 scaling across FX conversions, basis points, micro-major per-point) ordered by `true_effective_cost_minor`, deduplicating repeated gateway pairs per `(program_id, funding_path)` and surfacing blocking `VERIFY (blocking):` step 1, India transfer lag caveats, missing-FX skip diagnostics, and outbound-only ex-UK APD warnings.

## Execution Mode & Verification Boundaries
- **Execution mode:** 100% deterministic offline Python execution inside `backend/core/awards/`. Zero LLM, gateway, or network calls.
- **Data status:** All charts, operational rules, hotel profiles, and buy-points offers carry `verified_by="UNVERIFIED"` and `needs_verification=True` until human-approved KB ingestion replaces them. Live award seat availability is never scraped or claimed; step 1 is always a blocking verification URL.
- **Unmodified boundaries:** `backend/core/seeds/*.yaml`, `backend/core/models.py`, `backend/core/loyalty/`, `backend/api/`, `backend/agents/`, `contract/openapi.json`, `frontend/`, and all MVP goldens were left untouched.

## Verification Status
- Targeted offline checks passed (`ruff format`, `ruff check`, `mypy --strict core/ evals/test_deal_finder_engine.py`, and focused pytest across `test_deal_finder_engine.py`, `test_award_intelligence_and_roadmaps.py`, `test_transfer_pooling.py`, `test_loyalty_ecosystem.py`, and `test_card_bank_and_wallet_advisor.py`).
- Final commit verification is enforced via `make seed && make gate` (full pytest suite, strict mypy across all source packages, ruff gates, `GOLDENS_OK`, `CONTRACT_OK`, `BRIEFS_IDENTICAL`, and `TREE_CLEAN`).
