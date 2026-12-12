"""
Drive Service - Business logic for drive synchronization, discovery, and storage snapshots.
"""

from __future__ import annotations

import logging
from typing import List, Dict, Any, Optional
from core.database import get_db
from engines.drive_discovery.detector import DriveDiscoveryEngine
from engines.drive_health.health_monitor import DriveHealthMonitor
from models.drive import Drive
from models.analytics import StorageSnapshot
from repositories.drive_repository import DriveRepository

logger = logging.getLogger(__name__)


class DriveService:
    @staticmethod
    def sync_and_list_drives(include_network: bool = False, record_snapshot: bool = False) -> List[Dict[str, Any]]:
        """Discovers active drives from Windows and syncs with SQLite database."""
        discovered = DriveDiscoveryEngine.discover_all_drives(include_network=include_network)

        synced_drives = []
        with get_db() as session:
            repo = DriveRepository(session)
            for d_info in discovered:
                drive_entity = repo.upsert_drive(d_info)

                # Record historical storage snapshot periodically (not on every read)
                if record_snapshot:
                    snap = StorageSnapshot(
                        drive_id=drive_entity.id,
                        used_bytes=drive_entity.used_bytes,
                        free_bytes=drive_entity.free_bytes,
                        total_bytes=drive_entity.total_bytes,
                    )
                    session.add(snap)

                synced_drives.append(
                    {
                        "id": drive_entity.id,
                        "letter": drive_entity.letter,
                        "label": drive_entity.label,
                        "filesystem": drive_entity.filesystem,
                        "drive_type": drive_entity.drive_type,
                        "media_type": drive_entity.media_type,
                        "bus_type": drive_entity.bus_type,
                        "model": drive_entity.model,
                        "total_bytes": drive_entity.total_bytes,
                        "used_bytes": drive_entity.used_bytes,
                        "free_bytes": drive_entity.free_bytes,
                        "is_accessible": drive_entity.is_accessible,
                        "is_monitored": drive_entity.is_monitored,
                        "last_scanned_at": drive_entity.last_scanned_at.isoformat() if drive_entity.last_scanned_at else None,
                    }
                )

        return synced_drives

    @staticmethod
    def get_drive_details(drive_id: int) -> Optional[Dict[str, Any]]:
        with get_db() as session:
            repo = DriveRepository(session)
            drive = repo.get_by_id(drive_id)
            if not drive:
                return None
            return {
                "id": drive.id,
                "letter": drive.letter,
                "label": drive.label,
                "filesystem": drive.filesystem,
                "drive_type": drive.drive_type,
                "media_type": drive.media_type,
                "bus_type": drive.bus_type,
                "model": drive.model,
                "total_bytes": drive.total_bytes,
                "used_bytes": drive.used_bytes,
                "free_bytes": drive.free_bytes,
                "is_accessible": drive.is_accessible,
            }

    @staticmethod
    def get_health_status() -> List[Dict[str, Any]]:
        return DriveHealthMonitor.get_physical_disks_health()

