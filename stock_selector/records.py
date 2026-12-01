"""Scan record persistence."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

SCAN_RECORD_DIR = Path("data/scan_records")


def write_scan_record(payload: dict[str, Any]) -> Path:
    SCAN_RECORD_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = SCAN_RECORD_DIR / f"scan-{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def list_scan_records(limit: int = 10) -> list[dict[str, Any]]:
    SCAN_RECORD_DIR.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    for path in sorted(SCAN_RECORD_DIR.glob("scan-*.json"), reverse=True)[:limit]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        records.append(
            {
                "path": str(path),
                "generated_at": payload.get("generated_at", ""),
                "data_mode": payload.get("data_mode", ""),
                "source": payload.get("source", ""),
                "summary": payload.get("summary", {}),
            }
        )
    return records
