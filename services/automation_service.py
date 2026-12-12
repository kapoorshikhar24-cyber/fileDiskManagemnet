"""
Automation Service - Coordinates background tasks, scheduled storage monitoring,
and real-time filesystem record auto-updates.
"""

from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional
from apscheduler.schedulers.background import BackgroundScheduler
from services.drive_service import DriveService
from services.analytics_service import AnalyticsService
from engines.watcher.file_watcher import FileWatcherManager
from engines.watcher.record_updater import RecordUpdaterEngine

logger = logging.getLogger(__name__)


class AutomationService:
    _scheduler: BackgroundScheduler | None = None

    @classmethod
    def start_scheduler(cls) -> None:
        """Starts background scheduler and live file watcher engine."""
        # 1. Start live File Watcher
        FileWatcherManager.start()
        cls._auto_watch_default_folders()

        # 2. Start Background Scheduler
        if cls._scheduler and cls._scheduler.running:
            return

        cls._scheduler = BackgroundScheduler(daemon=True)

        # Job 1: Capacity check and snapshot every 15 minutes
        cls._scheduler.add_job(
            func=cls._run_capacity_check,
            trigger="interval",
            minutes=15,
            id="capacity_monitoring_job",
            replace_existing=True,
        )

        # Job 2: Background incremental record auto-update / reconciliation every 1 hour
        cls._scheduler.add_job(
            func=cls._run_reconciliation_job,
            trigger="interval",
            hours=1,
            id="record_reconciliation_job",
            replace_existing=True,
        )

        # Job 3: Refresh recommendations daily
        cls._scheduler.add_job(
            func=cls._run_recommendation_refresh,
            trigger="interval",
            days=1,
            id="recommendation_refresh_job",
            replace_existing=True,
        )

        # Job 4: Auto-Pilot autonomous disk space guard & maintenance every 30 minutes
        cls._scheduler.add_job(
            func=cls._run_autopilot_check,
            trigger="interval",
            minutes=30,
            id="autopilot_maintenance_job",
            replace_existing=True,
        )

        cls._scheduler.start()
        logger.info("Automation scheduler and File Watcher started successfully.")

    @classmethod
    def stop_scheduler(cls) -> None:
        """Stops background scheduler and live file watcher."""
        FileWatcherManager.stop()
        if cls._scheduler and cls._scheduler.running:
            cls._scheduler.shutdown(wait=False)
            logger.info("Automation scheduler stopped.")

    @classmethod
    def _auto_watch_default_folders(cls) -> None:
        """Automatically registers high-activity user directories and past scan targets for live auto-updating."""
        home = Path.home()
        candidates = [
            home / "Downloads",
            home / "Desktop",
            home / "Documents",
        ]
        for p in candidates:
            if p.exists() and p.is_dir():
                FileWatcherManager.add_watch(str(p), recursive=True)

        # Also auto-watch directories that were previously scanned
        try:
            from core.database import get_db
            from repositories.scan_repository import ScanRepository
            with get_db() as db:
                repo = ScanRepository(db)
                recent_scans = repo.list_recent(limit=10)
                for s in recent_scans:
                    if s.status == "COMPLETED" and s.target_path:
                        tp = os.path.abspath(s.target_path)
                        # Do not add whole drive roots like C:\ directly as recursive root
                        # to prevent Win32 ReadDirectoryChangesW buffer overflows
                        is_drive_root = len(tp) <= 3 and ":" in tp
                        if not is_drive_root and os.path.exists(tp) and os.path.isdir(tp):
                            FileWatcherManager.add_watch(tp, recursive=True)
        except Exception as e:
            logger.debug("Could not auto-register past scan targets: %s", e)

    @staticmethod
    def _run_capacity_check() -> None:
        logger.info("Running scheduled drive capacity synchronization...")
        try:
            DriveService.sync_and_list_drives(record_snapshot=True)
        except Exception as e:
            logger.error("Error during scheduled capacity check: %s", e)

    @staticmethod
    def _run_reconciliation_job() -> None:
        logger.info("Running scheduled file record auto-update / reconciliation...")
        try:
            stats = RecordUpdaterEngine.reconcile_records()
            logger.info("Scheduled record auto-update completed: %s", stats)
        except Exception as e:
            logger.error("Error during scheduled record auto-update: %s", e)

    @staticmethod
    def _run_recommendation_refresh() -> None:
        logger.info("Running scheduled recommendation refresh...")
        try:
            AnalyticsService.generate_recommendations()
        except Exception as e:
            logger.error("Error during scheduled recommendation refresh: %s", e)

    @staticmethod
    def _run_autopilot_check() -> None:
        logger.info("Running scheduled Auto-Pilot disk maintenance check...")
        try:
            from services.autopilot_service import AutoPilotService
            AutoPilotService.check_and_run_autopilot()
        except Exception as e:
            logger.error("Error during Auto-Pilot maintenance check: %s", e)

    @classmethod
    def auto_update_records(
        cls,
        drive_id: Optional[int] = None,
        target_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Triggers immediate on-demand record reconciliation."""
        return RecordUpdaterEngine.reconcile_records(drive_id=drive_id, target_path=target_path)

    @classmethod
    def sync_file_record(cls, filepath: str) -> Optional[Dict[str, Any]]:
        """Reconciles a specific file record immediately."""
        return RecordUpdaterEngine.sync_file(filepath)

    @classmethod
    def watch_directory(cls, directory_path: str, recursive: bool = True) -> bool:
        """Registers a directory for real-time automatic record updates."""
        return FileWatcherManager.add_watch(directory_path, recursive=recursive)

    @classmethod
    def unwatch_directory(cls, directory_path: str) -> bool:
        """Unregisters a directory from real-time monitoring."""
        return FileWatcherManager.remove_watch(directory_path)

    @classmethod
    def get_watcher_status(cls) -> Dict[str, Any]:
        """Returns live watcher health and watched path inventory."""
        return {
            "running": FileWatcherManager.is_running(),
            "watched_paths": FileWatcherManager.get_watched_paths(),
            "events_processed": FileWatcherManager.get_processed_count(),
        }

    @classmethod
    def list_jobs(cls) -> List[Dict[str, Any]]:
        if not cls._scheduler:
            return []
        jobs = []
        for j in cls._scheduler.get_jobs():
            jobs.append(
                {
                    "id": j.id,
                    "name": j.name,
                    "next_run_time": j.next_run_time.isoformat() if j.next_run_time else None,
                }
            )
        return jobs
