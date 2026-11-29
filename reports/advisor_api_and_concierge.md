# Advisor API, Grounded Concierge, and Operator CLI

- **Branch:** `codex/advisor-api-and-concierge`
- **Base:** `origin/main` (`a000254`)
- **Execution Mode:** FastAPI router (`/advisor/*`) + 3-step Concierge (`agents.concierge`) + CLI (`scripts/ask_tripwise.py`) over deterministic `core.loyalty`, `core.awards`, and `core.transfer` engines, with opt-in read-only `structured_cards_bank.sqlite3` overlay (`TRIPWISE_CARD_BANK_PATH`) and graceful fallback to the reference catalog (`load_loyalty_overlay_kb`). Zero LLM money math.

## Working Capability Delivered

1. **Opt-in Card Data Bank Loader & Active Transfer Bonus Resolution (`backend/agents/concierge.py`)**
   - `load_advisor_kb_context` loads `structured_cards_bank.sqlite3` read-only in memory when `TRIPWISE_CARD_BANK_PATH` (or `--card-bank`) points to a readable SQLite file, falling back cleanly to `load_loyalty_overlay_kb` when unset or missing.
   - `resolve_active_transfer_bonus` checks date-valid transfer bonuses (e.g., active Chase UR / Amex MR -> Virgin Atlantic bonuses on the local card bank) before building award roadmaps.

2. **FastAPI Advisor Router Mounted under `/advisor` (`backend/api/advisor.py`, `backend/api/main.py`)**
   - `POST /advisor/wallet-audit` -> `core.loyalty.audit_wallet_transfers` (card hurdle rates, 2-hop Finnair -> Avios bypass, Accor EUR-peg, hard expiry & anti-speculative warnings).
   - `POST /advisor/hotel-arbitrage` -> discriminated `kind: "luxury_stay" | "cap_split"` dispatching `evaluate_luxury_hotel_stay` and `evaluate_hotel_stay_cap_split`.
   - `POST /advisor/award-roadmap` -> `core.awards.build_award_booking_roadmap` (sweet-spot expansion and pasted future dates, always preserving blocking `"VERIFY (blocking):"` Step 1).
   - `POST /advisor/reverse-engineer` -> `core.awards.reverse_engineer_award_claim` (distance-band partner matching, YQ arbitrage, Avios 1:1 buy-points bridge, Etihad/JetBlue bilateral notes).
   - `POST /advisor/ask` -> 3-step Natural-Language Concierge (`parse_concierge_intent` -> deterministic `execute_concierge_intent` -> `render_grounded_summary` with strict `verify_numeric_groundedness` gate and deterministic fallback).

3. **Operator Terminal CLI (`backend/scripts/ask_tripwise.py`)**
   - Accepts plain-English questions with optional `--card-bank`, `--llm` (`none|anthropic|openai_compatible|scripted`), `--cards`, `--balances`, `--currency`, `--date`, and `--json`, printing intent classification, Card Bank status, grounded summary, `VERIFY (blocking):` checklist steps, and provenance warnings.

4. **Contract & Client Synchronization**
   - Regenerated `contract/openapi.json`, `frontend/src/lib/api/generated/`, exports in `frontend/src/lib/api/index.ts`, and MSW handlers for `/advisor/*` in `frontend/src/mocks/handlers.ts`.

## Verification

- Verified end-to-end Scenarios 1–7 across all 5 `/advisor/*` FastAPI endpoints (with FastAPI `TestClient` + synthetic SQLite card-bank fixture), numeric groundedness rejection via `ScriptedLLMClient` (`999,999` / `12,345` rejected -> deterministic fallback), fail-soft LLM fallback, real local `structured_cards_bank.sqlite3` loading when present (`+795 edges, +13 bonuses`), and CLI execution.
- Left untouched by design: `backend/core/seeds/*.yaml`, `backend/core/models.py`, `backend/core/awards/`, `backend/core/loyalty/`, `backend/core/optimizer/`, `backend/core/transfer/`, golden fixtures, and frontend UI components.
