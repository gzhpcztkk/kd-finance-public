# Realtime Stock Selector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local A-share stock selector that applies KD/OpenClaw rules to live or clearly marked sample market data.

**Architecture:** A small Python standard-library web server exposes `/api/scan`, `/api/health`, and static files. A focused scoring engine turns market rows into explainable candidates, while a data provider isolates Tushare access and fallback sample data.

**Tech Stack:** Python 3, Tushare, Pandas-compatible row handling, standard-library `http.server`, vanilla HTML/CSS/JavaScript, `unittest`.

---

## File Structure

- Create `stock_selector/models.py`: dataclasses for candidates, scores, and scan results.
- Create `stock_selector/scoring.py`: KD/OpenClaw scoring rules.
- Create `stock_selector/data_provider.py`: watchlist data fetch and sample fallback.
- Create `stock_selector/records.py`: local scan record persistence.
- Create `stock_selector/server.py`: local HTTP API and static server.
- Create `stock_selector/static/index.html`: scanner UI.
- Create `stock_selector/static/styles.css`: workstation styling.
- Create `stock_selector/static/app.js`: UI data fetching and rendering.
- Create `tests/test_scoring.py`: scoring behavior tests.
- Create `tests/test_server.py`: API smoke tests.
- Create `.gitignore`: ignore generated cache and scan output.

## Tasks

### Task 1: Core Scoring

- [x] Create dataclasses in `stock_selector/models.py`.
- [x] Write tests in `tests/test_scoring.py` for leader, chase-risk, and sample-data scoring.
- [x] Implement `stock_selector/scoring.py`.
- [x] Run `python3 -m unittest tests.test_scoring`.

### Task 2: Data Provider And Records

- [x] Implement sample data with explicit `sample` mode.
- [x] Implement optional Tushare fetch through `data_sources.tushare_client.get_pro_api`.
- [x] Implement JSON record writing under `data/scan_records/`.
- [x] Keep token out of files and error messages.

### Task 3: API Server

- [x] Implement `/api/health`.
- [x] Implement `/api/scan`.
- [x] Implement static file serving.
- [x] Write and run `tests/test_server.py`.

### Task 4: Frontend Workstation

- [x] Implement first-screen scanner UI with source status, timestamp, summary cards, and candidate table.
- [x] Render score, reasons, risks, and next validation step.
- [x] Clearly show sample mode when live data is unavailable.

### Task 5: Verification

- [x] Run all unit tests.
- [x] Start local server.
- [x] Verify local UI HTML, CSS, JS, health API, and scan API through HTTP requests.
