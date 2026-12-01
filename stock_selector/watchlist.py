"""Watchlist loading and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

WATCHLIST_PATH = Path("config/watchlist.json")
DEFAULT_MAX_WATCHLIST_SIZE = 50


def load_watchlist() -> list[tuple[str, str, str]]:
    if not WATCHLIST_PATH.exists():
        return []

    raw = json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("watchlist must be a JSON list")

    watchlist: list[tuple[str, str, str]] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"watchlist item {index} must be an object")
        code = _clean_required(item, "code", index).upper()
        name = _clean_required(item, "name", index)
        sector = _clean_required(item, "sector", index)
        watchlist.append((code, name, sector))
    return watchlist


def update_watchlist(items: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"watchlist item {index} must be an object")
        code = _clean_required(item, "code", index).upper()
        name = _clean_required(item, "name", index)
        sector = _clean_required(item, "sector", index)
        if code in seen:
            continue
        seen.add(code)
        normalized.append({"code": code, "name": name, "sector": sector})

    WATCHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    WATCHLIST_PATH.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return [(item["code"], item["name"], item["sector"]) for item in normalized]


def merge_watchlist_candidates(
    items: list[dict[str, Any]],
    *,
    max_items: int = DEFAULT_MAX_WATCHLIST_SIZE,
) -> list[tuple[str, str, str]]:
    """Append new candidates to the existing watchlist without duplicating codes."""
    existing = [
        {"code": code, "name": name, "sector": sector}
        for code, name, sector in load_watchlist()
    ]
    seen = {item["code"].upper() for item in existing}
    merged = list(existing)

    for index, item in enumerate(items, start=1):
        if len(merged) >= max_items:
            break
        code = _clean_required(item, "code", index).upper()
        if code in seen:
            continue
        name = _clean_required(item, "name", index)
        sector = _clean_required(item, "sector", index)
        seen.add(code)
        merged.append({"code": code, "name": name, "sector": sector})

    return update_watchlist(merged)


def watchlist_payload() -> dict[str, Any]:
    items = [
        {"code": code, "name": name, "sector": sector}
        for code, name, sector in load_watchlist()
    ]
    return {"items": items, "path": str(WATCHLIST_PATH)}


def _clean_required(item: dict[str, Any], key: str, index: int) -> str:
    value = str(item.get(key, "")).strip()
    if not value:
        raise ValueError(f"watchlist item {index} missing {key}")
    return value
