"""Local web server for KD's realtime stock selector."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from stock_selector.data_health import build_daily_review_data_health
from stock_selector.data_provider import load_market_rows
from stock_selector.market_discovery import discover_limit_up_candidates
from stock_selector.records import list_scan_records, write_scan_record
from stock_selector.risk import calculate_position_size
from stock_selector.scheduler import AutoScanner
from stock_selector.scoring import rank_candidates
from stock_selector.simulation import MarketContext, SimPortfolio
from stock_selector.strategy_validation import load_active_status
from stock_selector.watchlist import load_watchlist, update_watchlist, watchlist_payload
from stock_selector.watchlist import merge_watchlist_candidates

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
SIM_PORTFOLIO = SimPortfolio()
AUTO_SCANNER: AutoScanner | None = None


def build_fund_flow_response(
    *,
    now: datetime | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Return normalized industry fund flow from the verified local source."""
    if limit <= 0 or limit > 100:
        raise ValueError("limit must be between 1 and 100")

    from data_sources.fund_flow_client import industry_fund_flow_with_status

    frame, metadata = industry_fund_flow_with_status(timeout=15, prefer_dated=True)
    net_column = "净额(亿)" if "净额(亿)" in frame.columns else "净额"
    ranked = frame.copy()
    ranked[net_column] = ranked[net_column].apply(
        lambda value: float(value) if value not in (None, "", "--") else None
    )
    ranked = ranked.sort_values(net_column, ascending=False, na_position="last")
    items = json.loads(
        ranked.head(limit).to_json(orient="records", force_ascii=False)
    )
    generated_at = now or datetime.now()
    return {
        "generated_at": generated_at.isoformat(timespec="seconds"),
        "data_mode": metadata.get("data_mode", "snapshot_unverified"),
        "as_of": metadata.get("as_of"),
        "classification": metadata.get("classification"),
        "source": metadata["source"],
        "fetched_at": metadata["fetched_at"],
        "endpoint": metadata["endpoint"],
        "stale": metadata.get("stale") if metadata.get("as_of") else None,
        "total_rows": len(frame),
        "items": items,
    }


def build_scan_response(write_record: bool = True, apply_simulation: bool = True) -> dict[str, Any]:
    discovery_warnings: list[str] = []
    discovered_count = 0
    discovered_items, discovery_warnings = discover_limit_up_candidates(limit=20)
    if discovered_items:
        before = len(load_watchlist())
        merge_watchlist_candidates(discovered_items)
        after = len(load_watchlist())
        discovered_count = max(0, after - before)

    watchlist = load_watchlist()
    rows, warnings = load_market_rows(watchlist or None)
    warnings.extend(discovery_warnings)
    candidates = rank_candidates(rows)
    modes = {row.data_mode for row in rows}
    data_mode = "live" if modes == {"live"} else "delayed" if "delayed" in modes else "sample"
    source = "tushare.pro_bar" if data_mode == "delayed" else "tushare" if data_mode == "live" else "sample"
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data_mode": data_mode,
        "source": source,
        "summary": {
            "total": len(candidates),
            "high_certainty": sum(item.status == "high_certainty_candidate" for item in candidates),
            "watch": sum(item.status == "watch_candidate" for item in candidates),
            "needs_verification": sum(item.status == "needs_verification" for item in candidates),
            "rejected": sum(item.status == "reject" for item in candidates),
        },
        "watchlist_size": len(watchlist),
        "discovery": {
            "enabled": True,
            "added": discovered_count,
            "candidates": discovered_items,
        },
        "candidates": [candidate.to_dict() for candidate in candidates],
        "warnings": warnings,
    }
    market_context = _build_market_context()
    payload["market_context"] = {
        "data_health": market_context.data_health,
        "market_regime": market_context.market_regime,
        "limit_up_count": market_context.limit_up_count,
        "limit_down_count": market_context.limit_down_count,
        "failed_board_rate": market_context.failed_board_rate,
        "entry_gate": market_context.rejection_reason() or "允许进入个股18维过滤",
    }
    payload["simulation_mark"] = _mark_simulation_positions()
    strategy_validation = load_active_status()
    payload["strategy_validation"] = strategy_validation
    payload["simulation"] = (
        SIM_PORTFOLIO.apply_candidates(
            candidates,
            market_context,
            strategy_validated=strategy_validation["approved_for_auto_simulation"],
        )
        if apply_simulation
        else SIM_PORTFOLIO.payload()
    )
    if write_record:
        path = write_scan_record(payload)
        payload["record_path"] = str(path)
    return payload


def _build_market_context(now: datetime | None = None) -> MarketContext:
    """Do not let a watchlist scan bypass market-wide risk gates."""
    now = now or datetime.now()
    if not _is_a_share_session(now):
        return MarketContext("missing", "unknown", 0, 0, 100.0)

    health = build_daily_review_data_health()
    checks = {item["name"]: item["status"] for item in health["checks"]}
    required = ("涨停池", "跌停池", "炸板池", "行业资金流")
    data_health = "ok" if all(checks.get(name) == "ok" for name in required) else "degraded"

    try:
        from data_sources.limit_pool_client import summarize_limit_pools

        pools = summarize_limit_pools(now.strftime("%Y%m%d"))
        limit_up_count = int(pools["limit_up_count"])
        limit_down_count = int(pools["limit_down_count"])
        failed_board_rate = float(pools["failed_board_rate"])
    except Exception:
        return MarketContext("degraded", "unknown", 0, 0, 100.0)

    if limit_down_count >= limit_up_count or failed_board_rate >= 35:
        regime = "retreat"
    elif limit_up_count >= 60 and limit_down_count <= max(8, limit_up_count // 5) and failed_board_rate < 25:
        regime = "strong"
    else:
        regime = "neutral"
    return MarketContext(data_health, regime, limit_up_count, limit_down_count, failed_board_rate)


def _is_a_share_session(now: datetime) -> bool:
    if now.weekday() >= 5:
        return False
    current = now.time()
    return time(9, 30) <= current <= time(11, 30) or time(13, 0) <= current <= time(15, 0)


def _mark_simulation_positions(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    if not _is_a_share_session(now):
        return {"status": "skipped", "reason": "非交易时段不刷新模拟持仓报价"}
    positions = [
        position
        for account in SIM_PORTFOLIO.payload()["accounts"].values()
        for position in account["account"]["positions"]
    ]
    codes = sorted({position["code"] for position in positions if position.get("code")})
    if not codes:
        return {"status": "skipped", "reason": "模拟盘当前无持仓"}
    try:
        from data_sources.tencent_quote_client import fetch_quotes

        quotes = fetch_quotes(codes)
        prices = {code: quote.price for code, quote in quotes.items()}
        if not prices:
            return {"status": "failed", "reason": "腾讯报价未返回有效价格"}
        result = SIM_PORTFOLIO.mark_to_market(prices, now.isoformat(timespec="seconds"))
        return {"status": "ok", "source": "腾讯行情", "updated": result}
    except Exception as exc:
        return {"status": "failed", "reason": str(exc)[:160]}


def scanner_status() -> dict[str, Any]:
    if AUTO_SCANNER is None:
        return {"enabled": False, "interval_seconds": 300, "last_scan_at": None, "next_scan_at": None, "run_count": 0, "last_error": None}
    return AUTO_SCANNER.status()


class StockSelectorHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._send_json({"status": "ok", "service": "stock-selector", "scanner": scanner_status()})
            return
        if parsed.path == "/api/data-health":
            self._send_json(build_daily_review_data_health())
            return
        if parsed.path == "/api/fund-flow":
            try:
                values = parse_qs(parsed.query).get("limit", ["20"])
                self._send_json(build_fund_flow_response(limit=int(values[0])))
            except (RuntimeError, ValueError, TypeError) as exc:
                self._send_json({"error": str(exc)}, status=503)
            return
        if parsed.path == "/api/scan":
            self._send_json(build_scan_response(write_record=True))
            return
        if parsed.path == "/api/sim":
            self._send_json(SIM_PORTFOLIO.payload())
            return
        if parsed.path == "/api/watchlist":
            self._send_json(watchlist_payload())
            return
        if parsed.path == "/api/records":
            self._send_json({"records": list_scan_records()})
            return
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            payload = self._read_json_body()
            if parsed.path == "/api/watchlist":
                items = payload.get("items", [])
                updated = update_watchlist(items)
                self._send_json(
                    {
                        "items": [
                            {"code": code, "name": name, "sector": sector}
                            for code, name, sector in updated
                        ]
                    }
                )
                return
            if parsed.path == "/api/position-size":
                result = calculate_position_size(
                    capital=float(payload.get("capital", 0)),
                    risk_percent=float(payload.get("risk_percent", 0)),
                    entry_price=float(payload.get("entry_price", 0)),
                    stop_price=float(payload.get("stop_price", 0)),
                )
                self._send_json(result.to_dict())
                return
            self._send_json({"error": "not found"}, status=404)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=400)
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON body"}, status=400)

    def translate_path(self, path: str) -> str:
        parsed = urlparse(path)
        clean_path = parsed.path.lstrip("/") or "index.html"
        return str(STATIC_DIR / clean_path)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self) -> dict[str, Any]:
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0:
            return {}
        body = self.rfile.read(size).decode("utf-8")
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("JSON body must be an object")
        return payload


def main() -> None:
    global AUTO_SCANNER
    parser = argparse.ArgumentParser(description="Run KD's local stock selector")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--scan-interval", default=300, type=int)
    parser.add_argument("--no-auto-scan", action="store_true")
    args = parser.parse_args()

    if not args.no_auto_scan:
        AUTO_SCANNER = AutoScanner(
            lambda: build_scan_response(write_record=True, apply_simulation=True),
            interval_seconds=args.scan_interval,
        )
        AUTO_SCANNER.start()

    server = ThreadingHTTPServer((args.host, args.port), StockSelectorHandler)
    print(f"Stock selector running at http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
