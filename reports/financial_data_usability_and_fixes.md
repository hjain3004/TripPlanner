# Financial Data Usability, Priority Recommendation Fixes & Owner Approval Packets

**Branch:** `feat/financial-data-usability-and-fixes` (based on `origin/main` `9a17e73f4058f03e9f37f9cce2bbcb8dbedf821d`)
**Date:** 2026-12-20
**Private milestone workspace (outside Git):** `~/tripwise-ingestion-data/milestone-data-usability-20261220/`

---

## 1. Corrected Recommendation Behavior (Deliverable A)

All six reproduced recommendation defects are fixed through the existing deterministic domain packages and APIs (`POST /advisor/deals`, `POST /advisor/award-roadmap`, `POST /advisor/ask`, `scripts/ask_tripwise.py`), with `contract/openapi.json`, generated frontend types/SDK, and MSW handlers synchronized in the same branch:

1. **Bilt → Miles & More transfer-graph check (removed hard-coded veto):**
   - Removed the obsolete hard-coded `_NO_US_TRANSFER_TO_MILES_AND_MORE` veto in `backend/core/awards/reality_profiles.py`.
   - Transfer reachability now depends strictly on the active knowledge-base transfer graph: when an approved/fixture `bilt-rewards -> miles-and-more` edge is present, `POST /advisor/deals` prices and ranks Miles & More deals cleanly; when absent, it never fabricates an edge and reports `NO_SUPPORTED_TRANSFER_EDGE` (`eligibility_status="no_supported_transfer_edge"`).
   - Added an unverified `miles-and-more` reference chart and verification deep link in `backend/core/awards/global_charts.py`.
2. **Emirates First Class status & passenger-age evaluation (cl. 6.13, program-scoped):**
   - Added optional backward-compatible `program_statuses` and `passenger_ages` parameters to `DealFinderRequest`, `AdvisorDealsRequest`, `AwardRoadmapRequest`, `AdvisorAskRequest`, `ConciergeIntent`, and `scripts/ask_tripwise.py`.
   - For `emirates-skywards` First Class on or after `2025-05-12`:
     - Silver/Gold/Platinum + all passengers aged `>= 9` → `eligibility_status="eligible"`, `availability_checked=False` (live JFK→DXB First band added in `global_charts.py`).
     - Blue/non-elite OR any passenger aged `< 9` → `blocked=True`, `eligibility_status="ineligible"` (`STATUS_LOCKED` / `AGE_RESTRICTED`).
     - Missing status or missing passenger ages → `blocked=False`, `eligibility_status="eligibility_unknown"` with explicit `clarifications_needed`.
   - Skywards cl. 6.13 is never generalized blindly to other booking programs (Aeroplan and Qantas carry separate unverified partner warnings; arbitrary other booking programs return a neutral verification note).
3. **Booking-date, issuer-region, and LH vs. LX separation:**
   - `check_deprecated_or_blocked_path` now evaluates `booking_date` and `issuer_region`: Chase UR → Emirates blocks only on/after `2025-10-16`; Amex MR → Etihad enforces market-specific cutoff dates (`US` June 30, 2026; `CA` June 20, 2026; `UK`/`GB`/`ICC` June 22, 2026; `DE` June 15, 2026; `IN` July 1, 2026), warns without blocking for `AE`/Middle East franchises, and asks for region clarification on unscoped `amex-mr`.
   - Lufthansa (`LH`) First and SWISS (`LX`) First are evaluated separately: `LH` First on Star Alliance partners is downgraded to an `eligibility_unknown` field-observation warning (removing the inaccurate `"Senator/HON only"` claim), while `LX` First retains separate Miles & More Senator/HON handling without citing June 1, 2026.
4. **Scoped child award discounts (`flying-blue` and `miles-and-more`):**
   - Added typed `ChildDiscountPolicy` and integer-only `evaluate_child_discount` (`2500 bp` for `flying-blue` on `AF`/`KL` metal effective `2022-04-12` and for `miles-and-more` on `LH`/`LX`/`OS`/`SN`/`EN` metal; ages `2..11`, accompanying adult required).
   - Discounts apply only when carrier, ages, accompanying adult, and effective date are established; missing operating carrier prices conservatively at adult miles (`child_discount_applied=False`, `eligibility_status="eligibility_unknown"`) with explicit `clarifications_needed`.
5. **Removed unsupported certainty from warning text & fixed groundedness regex:**
   - Removed unverified claims (`<20 seconds` JAL sellout, Cap1 7-day unlock, `"Severe 2026 JAL phantom"`, `$497` VS lower bound, `$1,000+` Delta One fees, contractual `"Guaranteed 4 Club World seats at 00:00 UTC"`, `"Senator/HON only"` for LH First, and absolute `"is not feasible"` family scarcity assertions).
   - Scoped Flying Blue Business Light warnings to `AF`/`KL`-operated flights on/after `2026-09-08`, surfaced Etihad's 72h-vs-24h cancellation ambiguity neutrally, and fixed a numeric-token lookahead backtracking bug (`(?![A-Za-z0-9_])`) in `agents/concierge.py:verify_numeric_groundedness`.
6. **Narrow reviewed operational-profile publication & live runtime overlay:**
   - Added stat-cached runtime overlay loading via `TRIPWISE_AWARD_PROFILES_PATH` in `backend/core/awards/reality_profiles.py` (ignoring unreviewed/`UNVERIFIED` rows, zero `ingestion/`/`gateway/` imports in `core/`).
   - Added `backend/ingestion/award_profile_publication.py` (`AwardProfilePublisher`, journaled `SeedWriter` apply/rollback) and CLI commands `init-award-profiles-catalog`, `publish-award-profile`, `rollback-award-profile`, and `award-profile-history`, reusing the existing review queue and approval workflow.

---

## 2. Real-Data Approval Packets Ready for Owner Decision (Deliverables B & C)

All private review packets, staged captures, and review-queue exports live strictly outside Git at:
`~/tripwise-ingestion-data/milestone-data-usability-20261220/approval-packets/`

- **Index:** `approval-packets/README.md`
- **Packet 01 — Ready for Owner Decision (`approval-packets/01_ready_for_owner_decision.md`):**
  1. **Axis Bank Atlas (`cards:axis-atlas`)** — live Firecrawl official capture (`firecrawl-upgrade-acceptance-20261214/data`, proposal `proposal:axis-atlas:snapshot:axis-atlas-card-live-v1:0ad9806c...`). **Financial change:** updates `forex_markup_bp` from `150` (stale 1.50%) to `350` (3.50%) plus verified quotes for `annual_fee_minor` (`₹5,000`), `base_earn` (`2 EDGE Miles / ₹100`), `issuer`, and `name`.
  2. **HDFC Bank Infinia (`cards:hdfc-infinia`)** — retained official product HTML + official MITC PDF v2.4 (`milestone-data-usability-20261220/real-review-data`, proposals `proposal:hdfc-infinia:snapshot:hdfc-infinia-retained-20261125:...` and `proposal:hdfc-infinia:snapshot:hdfc-infinia-mitc-evidence-20261125:...`). Reconciles `annual_fee_minor` (`₹12,500`), `base_earn` (`5 pts / ₹150`), and `forex_markup_bp` (`2%` = 200 bp) without altering golden totals.
  3. **SBI Cashback (`cards:sbi-cashback`)** — retained Firecrawl HTML (`real-review-data`, proposal `proposal:sbi-cashback:snapshot:sbi-cashback-retained-20261125:...`). Reconciles renewal fee (`Rs. 999 + taxes`); leaves unquoted forex markup unverified.
  4. **Axis Bank REWARDS Welcome Benefit (`card_acquisition_offers:axis-rewards-welcome-welcome-benefit`)** — live Firecrawl capture (`firecrawl-upgrade-acceptance-20261214/data`, proposal `proposal:axis-rewards-welcome-welcome-benefit:snapshot:axis-rewards-card-live-v1:...`). Ongoing offer (5,000 EDGE Points on INR 1,000 spend in 30 days) with `valid_to=null` and `eligibility_exclusions=null`; surfaced honestly for owner decision without inventing an expiry date.
- **Newsletter Leads Imported (`facts_carried: 0`, attribution preserved):** `2026-12-10.json` (24 leads, including Bilt → Miles & More 1:1) and `2026-12-18.json` (17 leads, including Bilt → Hyatt 4:3) imported into `real-review-data/ingestion.sqlite` via `import-newsletter-leads`. Private newsletter bodies are not reproduced in Git.

---

## 3. Unresolved Evidence Gaps

- **Incomplete (`approval-packets/02_incomplete_missing_evidence.md`):**
  - **Axis Atlas welcome offer:** first-transaction condition (1 transaction within 37 days) is preserved as incomplete rather than coerced into a minimum-spend amount; `valid_to` and `eligibility_exclusions` absent.
  - **HDFC Infinia:** SmartBuy cap/exclusions official T&Cs, Metal vs. Plastic variant split, and official transfer-partner ratio table.
  - **HSBC UAE Emirates Skywards Infinite & Signature (AE):** Official KFS PDF (`kfs-credit-cards.pdf`, SHA-256 `034fb362...`) parsed cleanly via retained `/v2/parse` replay (`AED 2,625`/`AED 1,050` incl. VAT, `2%` / `2.1%` incl. VAT forex fee), but base earn split and card network are missing from the KFS and refused by strict insert validation rather than fabricated.
  - **Capital One Venture X & Chase Sapphire Preferred/Reserve (US):** Original official HTTP bytes retained (`catalog.html`, `$395` / `$95` / `$795` annual fees), missing Pricing & Terms PDFs for `forex_markup_bp`, spend requirements, windows, and eligibility exclusions.
  - **Priority defect official captures:** Post-Dec 10 `biltrewards.com` transfer-partner page (Bilt → Miles & More 1:1), official `emirates.com` Skywards Rules cl. 6.13 capture, official `miles-and-more.com` child award tariff, and official `flyingblue.com` / `qatarairways.com` terms for formal publication into `award_reality_profiles.yaml`.
- **Conflicting (`approval-packets/03_conflicting_evidence.md`):** Etihad 72h field vs. 24h FAQ cancellation cutoff; BA 4-seat "guarantee" & 00:00 UTC community claims vs. BA T&Cs; base vs. GST/VAT-inclusive `forex_markup_bp` convention (India 18% GST, UAE 5% VAT); Dec 2026 Bilt/Chase → Hyatt newsletter leads vs. Nov 2026 card-bank 1:1 rows; HDFC Infinia Metal vs. Plastic variant scoping; LH First partner field observations.
- **Blocked (`approval-packets/04_blocked_sources.md`):** HDFC SmartBuy transfer portal (cardholder login wall), Emirates NBD / Emirates Islamic / ADCB (access/robots restricted), Amex US (56-byte JS shell), and post-Dec 10 Bilt transfer page.

---

## 4. Demonstrated Consumption, Publication, Update & Rollback (Deliverable D)

Executed end-to-end through real `python -m ingestion.review_server` CLI invocations and live FastAPI `TestClient(app)` inside private scratch workspace `~/tripwise-ingestion-data/milestone-data-usability-20261220/synthetic-proof/` (machine-verified output saved at `deliverable_d_proof.json`), plus automated regressions in `backend/evals/test_financial_data_usability_and_fixes.py`:

| # | Requirement | Execution Mode | Verified Result |
| --- | --- | --- | --- |
| 1 | Retained real capture → attributed pending proposal | Real retained captures (`stage-capture` + `parse-pdf` replay) | Staged `cards:hdfc-infinia` (HTML + MITC PDF), `cards:axis-atlas`, `cards:sbi-cashback` as `pending` with SHA-256 lineage & verified verbatim spans |
| 2 | Proposal, evidence, review state survive SQLite reopen | Real CLI `reopen` subprocess on `real-review-data/ingestion.sqlite` | Identical `pending` proposal, field proposals, and verified evidence spans reloaded cleanly |
| 3 | Incomplete real offer → precise explanation, no fabrication | Real `incomplete-drafts` on `firecrawl-upgrade-acceptance-20261214/data` + `OfferCatalog.select_acquisition_offer` | Axis Atlas draft reports missing `min_spend_minor`/`spend_window_days`/`valid_to`/`bonus_currency_id`; ongoing offer missing `valid_to`/exclusions returns `OFFER_TERMS_INCOMPLETE` |
| 4 | Synthetic curator approves synthetic proposals via real workflow | Synthetic (`demo-synthetic-curator`, `example.invalid`) via real `decision` CLI | Approved synthetic welcome v1 (`15,000` pts) and synthetic Flying Blue profile (`calendar_open_days: 365`) |
| 5 | Controlled publication makes synthetic approved values available | Real CLI `publish-welcome` + `publish-award-profile` to scratch dirs outside Git | Published `pub-f9da7556e2329f66c81e` (`card_acquisition_offers.yaml`) and `pub-awp-b130724d7dd76cb88d` (`award_reality_profiles.yaml`) |
| 6 | Live API reflects changed rule/financial value without restart | Live FastAPI `POST /advisor/deals` (`TRIPWISE_AWARD_PROFILES_PATH`) + `shipped_offer_catalog()` (`TRIPWISE_WELCOME_OFFERS_PATH`) | Welcome catalog served `bonus_points=15000`; `/advisor/deals` immediately returned `calendar_open_days=365` with `verified_by="demo-synthetic-curator"` |
| 7 | Later recorded change becomes new pending proposal (no auto-replace) | Synthetic v2 capture (`20,000` pts / `370` days) via real `acquire` & `stage-capture` | Created new distinct `pending` proposal while live catalogs/API continued serving v1 (`15,000` pts / `365` days) untouched |
| 8 | Unchanged collection after completed checkpoint avoids hosted extraction | Real `acquire --retained-local-capture --disable-hosted-extraction` | Returned `state="unchanged"`, `credits_reserved=0`, `extraction_status="unchanged"` |
| 9 | Rollback restores previous published state | Real CLI `rollback-welcome` + `rollback-award-profile` | Catalog SHA-256 matched pre-publish hash identically; live APIs immediately restored `NO_APPROVED_OFFER` and built-in default `calendar_open_days=359` (`UNVERIFIED`) |

---

## 5. Firecrawl Lifetime Credit Reconciliation

Reconciled against the authoritative ledger (`~/tripwise-ingestion-data/firecrawl-upgrade-acceptance-20261214/data/ingestion.sqlite` via `python -m ingestion.review_server credit-status`):

- **Lifetime authorized cap:** 500 credits
- **Opening used (pre-tracking):** 67 credits
- **Tracked used (prior milestones):** 16 credits
- **Total used prior to this milestone:** 83 credits
- **Spent during this milestone:** **0 credits** (100% retained captures, local replay, and synthetic scratch proofs)
- **Remaining authorized allowance:** **417 / 500 credits**

---

## 6. Remaining Human Decisions

1. **Review and decide Packet 01 proposals** (approve/reject/edit) in `approval-packets/01_ready_for_owner_decision.md`, starting with Axis Bank Atlas (`forex_markup_bp` `150 -> 350`), HDFC Infinia (HTML + MITC PDF), SBI Cashback, and Axis REWARDS ongoing welcome terms.
2. **Resolve Packet 03 conventions:** confirm base-vs-tax `forex_markup_bp` / `forex_markup_tax_bp` separation across India GST and UAE VAT, HDFC Infinia Metal vs. Plastic scoping, and whether ongoing offers without published `valid_to` should remain `OFFER_TERMS_INCOMPLETE` or carry an owner-approved bounded verification horizon.
3. **Supply manual captures for blocked/missing official pages (Packet 02 & 04)** if/when activating Bilt → Miles & More, HDFC transfer partners, US Pricing & Terms PDFs, HSBC UAE earn schedules, or official `award_reality_profiles` publications.

---

## 7. Independent Code Review Closure

An independent read-only review of the completed changes identified zero critical findings and seven important hardening gaps, all addressed prior to final verification:
- Enforced out-of-repo / non-symlink destination checks in `init_award_profile_catalog` as well as `AwardProfilePublisher`.
- Overlaid published `award_reality_profiles.yaml` in `SeedRowSource` / `stage_capture` (`--catalog-dir`) so sequential v1 -> v2 profile updates diff cleanly against the published state.
- Removed `user_home_country` bypass on the US-only `chase-ur -> emirates-skywards` discontinuation check and surfaced unlisted Amex regions explicitly as `eligibility_unknown`.
- Passed active KB transfer edges into `build_award_booking_roadmap` (preventing fabricated 1:1 `TRANSFER_EXISTING` recommendations when no edge exists) and preserved real `operating_carrier` so partner-vs-own-metal warnings apply accurately.
- Added `Miles & More` canonical alias mappings in `core.loyalty.program_aliases`.
- Hardened `is_approved_award_profile` (rejecting blank curator/source URLs), included inode in the stat cache key, isolated last-good-copy fallback by path, and cleared cache on env unset.
- Restored unit-suffixed numeric token checks (`99k`, `10x`, `24h`) in `agents.concierge.verify_numeric_groundedness` without reintroducing `T-355d` backtracking, and rejected empty/out-of-range `passenger_ages` lists on advisor endpoints.
- Added atomic publication manifest verification (`award_reality_profiles.manifest.json`) between `AwardProfilePublisher` and `core.awards.reality_profiles.get_award_reality_profiles` so hand-edited YAML files with arbitrary curator strings fail visibly instead of claiming approval, while preserving the last good copy on tamper.
- Moved `build_award_booking_roadmap` path/eligibility checks ahead of funding selection and gated hybrid top-up on `edge_supported` so dead routes, missing edges, and status/age-blocked cabins never recommend `TRANSFER_EXISTING` or `HYBRID_TOP_UP`.
