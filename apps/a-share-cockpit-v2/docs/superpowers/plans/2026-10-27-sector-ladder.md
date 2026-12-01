# Sector flow and ladder implementation plan

> Execute the approved design with test-first changes and separate specification/quality review. Reuse the existing dirty feature checkout; do not blanket-commit previous work, copy credentials, change Site access or create a new deployment identity.

**Goal:** Interactive industry flow ranking and a dated, evidence-qualified limit-up ladder, readonly on desktop and mobile.

**Architecture:** Industry rows remain their original dated universe; pure sorting/search never converts missing values to zero. Selection opens the exact same industry code's membership where independently supported; never join THS and Tencent boards by name. Existing current pool parsing preserves validated ladder fields. Existing completed-day research exposes the full verified ladder separately from its five-stock basket. New presentation composes these without changing the emotion classifier.

**Stack:** Python unittest, React/TypeScript/Vitest, Node test, existing readonly gateways, Vite.

## Tasks

Execution status (2026-10-27 16:13): implementation, reviews, 607 tests, responsive browser QA and original private deployment completed. Detailed evidence and rollback limits: workspace `docs/cockpit-sector-ladder-2026-10-27.md`. Original task checklist below is retained as the planning baseline; real-phone online visual acceptance remains pending because the private Site browser reader timed out. Transition rates deliberately remain unavailable without next-day eligibility evidence.

- [ ] Backend TDD: add numeric/date/identity tests for pool height (`lbc` only, not days/boards), industry, first/last seal time, broken count. Keep unknowns null. Expose full close ladder only when existing actual-limit/identity checks agree. Preserve basket top five. Strictly validate optional added closed ladder across Node schema; old payload without ladder remains usable only for old emotion, not fabricated ladder.
- [ ] Exact industry membership: validate `######.TI` through a bounded read-only existing-provider query; reject malformed IDs, records and responses. Return member stock identity/name and explicit snapshot/date limitation, no historical join. GET-only allowlist through existing authorities, no arbitrary URL or command args. If provider fails, selection retains industry detail and reports missing constituents.
- [ ] Frontend TDD pure selectors: immutable stable numeric sorting, missing last both directions, name/code search, exact code selection; snapshot ladder grouping first/2/3/4+ with numeric levels, strict missing/duplicate coverage gates; closed ladders independently verified; no intraday cycle label from unknown pool timestamps. Transition rates only for complete adjacent non-ST completed-day identities.
- [ ] UI: new IndustryPanel and LadderPanel, overview/mainline/review integration. Preserve existing styles, add bounded scrolling/table/card controls, explicit dates/scopes/partial counts, selected-member research action. No provider technical identifiers in default UI. Manual refresh only.
- [ ] Run red tests before corresponding implementations; targeted tests after each; full `npm test`, correct `/v2` build, relevant Python suites and diff checks before release.
- [ ] Spec review then Python/UI quality reviews; repair and re-test all blockers.
- [ ] Candidate read-only services at unused ports, desktop/mobile 360/390/430 and interaction tests. Verify real data not fixtures. Backup exact live artifacts before copying tested dist and restarting exact changed services. Confirm external HTML/assets/API and POST rejection. Preserve original private URL.
- [ ] Record release evidence, unresolved provider limitations and exact rollback paths. Save screenshots and stop owned previews. Do not claim real-device acceptance from viewport emulation or bypass private authentication.

## Test contracts

```ts
expect(sortIndustries([{netYi:null},{netYi:-2},{netYi:3}], 'net-desc').map(r=>r.netYi)).toEqual([3,-2,null]);
expect(sortIndustries([{netYi:null},{netYi:-2},{netYi:3}], 'net-asc').map(r=>r.netYi)).toEqual([-2,3,null]);
// Complete close ladder lengths must equal limitUp, max height match height;
// duplicate identities or missing height prevents topology/rate conclusions.
```

Execution commands: `npx vitest run src/kd/sector-ladder.test.tsx`; `python3 -m unittest tests.test_cockpit_market tests.test_cockpit_intraday tests.test_cockpit_emotion tests.test_cockpit_emotion_cache tests.test_cockpit_research`; `npm test`; `VITE_KD_BASE=/v2 npm run build -- --outDir dist-sector-candidate`. New backend test module names will be recorded with implementation evidence. API diagnostics print only public market fields/status, never credentials.
