# Card Data Bank Bridge, Wallet Transfer Audit, and Luxury Hotel Arbitrage (`backend/core/loyalty/`)

**Status:** COMPLETE on branch `codex/card-bank-and-wallet-advisor`.

## 1. Capability Summary

Extended `backend/core/loyalty/` with four pure deterministic modules solving Scenarios 3, 6, and 7 and bridging `structured_cards_bank.sqlite3` into OPT-2 / pathfinder:

1. **Canonical aliases & intra-Avios bridge (`program_aliases.py`):**
   - `resolve_program_id()` normalizes `Seats.aero` slugs (`virginatlantic`, `flyingblue`, `turkish`, `lifemiles`, etc.), `structured_cards_bank.sqlite3` partner names, and flexible bank currencies (`us-chase-ur`, `hdfc-infinia`, `axis-atlas`, etc.) into canonical slugs.
   - `resolve_observation_source_cards()` expands card-scoped SQLite rows (such as `"Diners Club Black and Infinia"` or `"HDFC Biz Power and Regalia Gold"`).
   - `AVIOS_BRIDGE_EDGES` provides 1:1 instant zero-fee bridge edges across `finnair-avios`, `ba-avios`, `qatar-avios`, `iberia-avios`, and `aer-lingus-avios` (`UNVERIFIED`).
2. **Read-only SQLite card-bank overlay (`card_bank_loader.py`):**
   - `load_card_bank_overlay(base_kb, sqlite_path=...)` opens `structured_cards_bank.sqlite3` strictly read-only (`?mode=ro`), parses `transfer_partners`, card-scoped `transfer_partner_observations`, and `transfer_bonuses` into `TransferEdge`/`TransferBonus`/`LoyaltyProgram` with integer `Decimal`/`Fraction` arithmetic, merges `AVIOS_BRIDGE_EDGES`, tags every added fact `verified_by="UNVERIFIED"` / `needs_verification=True`, and returns a cloned `KnowledgeBase` without mutating `base_kb` or SQLite. Fails cleanly with `CardBankUnavailableError` if unconfigured.
3. **Scenario 3 wallet transfer audit (`wallet_audit.py`):**
   - `audit_wallet_transfers()` evaluates direct and 2-hop bridge paths against card redemption hurdles using integer micro-major arithmetic (`compute_accor_eur_pegged_value_micro` for `2,000 pts = €40`), classifies `VALUE_GAIN` / `NEAR_PARITY` / `VALUE_DESTROYING`, detects 2-hop Finnair -> BA/Qatar Avios arbitrage (`2.00x` vs 2:1 direct), and emits hard-expiry and anti-speculative-transfer guardrails.
4. **Scenarios 6 & 7 hotel arbitrage (`hotel_arbitrage.py`):**
   - `evaluate_luxury_hotel_stay()` compares Direct Cash vs 100% Points (with 4th/5th-night-free and Hyatt/Hilton resort-fee waivers vs Marriott non-waiver) vs Free Night Certificates (with Marriott `+15k` top-up and strict FNC + 5th-night-free incompatibility detection) vs Luxury Hotel Programs (`Amex FHR` / `Chase The Edit` / `Virtuoso` preserving chain loyalty).
   - `evaluate_hotel_stay_cap_split()` evaluates single-checkout capped portal spend (e.g., 4-night `₹1,00,000` SmartBuy cap overflow) against split-stay combinations retaining Accor ALL EUR-pegged earn and direct elite perks.

## 2. Demonstrated Execution & Evidence

- **Offline synthetic suite (`backend/evals/test_card_bank_and_wallet_advisor.py`):** Verified SQLite schema loading, Scenario 3 (`Infinia` 2:1 BA/Qatar `VALUE_DESTROYING` vs `Finnair` 1:1 bridge `VALUE_GAIN`, Accor 2:1 `NEAR_PARITY` vs `Regalia Gold` `VALUE_GAIN`), Scenario 6 (`Hilton` vs `Marriott` resort fees, FNC breaking 5th-night-free, `FHR` credit stacking), Scenario 7 (`2+2` split-stay win over capped SmartBuy), and AST zero-`gateway/`/zero-float compliance.
- **Local real SQLite integration:** Exercised against local `/Users/himanshu_jain/.codex/.../structured_cards_bank.sqlite3` (guarded by `skipif` in CI), loading real US/IN/AE transfer ratios, Chase 40% + Amex 30% Virgin Atlantic bonuses, HDFC 1:1 Finnair vs 2:1 BA/Qatar observations, and solving a pooled `chase-ur` + `amex-mr-us -> aeroplan` award via OPT-2 `solve_pooled_transfer`.

## 3. Remaining Boundaries & Deferred Work

- External SQLite facts, Avios bridge edges, and bonus schedules remain `UNVERIFIED` reference data (`needs_verification=True`); `structured_cards_bank.sqlite3` is never committed to Git or opened automatically on `/plan`.
