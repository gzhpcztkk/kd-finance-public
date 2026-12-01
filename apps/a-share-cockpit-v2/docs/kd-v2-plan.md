# KD V2 implementation plan

**Goal:** Deliver an isolated, source-backed responsive candidate with original research capabilities and the KD review workflow. No trading or source-system writes.

**Architecture:** Existing upstream React panels + `server/kd-readonly.cjs` gateway + existing loopback Python market API. Upstream source factories are reused only without their original server startup side effects.

## Task 1 — bounded readonly gateway

Files: `server/kd-readonly.cjs`, `server/kd-providers.cjs`, `server/kd-readonly.test.cjs`, `server/kd-providers.test.cjs`, `package.json`.

Write failing node:test cases first for non-GET rejection, whitelist, input caps, static traversal, source failure, metadata and no startup writes. Implement independent loopback port 8879 server with dependency injection, allowlisted original GET provider routes and direct existing `/api/cockpit/market` and `/api/cockpit/health` forwarding. News exposes per-item source, publication time and safe canonical link; unknown source time stays null. Unsupported provider routes return explicit unavailable, never fake zero. No timers, process environment secret loading, filesystem persistence or upstream index import. Run `node --test server/kd-*.test.cjs`. Spec review, then code review before task 2.

## Task 2 — dual-device research interface

Files: `src/kd/{Cockpit,MarketOverview,ReviewWorkspace,NewsWorkspace,ResearchWorkspace}.tsx`, `src/kd/{model,model.test}.ts`, `src/kd/cockpit.css`, `src/App.tsx`, `src/main.tsx`, `index.html`, `vite.config.ts`.

Write failing tests for navigation, missing-data semantics, review coverage and source times. Implement the five confirmed views with upstream panels and current shared market endpoint. Preserve original secondary dashboards at their existing paths. Display full review structure with three conditional scripts and explicit pending evidence, plus reviewed historical archive only if it can be safely curated. Never automatically call a ranking a mainline/leader or claim a generated review is complete. Remove auto tracking and service worker registration in this isolated version. Responsive CSS supports small phones and large desktops without separate datasets. `npm test`, `npm run build`, inspect browser paths and narrow/wide layouts. Spec review, then code review.

## Task 3 — private side-by-side access, acceptance and handoff

Files: `docs/kd-v2-acceptance.md`; existing cloud bridge and Sites proxy modules/tests in sibling `a-share-cockpit-cloud`. After local UI gates pass, add explicit `/v2` namespace to the existing owner-private Site, forwarding only V2 static assets/SPA and readonly allowlisted API routes to loopback 8879. Keep all root V1 routes and data unchanged. Do not create a second Site, change audience, expose keys, add schedules or tunnel 8879 directly. Prefix-safe frontend build must share the exact same authored UI as local preview. Test authentication, namespace isolation, unknown/encoded paths, headers/MIME, safe error handling, V1 regression and actual deployed V2 bootstrap/deep links. Source helper and private publication preserve existing Site identity. Old live root remains V1; V2 is an additional acceptance path, not a silent cutover.

Start only the new readonly entry, verify it does not change V1, test representative actual sources and all five navigation/deep links. Record source coverage, tests, rendered inspection, actual-device and deployment gaps distinctly. Open local preview and subsequently the verified private V2 URL; do not call emulated mobile layout an actual phone test.
