# Nov 2026 Award Reality Profiles, Family Sizing, Dead-Route Guards, and Card-Radar Applier

- **Branch:** `codex/award-reality-and-radar-applier`
- **Base:** `origin/main` (`dcfb567`)
- **Execution Mode:** Deterministic pure-Python domain extension (`core.awards.reality_profiles`, `core.awards.deal_finder`, `core.awards.roadmap`), `/advisor` API + `Concierge` integration, and human-in-the-loop Card-Radar operator CLI (`scripts/review_card_radar.py`). Zero float money math; zero autonomous financial KB writes.

## Working Capability Delivered

1. **16-Program Nov 2026 Award Reality Engine (`backend/core/awards/reality_profiles.py`)**
   - Encodes all 16 major airline loyalty programs (`AWARD_REALITY_PROFILES`) as frozen `AwardRealityProfile` Pydantic models with `verified_by="UNVERIFIED"` and `needs_verification=True` provenance: difficulty rating (`EXTREME` / `HIGH` / `MODERATE` / `ACCESSIBLE`), calendar open windows, exact drop timestamps, partner lag notes, Business saver capacity, family-of-4 feasibility, integer `child_discount_bp`, sniping warnings, pricing/operational traps, practical workarounds, and blunt reality checks.
   - Implements deterministic 2026 Dead-Route & Hype-Trap Detector (`check_deprecated_or_blocked_path`): blocks terminated US bank paths (`chase-ur -> emirates-skywards`, `amex-mr-us -> etihad-guest`), Star Alliance Lufthansa/SWISS First cutoff, and status-locked Emirates First, while flagging high-impact 2026 operational/pricing traps (Flying Blue Business Light, Virgin Atlantic fee hikes, Etihad 72h freeze, Qatar My List locks, JAL <20s drops + 60d account lock, AA phantom glitches).

2. **Family-of-4 Feasibility, Child Discounts & Concierge Integration**
   - Extended `DealFinderRequest`, `RankedPointDeal`, `AdvisorDealsRequest`, and `ConciergeIntent` additively with `travelers` and `child_travelers_2_to_11`.
   - `find_best_point_deals` computes exact integer 25% child discounts for ages 2–11 on Flying Blue (`(miles_per_adult * 7500) // 10_000`), excludes deprecated/blocked paths, attaches `reality_profile`, and emits `FAMILY_SEAT_SCARCITY` warnings on single-group-unfriendly programs when `travelers >= 3` in Business.
   - Concierge and `scripts/ask_tripwise.py` parse family traveler/kid counts and surface reality difficulty badges, T-open drop times, and 2026 warnings while preserving `verify_numeric_groundedness`.

3. **Human-Approval Card-Radar Applier (`backend/scripts/review_card_radar.py`)**
   - Reads Card-Radar proposal JSONs in `--dry-run` preview mode (zero writes) or `--apply --card-bank PATH` with mandatory per-proposal interactive `y/n` approval:
     - Approved `transfer_bonus` proposals upsert into `transfer_bonuses` with `verified_by="HUMAN_APPROVED"` and `needs_verification=0` plus an immutable JSONL approval log.
     - Approved non-bonus proposals log curator review notes to `approved_notes.jsonl`.

4. **Long-Trip Planner Budget (`backend/agents/config.yaml`) & OpenAPI Sync**
   - Bumped `llm.planner.max_tokens` and `anthropic.planner.max_tokens` from `2048` to `4096` for 2-week family itineraries.
   - Synchronized `contract/openapi.json` and `frontend/src/lib/api/generated/` without modifying frontend UI components.

## Remaining Limitations

- All 16 `AwardRealityProfile` records carry `UNVERIFIED` provenance (`needs_verification=True`); exact drop timing, fee schedules, and seat caps still require verification against live booking screens before transferring points.
- Card-Radar interactive `--apply` requires human operator confirmation per proposal and was exercised cleanly on `tmp_path` SQLite fixtures (and `--dry-run` against local `2026-11-28.json` proposals).
