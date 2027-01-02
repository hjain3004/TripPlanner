# Cardinerary customer-facing branding

**Baseline:** `80a582bb4819f951ea3740294ca25d954a92d838` (main). **Status:** local behavior verified; full backend gate pending. No deployment or production verification.

The public name is Cardinerary in navigation, page titles, journey descriptions, profile and account text, plan guidance, attribution labels, and newly downloaded account-export filenames. Existing technical environment names, paths, service IDs, financial calculations, seeds and golden values are unchanged. Historical saved free text is not rewritten; a saved older report may retain its original wording.

Offline checks: frontend TypeScript and all Vitest tests passed; ESLint completed with zero errors and 15 warnings; token lint and emitted-class checks passed; production frontend build passed; deterministic OpenAPI/client drift check passed. Focused backend account/privacy, awards and reporting tests passed with local SQLite and task-local dependencies. Local browser checks used mock API data and blocked external network. Desktop and mobile landing, account and sign-in cases passed. One wallet review assertion failed on both widths because it expected an internal program ID while the page displays the program name; the same failure was reproduced on unchanged baseline `80a582b`. The test now asserts the displayed balance and program name, and the complete affected wallet spec passes at both widths. Screenshots are in `/private/tmp/cardinerary-branding-desktop.png` and `/private/tmp/cardinerary-branding-mobile.png`.

**Proposed PR title:** `feat: use Cardinerary across customer-facing surfaces`

**Proposed PR description:** Replace the former TripWise name in visible application text and new account-export filenames. Keep internal configuration, storage and deployment identifiers unchanged. Includes an independently reproduced correction to a stale wallet browser assertion. Verify the production build, frontend type and unit checks, local desktop/mobile mock browser tests and contract drift before merging.

The screenshot-writing Playwright spec produced fresh captures in `/private/tmp/cardinerary-generated-captures/`. The tracked reference images were preserved because the offline captures do not include the original live map background; they were not silently replaced by degraded images.
