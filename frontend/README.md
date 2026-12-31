# TripPlanner Frontend

Next.js 16 app powering the TripPlanner frontend.

## Environment matrix

| `NEXT_PUBLIC_API_MODE` | `NEXT_PUBLIC_API_BASE_URL` | What answers |
|---|---|---|
| not set, or `live` | `http://localhost:8000` in development, the deployed address otherwise | the real backend |
| `mock` | not used | invented answers in `src/mocks`, for tests only |

No made-up number may reach a person using the site (see "Real numbers only" in `CLAUDE.md`), so `mock` has to be asked
for by name. The browser tests do that themselves. For real prices, start the backend with `make dev-live`.

## Setup

```bash
npm install
npm run dev
```

Gates:

- `make gate-f1` — design tokens, contrast, types, build, e2e (primitives + aXe)
- `make gate-f2` — wizard e2e + contract tests
- `make gate-f3` — results page e2e + no-orphan-numbers + contract
- `make gate-f4` — bundle check + performance + regression on f1–f3
- `make gate-f1 gate-f2 gate-f3 gate-f4` — full frontend regression

See `Makefile` and `AGENTS.md` for details.
