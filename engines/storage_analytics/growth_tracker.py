"""
Storage Growth & Historical Trend Tracking Engine
Captures periodic storage snapshots and computes differential delta rankings
to pinpoint runaway folder growth and storage changes over time.
"""

from __future__ import annotations

import os
import psutil
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

from core.database import get_db
from core.datetime_utils import utc_now_naive
from models.drive import Drive
from models.folder import FolderRecord
from models.analytics import StorageSnapshot, FolderSnapshotItem

logger = logging.getLogger(__name__)


class GrowthTracker:
    """Orchestrates snapshot capture and differential storage delta calculations."""

    @classmethod
    def take_snapshot(cls, drive_id: int = 1, label: Optional[str] = None) -> Dict[str, Any]:
        """Captures a snapshot of current drive and folder storage consumption."""
        with get_db() as session:
            drive = session.query(Drive).filter(Drive.id == drive_id).first()
            if not drive:
                drive = session.query(Drive).first()
            if not drive:
                return {"success": False, "error": "No indexed drives found"}

            # Read live hardware metrics via psutil if accessible
            letter = (drive.letter or "C:").rstrip("\\")
            mount = f"{letter}\\" if not letter.endswith("\\") else letter
            try:
                usage = psutil.disk_usage(mount)
                total_b = usage.total
                free_b = usage.free
                used_b = usage.used
            except Exception:
                total_b = drive.total_bytes or 0
                free_b = drive.free_bytes or 0
                used_b = drive.used_bytes or (total_b - free_b)

            snap_label = label or f"Snapshot - {datetime.now().strftime('%b %d, %H:%M')}"
            snapshot = StorageSnapshot(
                drive_id=drive.id,
                label=snap_label,
                timestamp=utc_now_naive(),
                total_bytes=total_b,
                used_bytes=used_b,
                free_bytes=free_b,
            )
            session.add(snapshot)
            session.flush()

            # Capture top 200 folders by size
            top_folders = (
                session.query(FolderRecord)
                .filter(FolderRecord.drive_id == drive.id, FolderRecord.is_accessible == True)
                .order_by(FolderRecord.recursive_size_bytes.desc())
                .limit(200)
                .all()
            )

            folder_items = []
            for f in top_folders:
                folder_items.append(
                    FolderSnapshotItem(
                        snapshot_id=snapshot.id,
                        path=f.path,
                        name=f.folder_name,
                        size_bytes=f.recursive_size_bytes or 0,
                        files_count=f.recursive_file_count or 0,
                    )
                )

            if folder_items:
                session.bulk_save_objects(folder_items)
            session.commit()

            return {
                "success": True,
                "snapshot_id": snapshot.id,
                "label": snapshot.label,
                "timestamp": snapshot.timestamp.isoformat(),
                "used_bytes": used_b,
                "free_bytes": free_b,
                "total_bytes": total_b,
                "folders_captured": len(folder_items),
            }

    @classmethod
    def list_snapshots(cls, drive_id: int = 1) -> List[Dict[str, Any]]:
        """Lists historical snapshots ordered from newest to oldest."""
        with get_db() as session:
            snaps = (
                session.query(StorageSnapshot)
                .filter(StorageSnapshot.drive_id == drive_id)
                .order_by(StorageSnapshot.timestamp.desc())
                .limit(50)
                .all()
            )
            return [
                {
                    "id": s.id,
                    "label": s.label or f"Snapshot #{s.id}",
                    "timestamp": s.timestamp.strftime("%Y-%m-%d %H:%M") if s.timestamp else "",
                    "used_bytes": s.used_bytes or 0,
                    "free_bytes": s.free_bytes or 0,
                    "total_bytes": s.total_bytes or 0,
                }
                for s in snaps
            ]

    @classmethod
    def compare_snapshots(cls, old_snapshot_id: int, new_snapshot_id: int) -> Dict[str, Any]:
        """
        Calculates storage deltas between two snapshots.
        Sorts folder deltas by positive growth descending to highlight space hogs.
        """
        with get_db() as session:
            old_snap = session.query(StorageSnapshot).filter(StorageSnapshot.id == old_snapshot_id).first()
            new_snap = session.query(StorageSnapshot).filter(StorageSnapshot.id == new_snapshot_id).first()

            if not old_snap or not new_snap:
                return {
                    "success": False,
                    "error": "One or both snapshots could not be found.",
                    "folder_deltas": [],
                }

            drive_delta_bytes = (new_snap.used_bytes or 0) - (old_snap.used_bytes or 0)

            # Query folder items
            old_items = {
                it.path: it
                for it in session.query(FolderSnapshotItem).filter(FolderSnapshotItem.snapshot_id == old_snap.id).all()
            }
            new_items = session.query(FolderSnapshotItem).filter(FolderSnapshotItem.snapshot_id == new_snap.id).all()

            folder_deltas: List[Dict[str, Any]] = []

            for n_it in new_items:
                path = n_it.path
                o_it = old_items.get(path)

                new_sz = n_it.size_bytes or 0
                old_sz = o_it.size_bytes if o_it else 0
                delta = new_sz - old_sz

                if old_sz > 0:
                    delta_pct = (delta / old_sz) * 100.0
                else:
                    delta_pct = 100.0 if new_sz > 0 else 0.0

                if delta > 50 * 1024 * 1024:
                    status = "GROWTH"
                elif delta < -50 * 1024 * 1024:
                    status = "RECLAIMED"
                else:
                    status = "STABLE"

                folder_deltas.append(
                    {
                        "path": path,
                        "name": n_it.name,
                        "previous_size_bytes": old_sz,
                        "current_size_bytes": new_sz,
                        "delta_bytes": delta,
                        "delta_pct": round(delta_pct, 1),
                        "status": status,
                    }
                )

            # Order by growth descending: highest growth on top
            folder_deltas.sort(key=lambda x: x["delta_bytes"], reverse=True)

            return {
                "success": True,
                "old_snapshot": {
                    "id": old_snap.id,
                    "label": old_snap.label,
                    "timestamp": old_snap.timestamp.strftime("%Y-%m-%d %H:%M") if old_snap.timestamp else "",
                    "used_bytes": old_snap.used_bytes,
                },
                "new_snapshot": {
                    "id": new_snap.id,
                    "label": new_snap.label,
                    "timestamp": new_snap.timestamp.strftime("%Y-%m-%d %H:%M") if new_snap.timestamp else "",
                    "used_bytes": new_snap.used_bytes,
                },
                "drive_delta_bytes": drive_delta_bytes,
                "folder_deltas": folder_deltas,
            }
