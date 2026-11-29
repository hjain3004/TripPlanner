# Award Intelligence and Roadmaps (`core.awards`)

- **Branch:** `codex/award-intelligence-and-roadmaps`
- **Base:** `origin/main` (`ef0e1c0`)
- **Execution Mode:** Deterministic pure-Python domain package (offline reference charts, operational rules, and buy-points/bridge math; zero network, database, or LLM calls).

## Working Capability Delivered

Added the standalone `backend/core/awards/` package (registered under `[tool.setuptools].packages` in `backend/pyproject.toml`):

1. **Great-Circle Distance & Partner Reference Charts (`core/awards/distance_charts.py`, `core/awards/contracts.py`)**
   - Integer statute-mile Haversine distance calculation across 31 global hubs (`REFERENCE_AIRPORTS`).
   - Frozen reference partner charts (`jal-mileage-bank`, `etihad-guest`, `flying-blue`, `virgin-atlantic`, `qatar-avios`, `jetblue-trueblue`), operational rules (`DEFAULT_OPERATIONAL_RULES` including `finnair-avios`), and sample buy-points promotions (`DEFAULT_BUY_POINTS_OFFERS`).
   - All reference entries carry unverified provenance (`verified_by="UNVERIFIED"`, `needs_verification=True`).

2. **Direct & 1:1 Bridged Buy-Points Evaluation (`core/awards/buy_points.py`)**
   - Pure integer evaluation of promo discounts/bonuses, minimum purchase thresholds, increment rounding, and annual purchase caps (`evaluate_buy_points_path`).
   - Multi-hop 1:1 bridge resolution (such as `finnair-avios -> ba-avios -> qatar-avios`) and fail-soft cross-currency handling when explicit FX rates are absent.

3. **Actionable Booking Roadmaps & Claim Reverse-Engineering (`core/awards/roadmap.py`)**
   - `build_award_booking_roadmap`: supports both East Coast -> Europe Saver sweet-spot expansion (e.g., 5,000 transferable points + 20% bonus -> 6,000 Virgin Saver `JFK->LHR`) and explicit pasted targets on arbitrary future dates (e.g., `DEL->LHR` on `2027-02-01` via Virgin Atlantic, `DEL->HAN` on `2027-01-12` via Flying Blue on Vietnam Airlines).
   - Enforces a blocking Step 1 (`VERIFY (blocking):` before transferring or buying points), flags Indian bank transfer settlement lag (`48h` vs instant US), directional ex-UK Air Passenger Duty asymmetry, new-account partner locks (such as JAL's 60-day minimum account age), and operating-carrier PNR verification steps.
   - `reverse_engineer_award_claim`: explains mileage or cash-equivalent award claims across partner charts and 1:1 buy-points bridges (e.g., `LAX->CDG` AF Business at 60k via JAL vs Flying Blue YQ arbitrage, `JFK->DOH` Qsuites via 50%-off Finnair Avios bridge, and `LAX->DOH` via JetBlue TrueBlue).

## Files Modified

- `backend/pyproject.toml` (`"core.awards"` package registration)
- `backend/core/awards/__init__.py`
- `backend/core/awards/contracts.py`
- `backend/core/awards/distance_charts.py`
- `backend/core/awards/buy_points.py`
- `backend/core/awards/roadmap.py`
- `backend/evals/test_award_intelligence_and_roadmaps.py`
- `reports/award_intelligence_and_roadmaps.md`

Untouched by design: `backend/core/seeds/*.yaml`, `backend/core/models.py`, `backend/core/loyalty/`, `contract/openapi.json`, and `frontend/`.

## Remaining Limitations

- All built-in charts, YQ estimates, operational rules, and buy-points promotions are marked `UNVERIFIED` (`needs_verification=True`); operators/travelers must verify live saver space, taxes/YQ, and promo terms before irreversible point transfers or purchases.
- Live award inventory lookup, API routing, and UI wiring are out of scope for this domain package.
