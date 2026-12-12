"""
Windows Drive Space Manager - Event System
Coordinates asynchronous scan progress, cancel signals, and status notifications.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional


@dataclass
class ScanProgressEvent:
    """Scan progress payload."""
    scan_id: int
    status: str
    current_folder: str = ""
    files_discovered: int = 0
    folders_scanned: int = 0
    files_processed: int = 0
    total_bytes_scanned: int = 0
    access_errors: int = 0
    percentage: float = 0.0
    elapsed_seconds: float = 0.0
    is_completed: bool = False
    message: str = ""


class EventBus:
    """Lightweight in-process Pub/Sub event bus."""

    def __init__(self):
        self._listeners: List[Callable[[ScanProgressEvent], None]] = []

    def subscribe(self, callback: Callable[[ScanProgressEvent], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[ScanProgressEvent], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def emit(self, event: ScanProgressEvent) -> None:
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:
                pass


event_bus = EventBus()

