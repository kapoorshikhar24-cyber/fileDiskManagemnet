"""
Scan Service - Manages scan session lifecycle, background threads, and status reporting.
"""

from __future__ import annotations

import os
import threading
import logging
from typing import Optional, Dict, Any, List

from core.database import get_db
from engines.scanner.scanner import SmartScanner
from models.scan import ScanSession
from repositories.scan_repository import ScanRepository
from repositories.drive_repository import DriveRepository
from engines.watcher.file_watcher import FileWatcherManager

logger = logging.getLogger(__name__)


class ScanService:
    _active_scanners: Dict[int, SmartScanner] = {}
    _lock = threading.Lock()

    @classmethod
    def start_scan(
        cls,
        target_path: str,
        drive_id: Optional[int] = None,
        scan_type: str = "FULL",
    ) -> int:
        """
        Initializes a new scan session record and launches SmartScanner in a background thread.
        """
        normalized_path = os.path.abspath(target_path)

        with get_db() as session:
            # Resolve drive_id if not explicitly provided
            if drive_id is None:
                drive_letter = normalized_path.split(os.sep)[0].upper()
                if not drive_letter.endswith(":"):
                    drive_letter += ":"
                drive_repo = DriveRepository(session)
                drive = drive_repo.get_by_letter(drive_letter)
                drive_id = drive.id if drive else None

            scan_repo = ScanRepository(session)
            session_rec = scan_repo.create_session(
                drive_id=drive_id,
                scan_type=scan_type,
                target_path=normalized_path,
            )
            session_id = session_rec.id

        scanner = SmartScanner(
            session_id=session_id,
            target_path=normalized_path,
            drive_id=drive_id or 1,
            scan_type=scan_type,
        )

        with cls._lock:
            cls._active_scanners[session_id] = scanner

        def run_worker():
            try:
                scanner.scan()
                if os.path.exists(normalized_path) and os.path.isdir(normalized_path):
                    FileWatcherManager.add_watch(normalized_path, recursive=True)
            finally:
                with cls._lock:
                    cls._active_scanners.pop(session_id, None)

        thread = threading.Thread(target=run_worker, name=f"ScanWorker-{session_id}", daemon=True)
        thread.start()
        logger.info("Scan thread started for session %d on '%s'", session_id, normalized_path)
        return session_id

    @classmethod
    def cancel_scan(cls, session_id: int) -> bool:
        """Stops an active scanner."""
        with cls._lock:
            scanner = cls._active_scanners.get(session_id)
            if scanner:
                scanner.cancel()
                return True
        return False

    @classmethod
    def get_scan_status(cls, session_id: int) -> Optional[Dict[str, Any]]:
        with get_db() as session:
            scan_repo = ScanRepository(session)
            s = scan_repo.get_session(session_id)
            if not s:
                return None
            return {
                "id": s.id,
                "drive_id": s.drive_id,
                "scan_type": s.scan_type,
                "target_path": s.target_path,
                "status": s.status,
                "total_files_found": s.total_files_found,
                "total_folders_found": s.total_folders_found,
                "total_bytes_scanned": s.total_bytes_scanned,
                "total_errors": s.total_errors,
                "progress_percentage": s.progress_percentage or 0.0,
                "current_folder": s.current_folder,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "completed_at": s.completed_at.isoformat() if s.completed_at else None,
            }

    @classmethod
    def list_recent_scans(cls, limit: int = 10) -> List[Dict[str, Any]]:
        with get_db() as session:
            scan_repo = ScanRepository(session)
            scans = scan_repo.list_recent(limit=limit)
            return [
                {
                    "id": s.id,
                    "scan_type": s.scan_type,
                    "target_path": s.target_path,
                    "status": s.status,
                    "total_files": s.total_files_found,
                    "total_bytes": s.total_bytes_scanned,
                    "errors": s.total_errors,
                    "started_at": s.started_at.isoformat() if s.started_at else None,
                    "completed_at": s.completed_at.isoformat() if s.completed_at else None,
                }
                for s in scans
            ]

