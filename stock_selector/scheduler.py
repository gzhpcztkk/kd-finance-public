"""Background scan scheduler."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable


class AutoScanner:
    def __init__(self, scan: Callable[[], dict[str, Any]], interval_seconds: int = 300) -> None:
        self.scan = scan
        self.interval_seconds = interval_seconds
        self.last_scan_at: str | None = None
        self.next_scan_at: str | None = None
        self.run_count = 0
        self.last_error: str | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def run_once(self) -> dict[str, Any]:
        payload = self.scan()
        now = datetime.now()
        with self._lock:
            self.last_scan_at = now.isoformat(timespec="seconds")
            self.next_scan_at = (now + timedelta(seconds=self.interval_seconds)).isoformat(timespec="seconds")
            self.run_count += 1
            self.last_error = None
        return payload

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="stock-selector-auto-scan", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._thread is not None and self._thread.is_alive(),
                "interval_seconds": self.interval_seconds,
                "last_scan_at": self.last_scan_at,
                "next_scan_at": self.next_scan_at,
                "run_count": self.run_count,
                "last_error": self.last_error,
            }

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:  # pragma: no cover - defensive background loop
                with self._lock:
                    self.last_error = str(exc)[:200]
            self._stop.wait(self.interval_seconds)
