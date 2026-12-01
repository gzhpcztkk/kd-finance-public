# Emotion recovery and clean presentation implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development for implementation and requesting-code-review for independent review. User approved this scope on 2026-10-27.

**Goal:** Recover bounded three-day market reads and simplify every V2 page without hiding missing/stale data or changing trading eligibility.

**Architecture:** Keep the existing read-only gateway and API schemas. Optimize the emotion adapter's repeated reference/history reads with bounded, validated caching and budget-aware fetching. Replace front-end provenance/debug displays with human-readable dates and availability. Preserve provenance, methodology, permission/cancellation gates and evidence checks in the API/model.

**Tech Stack:** Python unittest, Node CJS/node:test, React/TypeScript/Vitest, Vite.

## Approved spec and constraints

- No new data provider, account, secret, tunnel, schedule, trading action or external publication permission.
- Maintain 12-second worker deadline and existing global/provider concurrency caps; no unbounded retry or parallel fanout.
- Dates come from verified completed sessions, not fetch time. Cache misses/expired/invalid records never become zero values or verified cycle results.
- User-facing pages hide supplier names, provenance tables, channel/method IDs, raw error codes and engineering notes. Keep original news/filing links, measurement definitions, dates, gaps, conflict/retained-snapshot warnings and readonly/risk boundaries.
- Separate money-flow series by understandable numbered definitions, never combine values from different methodologies.
- Existing checkout `codex/a-share-cockpit-v2` is the suitable implementation branch; preserve its untracked candidate build. Do not stage or commit the parent financial workspace.

## Task 1 — bounded emotion fetching/cache

Files: `data_sources/cockpit_emotion.py`, a small dedicated cache module if needed, `tests/test_cockpit_emotion.py`, dedicated cache tests; Node research files only when essential to bounded scheduling.

- [x] Capture sequential timing. 15 reads consumed 11209ms; final older daily/limit calls exhausted budget.
- [x] Add failing tests for retained validated historical reads, expiry/date rollover, corrupt cache, partial failure, bounded reads and no false complete result.
- [x] Implement minimal request-driven cache; no autonomous refresh. Validate cached envelopes exactly as network responses. Preserve original effective dates. Fail closed on unsafe paths or corrupt records; use restrictive permissions and atomic bounded writes if persistent.
- [x] Run emotion, cache and adapter tests. Verify cold/warm actual reads without logging credentials/raw URLs. Do not claim cycle completion where limit pool contradictions remain.

## Task 2 — presentation only

Files: `src/kd/shared.tsx`, `src/kd/stock/{EmotionPanel,SourcePanel,panelShared,FlowPanel,Workspace,EvidencePanel}.tsx`, other V2 page presentation as needed, corresponding `*.test.tsx`.

- [x] Add failing render tests: `expect(html).not.toMatch(/Tushare|Eastmoney|tushare-emotion|TIMEOUT|emotion-diagnostic-v1/)`; assert date, stale, unavailable and conflict text remains.
- [x] Replace verbose emotion debug UI with conclusion, dated daily facts, compact gaps and collapsed metric details. Remove provenance display from shared panels across pages. Keep API/model fields intact.
- [x] Update assertions tied specifically to intentionally removed provenance copy; retain/adapt assertions protecting data safety. Run all Vitest and Node tests.

## Task 3 — independent review and release

- [x] Spec compliance review, then code quality/Python review. Fix important findings and rerun tests.
- [x] Build candidate: `VITE_KD_BASE=/v2 npm run build -- --outDir dist-research-candidate` (never overwrite live dist during initial testing).
- [x] Verify candidate desktop and mobile, missing/partial states, readonly HTTP guards. Back up exact current dist before replacement. Restart only `gui/501/cc.kd.cockpit.v2` if needed; leave V1, bridge, tunnel and Site identity untouched.
- [ ] Verify actual authenticated online `/v2/`, record screenshot and limits, test cold/warm emotion and data-date semantics.
- [x] Record test counts, live observation and rollback location; user receives same entrance and honest unresolved data limits.

## Release evidence — 2026-10-27, Asia/Shanghai

- Final tests: 194 Vitest + 162 Node + 94 Python, all passed; TypeScript/Vite candidate build passed. Independent spec, UI quality and Python reviews approved after fixing oversized-integer corrupt-cache fallback.
- Real isolated cold: 10068ms / 15 serial upstream reads; full warm: 716ms / zero upstream reads. Slow-source experiment retained successful components and recovered missing dates on the next request. These are observations, not a latency guarantee.
- Three completed sessions: October 22, 23, 26. October 22/26 still have down-limit disagreements; October 23 actual-limit coverage incomplete; prior baskets consequently unavailable. Cycle remains unconfirmed. No new source, trading eligibility or deadline changes.
- Candidate desktop 1280×720 and mobile 390×844 visually inspected; mobile document width and scroll width both 390. Three dates, concise gaps and bottom navigation render correctly. Raw data-mode identifiers translated.
- Live dist now serves `index-McxGxfcX.js`; exact previous dist backed up at `/Users/local-user/Documents/金融/apps/.a-share-cockpit-v2-dist-pre-emotion-20261027-1230`. Old hashed files retained for already-open clients. Only V2 launch service restarted.
- Production localhost HTML 200/new hash/no-store; POST research endpoint 405; actual market GET 1107ms, partial, asOf 2026-10-26 and three days. Authenticated external bridge HTML and new JS both 200.
- Sites production logs confirm authenticated `/v2/`, new JS, CSS, market/emotion/health/news requests all HTTP 200; latest 15-minute errors query empty. No Site source/env/access changes or redeployment needed: existing proxy forwards the changed V2 runtime.
- **Verification limit:** repeated private-Site browser accessibility/screenshot operations timed out despite successful page/API requests in production logs. Local responsive visual QA passed, but the final authenticated online screenshot was not obtained. Do not call this a fully completed end-to-end visual acceptance.
- Branch and working changes retained locally; no parent-workspace staging, push, merge, PR, account or scheduling action.
- Published runtime (localhost 8879) mobile proof saved to `/Users/local-user/Documents/金融/apps/a-share-cockpit-cloud/acceptance-emotion-mobile-20261027.png`; this is not an external authenticated screenshot.

## Authorized continuation — conflict resolution

User subsequently requested resolving remaining conflicts/missing values and completing mobile online acceptance. The v2 methodology now independently verifies omitted D-pool members through the already available Tencent raw daily channel, handles exact BSE listing-day no-limit sentinels, and strictly verifies suspension gaps. Three completed dates now pass. A fully verified mixed signal is distinguished from missing evidence without changing cycle thresholds.

Latest tests: 196 Vitest / 163 Node / 99 Python; independent Python and schema/UI reviews passed. Final production asset `/v2/assets/index-CAMK5ALe.js`; external bridge HTML/asset/API verified. Local production responsive checks at 360/390/430px passed. Authenticated online visual acceptance remains unverified because browser operations time out; awaiting actual phone screenshot. Full evidence and remaining limits: `/Users/local-user/Documents/金融/docs/cockpit-emotion-conflicts-2026-10-27.md`.

### Subsequent user-device evidence

KD supplied the requested phone screenshot (screen time 13:10). The emotion card shows all three dates complete, the expected mixed-signal explanation and matching latest completed-day metrics; visible mobile layout and bottom navigation are intact. Emotion-region online visual acceptance is now passed based on user-supplied evidence. This does not certify unseen interactions, refresh/date rollover, all pages or still-unverified intraday pool timestamps. Screenshot path and exact acceptance limits are recorded in the detailed evidence document above. No code or runtime changes were made for this acceptance update.
