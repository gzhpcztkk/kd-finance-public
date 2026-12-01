# Cockpit live quotes and health implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development for the isolated live collector; test-driven-development and requesting-code-review apply. Keep this unborn repository uncommitted; do not stage user data.

**Goal:** Add real source reads and independently timestamped data-health checks, without research, plan, simulation or account writes.

**Architecture:** Preserve historical snapshot and all existing identities. Add a read-only live endpoint backed by fixed-source, deadline-bounded workers and memory-only single-flight cache. An explicit live page consumes that response; original tabs remain historical. No live price is substituted into old E/I/S/T or eligibility.

**Tech Stack:** Existing React shared runtime, Python stdlib HTTP/service/process isolation, existing read-only source primitives, unittest and Node tests.

**Completion:** 2026-10-25. Implementation and scoped independent reviews completed. Final Python45/45 and Node16/16 passed; official build passed. Live HTTP probe and 56-file read-only hash invariant passed. Browser desktop/narrow view, source preview/copy, expiry, network-failure recovery and historical isolation verified. Full acceptance evidence and remaining live-session limitations: `docs/research/2026-10-25-cockpit-live-health-test.md`. Checklist below preserves the original implementation specification; no production session or strategy validation is implied.

## Approved continuation and implementation choices

KD explicitly approved the next stage: live quotes + health + read-only + tests. Keep layout stable; no new trade decisions or scheduled jobs. Prefer minimal live adapter over legacy scan endpoints (which can mutate simulation), and over changing shared data-source behavior for all callers.

Live scope: three indices (000001.SH,399001.SZ,399006.SZ) and three existing historical observation symbols (603919.SH,600584.SH,603186.SH), not a new screening recommendation. Health checks cover calendar, quotes, all-A breadth, industry funds, limit-up/down/failed-board pools. L2 remains unsupported. Do not certify a complete market review from partial health.

Each component returns status/source/checkedAt/fetchedAt/asOf/dataMode/stale/coverage/note/error/rows and named attempts where relevant. Null source timestamps stay unverified. Cache reuse never advances source/fetch timestamps. Failed refresh may retain last-good data only with explicit cached_stale warning. A market response is ok only if required components are verified usable; otherwise degraded/partial/unavailable.

Calendar is queried from existing authorized Tushare connection with no credential output. Weekend/holiday latest_close requires last completed session plus source date/time confirmation. Missing calendar cannot produce live/latest_close. Future timestamps invalid. Today before9:15, auction, continuous, lunch, close and weekend handled separately.

## Tasks

- [ ] Add failing collector tests: timestamp parser, unknown/malformed/future time, lunch/auction/weekend/holiday/calendar failure, missing quote, null pool, partial breadth, process timeout, cache reuse/stale fallback/concurrent refresh.
- [ ] Implement a_share_cockpit/market.py, market_time.py and market_worker.py (as needed), tests/test_cockpit_market.py. Public interface MarketService.get(refresh=True) returns JSON-safe envelope; injected collector/clock for tests; no import of stock_selector. Workers use -B and kill their own process groups on deadline, never expose raw errors/tokens.
- [ ] Integrate GET /api/cockpit/market; HEAD does not initiate source reads. Existing /health remains build health, not market health. Enforce same-origin/loopback guard, no arbitrary codes/URLs/query switches; no disk cache. Inject service in server tests without real network.
- [ ] Add live frontend helper tests for envelope/status validation, stale/error retention, missing fields and mode labels; implement LiveMarket.jsx and live.mjs. Manual refresh plus initial read, memory cache cooldown; no autonomous schedule.
- [ ] Register live tab and separate source inspection query IDs; preserve historical source rows, plan versions and presentation identity. Live rows and copied evidence must be the same response. Empty/loading/partial/failure states explicit. Health shows actual attempt time separately from source time and verified coverage.
- [ ] Run deterministic backend/frontend tests and actual network probe; verify business-file hashes unchanged. Record named source successes, failures and unverified timing; do not turn degraded returns into zeros.
- [ ] Independent spec then code/Python review; fix and recheck. Build, inspect desktop/narrow source/detail/refresh interactions, capture final preview; publish nowhere.
- [ ] Deliver README + test record + same localhost URL. State that weekend test does not validate a live continuous-session feed; simulated clock tests cover that branch, future-session manual acceptance remains distinct.

## Commands and assertions

```sh
python3 -B -m unittest discover -s tests -p 'test_cockpit*.py' -v
node --test apps/a-share-cockpit/src/content/dashboard/*.test.mjs
python3 -B -m a_share_cockpit.server --port 8876
```

Expected: every isolated test green; historical snapshot bytes and selected plan/watchlist/simulation hashes unchanged across live GETs. A failed component should return explicit unavailable/timeout with rows=[] or labeled memory fallback, never an invented successful dataset. Use official Data App build --separate-data and never modify protected runtime files.
