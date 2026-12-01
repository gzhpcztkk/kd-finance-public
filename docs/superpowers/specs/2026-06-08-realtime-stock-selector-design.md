# Realtime Stock Selector Design

## Goal

Build KD's first local A-share stock selection workstation using OpenClaw's consolidated trading rules, with live-data initialization routed through the shared Tushare client.

## Scope

This MVP provides a local Web UI, a scanner API, a scoring engine, Tushare-backed data access, and local scan records. It does not place trades, send notifications, or make final trading decisions.

## Architecture

- `data_sources/tushare_client.py` remains the single Tushare initialization entrypoint.
- `stock_selector/data_provider.py` fetches watchlist data from Tushare when `TUSHARE_TOKEN` is set, and falls back to explicitly marked sample data when live data is unavailable.
- `stock_selector/scoring.py` converts OpenClaw rules into explainable score components.
- `stock_selector/server.py` serves the UI and JSON APIs using Python's standard library.
- `stock_selector/static/` contains the first-screen scanning workstation.
- `data/scan_records/` stores JSON scan records for later review.

## Scoring Rules

The score favors:

- volume expansion above 200%;
- bottom or early-stage launch structures;
- shrinking-volume pullback and low-volume clusters;
- leader or sector-leading status;
- healthy breakout confirmation;
- conservative risk posture.

The score penalizes:

- obvious chasing after a large move;
- weak follower status;
- high T+1 risk without clear structure;
- missing or stale data.

Every candidate must show source, timestamp, score, reasons, risks, and next validation step. The software never says "buy" or "sell"; it says "candidate", "watch", "reject", or "needs verification".

## Data Discipline

Live, sample, intraday, closing, and historical data must be labeled. If live Tushare data is unavailable, the UI must clearly show sample mode and avoid pretending the scan is current.

## Verification

- Unit tests cover scoring and API response shape.
- A local server smoke test verifies the API returns JSON.
- Frontend is checked in a browser after the local server starts.
