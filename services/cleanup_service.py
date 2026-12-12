"""
Cleanup Service - Business logic for previewing, approving, and executing cleanups.
"""

from __future__ import annotations

from typing import List, Dict, Any
from engines.cleanup.cleanup_manager import CleanupManager
from core.database import get_db
from repositories.cleanup_repository import CleanupRepository


class CleanupService:
    @staticmethod
    def preview(file_paths: List[str]) -> Dict[str, Any]:
        """Provides pre-cleanup impact report."""
        return CleanupManager.preview_cleanup(file_paths)

    @staticmethod
    def approve_and_execute(approved_items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Executes deletion of approved files into the Windows Recycle Bin."""
        return CleanupManager.execute_cleanup(approved_items, permanent=False)

    @staticmethod
    def get_history(limit: int = 50) -> List[Dict[str, Any]]:
        with get_db() as session:
            repo = CleanupRepository(session)
            jobs = repo.list_history(limit=limit)
            return [
                {
                    "id": j.id,
                    "status": j.status,
                    "total_items": j.total_items,
                    "total_bytes_requested": j.total_bytes_requested,
                    "total_bytes_freed": j.total_bytes_freed,
                    "started_at": j.started_at.isoformat() if j.started_at else None,
                    "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                }
                for j in jobs
            ]

    @staticmethod
    def scan_sweeper_caches() -> List[Dict[str, Any]]:
        """Scans Windows, browser, and developer cache targets."""
        from engines.cleanup.sweeper_engine import SweeperEngine
        return SweeperEngine.scan_all()

    @staticmethod
    def execute_sweeper_clean(items_to_clean: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Cleans selected system, browser, and developer cache targets."""
        from engines.cleanup.sweeper_engine import SweeperEngine
        return SweeperEngine.clean_selected_targets(items_to_clean)


