# A-share cockpit V1 implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development for the isolated server task and requesting-code-review for independent acceptance. No commits: this workspace has no initial commit and contains unrelated user data.

**Goal:** Deliver a local, read-only A-share research cockpit and test it before expanding scope.

**Architecture:** A shared React Data App presents a curated, dated historical snapshot. A separate Python standard-library server serves only compiled assets and the exact same compiled snapshot through a GET-only API. No imports or calls into the legacy scanner, simulation, account or plan-write paths.

**Tech Stack:** React/JSX protected runtime; CSS; Python HTTP server; unittest; Node tests; browser acceptance. The JSX starter replaces the proposed TypeScript/upstream UI transplant for this bounded prototype; upstream panel/linkage ideas are retained, not its data pipeline. No copied upstream code.

## Evidence and bounds

- Source: docs/daily-reviews/2026-10-23-1332-market-targets.md, historical research, not fresh market verification.
- Preserve 13:28 index, auction breadth, 13:28–29 pools and unknown industry source time separately.
- Three observe-only candidates, no invented scores or approvals. Record old invalidations independently.
- Industry panel is a seven-industry excerpt, not a full-market ranking or certified leader ladder.
- Exclude personal holdings/accounts. Missing turnover, L2 and net R stay unavailable.
- No live feeds, model changes, new plans, trades, scheduled refresh or public publication.
- Repository has no HEAD: a Git worktree cannot be created. Isolate implementation in new a_share_cockpit/ and apps/a-share-cockpit/; do not stage the workspace or overwrite existing applications.

## Task 1 — Evidence and frontend

- [x] Create reviewed snapshot with query-specific dates, source labels, definitions and limitations.
- [x] Use official Data App preparer; follow copied AGENTS.md; edit only allowed content.
- [x] Write failing Node tests for candidate filtering, cap of five, null handling and gross R validation; implement helpers.
- [x] Render market overview, industry comparison, candidates, evidence dialog (responsive replacement for side drawer), invalidation ledger and source health. Link industry→candidate filtering; reset and empty states.
- [x] Preserve source inspector and presentation controls; presentation editing is not research writing.

## Task 2 — Read-only service

- [x] Write unittest failures before implementation.
- [x] Implement a_share_cockpit/server.py and __init__.py; serve compiled dist only on 127.0.0.1, default port 8876.
- [x] GET /api/cockpit/snapshot returns manifest-selected compiled JSON; GET /api/cockpit/health returns bounded status. Only GET/HEAD; writes return 405.
- [x] Deny unknown APIs, traversal, escaped symlinks and directory listings. Never serve workspace source. Missing/corrupt builds return errors, no synthetic fallback.
- [x] Test integrity, missing/corrupt data, MIME, traversal, write rejection and unchanged files. Start with python3 -B -m a_share_cockpit.server.

## Task 3 — Acceptance and handoff

- [x] Build with --separate-data; run Node/Python tests; obtain independent spec and code reviews and fix findings.
- [x] Open compiled local preview; test desktop/narrow, sector→candidate→evidence, ledger, sources, empty/reset and reload.
- [x] Record tests/limitations in app README and docs/research/2026-10-25-cockpit-v1-test.md. Verify sampled original plans/simulation unchanged across reload/check.
- [x] Set buildStatus complete, rebuild, retain preview. Next phase waits for KD feedback before live integration.
