# Firecrawl Financial Ingestion Upgrade Report

Branch: `feat/firecrawl-ingestion-upgrade` (based on `origin/main` `df855f6`).
Nothing in this upgrade approves a real financial fact, confirms an origin, publishes a real offer, mutates repository seeds/catalogs, or activates unattended live collection. Private captures, responses, databases, and logs stay outside Git.

## 1. What an operator can now do

All entry points reuse the existing CLI (`python -m ingestion.review_server <command>` from `backend/`), SQLite store, content-addressed artifact store, review queue, and publication/rollback workflow:

- **Reuse existing Card-Radar newsletter digests as attributed discovery leads:**
  ```bash
  python -m ingestion.review_server import-newsletter-leads \
    --data-dir <private-data-dir> \
    --proposals-file ~/tripwise-ingestion-data/card-radar-proposals/2026-12-10.json
  python -m ingestion.review_server list-leads --data-dir <private-data-dir>
  python -m ingestion.review_server promote-lead \
    --data-dir <private-data-dir> --lead-id <nl-id> --curator-id <curator> \
    --source-policy <policies.yaml> --row-id <card-id> \
    --backend firecrawl_local --page-kind offer_page --allow-existing-row \
    --out <promoted-watchlist.yaml>
  ```
- **Run 0-credit local recurring change checks via Firecrawl Local (`FIRECRAWL_CLOUD=off`) and spend hosted extraction credits only on real term changes:**
  ```bash
  FIRECRAWL_CLOUD=off firecrawl-local serve
  python -m ingestion.review_server acquire \
    --data-dir <private-data-dir> --source-policy <policies.yaml> \
    --watch-target <watchlist.yaml> --target-id <target-id> \
    --welcome-targets <welcome-targets.yaml> \
    --firecrawl-local --firecrawl-local-url http://127.0.0.1:3002 \
    --robots-file <robots.txt> --client-event-id <event-id> \
    --per-request-credits 5 --per-run-credits 12 --per-month-credits 60
  ```
  The scheduler wrapper (`deploy/recurring-ingestion/run.sh` + `deploy/recurring-ingestion/recurring.env.example`) stays **offline by default** and supports opt-in `TRIPWISE_RECURRING_FIRECRAWL_LOCAL=1` with `export FIRECRAWL_CLOUD=off`, mandatory `TRIPWISE_RECURRING_ROBOTS_FILE`, and `--disable-hosted-extraction` by default unless `TRIPWISE_RECURRING_LIVE=1` is also enabled.
- **Selectively parse difficult multi-card issuer PDFs via Firecrawl `POST /v2/parse` with column-grounded table verification and explicit truncation tracking:**
  ```bash
  python -m ingestion.review_server parse-pdf \
    --data-dir <private-data-dir> --pdf <retained-issuer.pdf> \
    --source-policy <pdf-policy.yaml> --watch-target <pdf-target.yaml> \
    --client-event-id <event-id> --max-pages 2 --mode auto \
    --live-firecrawl --confirm-no-overage --retain-responses-dir <private-retain-dir> \
    --lifetime-credits 500 --opening-credits-used 67
  python -m ingestion.review_server stage-capture \
    --data-dir <private-data-dir> --existing-snapshot-id <snapshot-id> \
    --source-policy <pdf-policy.yaml> --watch-target <pdf-target.yaml> \
    --extraction <extraction.json>
  ```

## 2. Newsletter integration found and exercised

- **Existing collector found:** The external scheduled Gmail automation (`Daily TripWise Card-Radar Digest`) writes daily JSON + Markdown proposal digests into `~/tripwise-ingestion-data/card-radar-proposals/YYYY-MM-DD.json` (`2026-11-28` through `2026-12-10` present on disk), paired with the repository's existing human-review bridge `backend/scripts/review_card_radar.py`. No new Gmail/IMAP integration or OAuth app was created, and no emails were sent or modified.
- **What was exercised:**
  - **Genuine retained digest:** Imported `~/tripwise-ingestion-data/card-radar-proposals/2026-12-10.json` (24 unverified proposals from 17 emails) via `import-newsletter-leads` into SQLite (`24 stored`, preserving `source_email_id`, `source_sender`, `source_subject`, `message_date`, `exact_quote`, and `linked_url`). Re-importing the exact same file deduplicated all 24 (`stored: 0`, `duplicate_message: 24`). Live mailbox collection was not re-run during this upgrade task.
  - **Attribution separation & promotion:** Newsletter claims remain stored on `DiscoveryCandidate` attributed to the newsletter; aggregator/blog/tracking/sender domains are kept in `linked_url` and blocked from `issuer_url_to_verify`. Promoting a permitted official issuer URL via `promote-lead` creates a separately attributed issuer `WatchTarget`; failed fetches of the linked issuer page leave both the newsletter lead and any prior retained issuer snapshots intact.

## 3. Local versus cloud execution

- **Explicit seam, no silent switching:** Existing `firecrawl`, `local`, and `manual` targets remain untouched. Only targets explicitly configured with `backend: firecrawl_local` route change checks through `FirecrawlLocalTransport` + `FirecrawlLocalBackend`.
- **Hardened local guarantees:**
  - `FirecrawlLocalTransport` accepts only `http` loopback origins (`127.0.0.1`, `localhost`, `[::1]`) with `follow_redirects=False` and `trust_env=False` (preventing proxy hijacking of loopback calls), refuses `json_extraction` payloads, never reads `FIRECRAWL_API_KEY`, and rejects responses carrying `source: "firecrawl-cloud"` or `blocked: true`.
  - `local_server_env()` prepares an environment with `FIRECRAWL_CLOUD=off` and strips `FIRECRAWL_API_KEY`; it does not change an independently launched server. The server configuration must be established separately.
  - `DurableAcquisitionService` fails closed (`state="blocked"`, 0 cloud calls, 0 credits) if `local_transport` is absent, never falls back silently to cloud on local failure unless `allow_cloud_check_fallback=True` is explicitly configured (which routes through `DurableAcquisitionControl` with durable budget reservation), and settles 0 cloud credits on local checks even on error responses.
  - Offline `--robots-file` preflight is mandatory for `--firecrawl-local`, matching `--live-firecrawl`.
- **Snapshot & quote separation + cross-engine stability:**
  - Local captures store `evidence_fidelity="local_rendered_html"` with `:firecrawl_local:` namespaced `snapshot_id`s, distinct from hosted `provider_rendered_html` snapshots even on identical HTML bytes.
  - `relevant_digest()` normalizes trivial markdown/dash formatting differences while preserving all numbers, currencies, and terms so switching engines does not cause false changes.
  - When a local check detects a real term change and hosted extraction runs, every extracted quote binds strictly to the hosted extraction capture (never to the earlier local snapshot).
- **Historical environment note:** The initial upgrade had no installed Local binary and used a compatible loopback test server. The later actual-binary execution is recorded below; the original test-server evidence is not live-binary evidence.

## 4. Alexandria providers inspected and disposition

- **Inspection method (0 credits spent):** Verified Firecrawl's Alexandria catalog via free tools-only `/v2/search` (`sources: ["alexandria"]`, 7 targeted queries across US/India/UAE cards, issuer fees/terms, and loyalty transfer partners/bonuses) plus exhaustive `firecrawl/find-tools` browsing across all **125** `finance` providers and `coverage: ["IN", "AE"]` (`catalogueVersion: sha256:b1d0b2a38d0829192474ccba96d1de802f86f64c33afaf367226a7beeb15b48f`). Verified live credit usage (`1,275` before and `1,275` after).
- **Providers inspected:**
  - `cardrates-com` (the only credit-card provider in the catalog): 8 tools at **5 credits each** (`get_card_details`, `search_cards`, etc.). Third-party US editorial/affiliate review aggregator (not an official issuer), zero India/UAE card coverage, zero loyalty transfer-partner/ratio/bonus coverage, no structured issuer-fact provenance, and requires accepting third-party aggregator coverage.
  - `coverage: ["IN", "AE"]`: returned only `services-ecourts-gov-in`. India/UAE search queries returned only retail, real-estate, and stock-market providers.
  - Travel providers (`ihg-com`, `alaskaair-com`, `prioritypass-com`, `expedia-com`, `fiber-ai`): booking, hotel search, or lounge lookup tools only — no loyalty transfer-partner ratios or temporary transfer bonuses.
- **Disposition — negative (no runtime integration):** No Alexandria provider meets TripWise's official-issuer, geographic (US/IN/UAE), or loyalty-transfer-rule requirements. Runtime Alexandria integration is intentionally left absent with zero unused abstractions or broadened permissions.

## 5. PDF improvements and demonstrated limits

- **Verified endpoint & billing:** `POST https://api.firecrawl.dev/v2/parse` charges **1 credit per parsed PDF page**; `pages: true`, `blocks: true`, and `pageMarkers: true` add 0 extra credits (verified both in Firecrawl billing/parse docs and by live charge).
- **Live demonstration on genuine difficult multi-card issuer PDF:**
  - Input: `~/tripwise-ingestion-data/manual-downloads/uae/kfs-credit-cards.pdf` (HSBC UAE 10-page Key Fact Statement, `sha256: 034fb362...ecde8`). Under plain local text extraction, Page 2's 4-card tariff table collapses adjacent columns into a single garbled line (`AED 1,000 (AED AED 299 (AED AED 2,500(AED AED 1,000 (AED`).
  - Parsed Pages 1–2 live (`--max-pages 2 --mode auto`, **2 credits**): Firecrawl returned structured HTML `<table>` blocks (`p2.b2`, `p2.b8`) cleanly separating all 4 cards (`HSBC Cash+` AED 1,000, `HSBC Live+` AED 299, `HSBC Emirates Skywards Infinite` AED 2,500, `HSBC Emirates Skywards Signature` AED 1,000) and preserving `<td colspan="4">` shared rows (e.g., `2% (2.1% Inclusive of VAT)` FX fee).
  - Original PDF bytes/hash (`034fb362...`) are stored separately from the parser envelope (`tripwise.firecrawl-pdf-parse/v1`, `sha256: 7a3fecd2...`).
  - Truncation was explicitly recorded (`num_pages_parsed: 2`, `total_pages: 10`, `truncated: true`).
  - `verify_evidence_span()` + `verify_pdf_table_cell()` verified `HSBC Live+` -> `AED 299 (AED 313.95 inclusive of VAT)` on Page 2 (`p2.b2`), refused the adjacent column's `AED 2,500 (AED 2,625 inclusive of VAT)`, refused ambiguous column prefixes (`HSBC Emirates Skywards` matching 2 columns), refused wrong pages, and refused spans citing incomplete pages or out-of-page offsets.
- **Preserved local path & limits:** Existing local PDF extraction (`ingestion/pdf_isolation.py` + `ingestion/pdf_worker.py` — a killable child process under a deadline, **not** an OS sandbox) remains untouched for routine PDFs; hosted `/v2/parse` is opt-in and bounded by `--max-pages` and `DurableAcquisitionControl`. Complex nested tables or malformed PDFs without clean table markup still fall back to explicit curator review rather than guessing.

## 6. Exact additional credits used and reconciled remaining allowance

- **Before this upgrade (reconciled from `~/tripwise-ingestion-data/recurring-live-acceptance-20261126/data/ingestion.sqlite`):**
  - `lifetime_cap`: **500**
  - `opening_used`: **67**, `tracked_used`: **14** across 6 completed requests (`0` `dispatching`, `0` `needs_reconciliation`)
  - **Total used before upgrade:** **81 / 500** (**419 remaining**)
  - Live Firecrawl team balance (`GET /v2/team/credit-usage`): **1,275** remaining (billing cycle `2026-12-06` to `2027-01-06`).
- **Additional credits spent in this upgrade (task cap: 20):**
  - Alexandria tools-only discovery & exhaustive catalog inspection: **0 credits**
  - Live Firecrawl `POST /v2/parse` on `kfs-credit-cards.pdf` (`maxPages: 2`, `request_id: pdfparse:hsbc-uae-kfs-pdf-v1:ec6bdcd0666e1499`): **2 credits** (complete verbatim response retained privately at `~/tripwise-ingestion-data/firecrawl-upgrade-acceptance-20261214/retained-responses/`, mode `0600`)
  - All other acceptance & regression runs: **0 credits** (retained captures + loopback HTTP test server)
  - Paid Anthropic/OpenAI/LLM calls: **0**
- **Reconciled balance after upgrade:**
  - **Additional credits used:** **2 of 20** task cap
  - **Authoritative lifetime ledger (`~/tripwise-ingestion-data/firecrawl-upgrade-acceptance-20261214/data/ingestion.sqlite`):** **83 / 500 used, 417 remaining** (`0` `dispatching`, `0` `needs_reconciliation`)
  - **Live Firecrawl team balance (`GET /v2/team/credit-usage`):** **1,273** remaining (exact `-2` delta matching `creditsUsed: 2`).

## 7. Real versus recorded versus synthetic evidence

| Capability | Evidence class | Source / workspace |
|---|---|---|
| Card-Radar newsletter import & dedup | **Real retained digest** (live Gmail collector not re-run) | `~/tripwise-ingestion-data/card-radar-proposals/2026-12-10.json` -> `firecrawl-upgrade-acceptance-20261214/data/ingestion.sqlite` |
| HSBC UAE multi-card KFS PDF parse (Pages 1–2 of 10) | **Real live Firecrawl `/v2/parse` call (2 credits)** on retained issuer PDF | `~/tripwise-ingestion-data/manual-downloads/uae/kfs-credit-cards.pdf` + `retained-responses/20261214T234241880364-31b8d72f462b.parse-response.json` |
| Alexandria catalog coverage & `cardrates-com` contract | **Real live tools-only API inspection (0 credits)** | Firecrawl `/v2/search` (`alexandria`) & `firecrawl/find-tools` |
| Firecrawl Local loopback transport, unchanged skip, failure preservation, change -> hosted quote binding | **Loopback local-API test server + synthetic HTML/JSON captures (0 credits)** | `evals/test_firecrawl_ingestion_upgrade.py` & `firecrawl-upgrade-acceptance-20261214/synthetic-acceptance-data/` |
| Newsletter promotion -> approval -> publication -> welcome catalog reload -> rollback | **Synthetic curator & synthetic offer only (0 real facts approved or published)** | `evals/test_firecrawl_ingestion_upgrade.py` & `firecrawl-upgrade-acceptance-20261214/synthetic-published-catalog/` |

## 8. Unresolved limitations

1. Local binary acceptance is limited to the observed Axis page, version and configuration recorded below. A Local response cannot itself prove how an independently running server is configured; operators must establish cloud-off and private-target settings for the actual server process.
2. The Gmail Card-Radar collector runs outside Git; this repo consumes its JSON output contract without managing mailbox credentials or schedule.
3. No Alexandria provider currently offers issuer-backed credit-card terms or loyalty transfer partner/bonus data across US/India/UAE; re-evaluating Alexandria in the future requires inspecting new issuer/official providers under the same tools-only contract gate.
4. Firecrawl `/v2/parse` costs 1 credit per parsed PDF page, so multi-page issuer PDFs should remain selectively bounded via `--max-pages` and retained once per PDF SHA-256.
5. Unattended live recurring collection remains disabled by default; enabling live spending requires explicit owner opt-in in the private env file outside Git.


## 9. Actual Local binary acceptance and review follow-up — 2026-12-18

**Implementation acceptance:** `make seed` and the unchanged full `make gate` passed on clean commit `dc87590`; the gate reported `GOLDENS_OK`, `CONTRACT_OK`, `BRIEFS_IDENTICAL`, `TREE_CLEAN` and `GATE PASSED`. The final report commit requires the same clean-tree gate before landing. `origin/main` was `df855f6b6d426228447ca0edab957e825caa1779`, an ancestor of the starting upgrade head `86e8dce2c3359dde4aabb4ef0286f55f77800edc`. The existing upgrade worktree was clean before this follow-up; no other worktree was modified.

The official `firecrawl-local` crate **0.1.1** was installed using isolated Rust 1.100.1 with `cargo install firecrawl-local --locked --root <task-owned-install>`. The task-owned server was started as `env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin FIRECRAWL_CLOUD=off FIRECRAWL_LOCAL_HOME=<task-owned-state> FIRECRAWL_CLI_CREDENTIALS=<nonexistent-task-path> FIRECRAWL_CHROME_PATH=<installed-chrome> firecrawl-local serve --host 127.0.0.1 --port 30182`. It reported cloud off; listener inspection showed loopback only; an attempted loopback target was refused as `BLOCKED_TARGET`. No credentials or proxy settings were inherited. The server has been stopped.

The real operator `acquire` command used the previously approved Axis Atlas issuer policy and target, freshly retrieved robots rules, `--firecrawl-local --firecrawl-local-url http://127.0.0.1:30182 --disable-firecrawl --disable-hosted-extraction`, and an isolated private backup of the existing ledger and artifacts. It returned a real `local_rendered_html` snapshot and a retained provider envelope, with zero hosted calls or credits. A repeat yielded identical normalized and raw hashes and no hosted extraction. Because this new local target has no completed extraction checkpoint, both checks correctly remain `extraction_pending`; the unchanged-after-completed-extraction decision is covered separately by the offline workflow regression. The older hosted capture and the real Local capture differ in relevant content: the current page adds a dated terms-update notice. Therefore their differing digests are not evidence of a formatting-only defect; formatting-only equivalence is separately covered by the offline regression. After the server was stopped, an operator request returned a typed failure and preserved earlier snapshots and audit history. Reopening the private SQLite backup retained requests, snapshots, newsletter leads and accounting.

The genuine retained Card-Radar digest was imported through the CLI and its repeat deduplicated; no mailbox was contacted. The available genuine digest did not contain an Axis issuer link eligible for promotion under the approved Axis policy. Promotion, attribution preservation after failure, and the synthetic curator/offer approval → publication → catalog reload → rollback workflow were exercised by the existing offline CLI regression; this is synthetic evidence, not a real financial approval. The genuine retained HSBC UAE response was replayed through `parse-pdf --retained-parse-response`; original PDF and response hashes matched the retained request metadata, and the result remained explicitly partial (2 of 10 pages). Actual table evidence accepted the intended Live+ fee, rejected the neighboring fee and rejected an ambiguous column label.

The single independent review identified: (1) retained PDF responses were not bound to the original PDF or retained response bytes; (2) Local responses without a source marker could be recorded with unsupported local/cloud-off provenance; (3) distinct newsletter messages could be discarded when their issuer URL was already watched. Focused regressions reproduced each issue. The fixes bind retained PDF replay to both hashes, fail closed on an unmarked Local response and avoid asserting the configuration of a separate server, and retain distinct attributed messages while reporting repeated URLs. Existing historical snapshots remain immutable. Focused ingestion workflow, strict ingestion typing and lint passed after the fixes.

No additional hosted calls or paid model calls were made. Read-only inspection of the original recorded ledger found a lifetime cap of 500, opening usage 67, completed recorded charges 16, and no outstanding/uncertain requests: **83 recorded used and 417 remaining**. The continuation used **0 additional credits**; the original 20-credit upgrade ceiling has **18 nominally remaining**, subject to any usage outside that ledger. The provider account balance was not re-queried during this no-hosted-call continuation. No real offer was approved, origin-confirmed or published.
