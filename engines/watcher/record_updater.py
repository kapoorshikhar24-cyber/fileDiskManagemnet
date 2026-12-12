"""
Record Updater Engine
Performs automated incremental reconciliation and synchronization between disk files
and database records. Detects external creations, modifications, and deletions.
"""

from __future__ import annotations

import os
import time
import logging
from typing import Dict, Any, List, Optional
import psutil

from core.config import settings
from core.database import get_db
from core.datetime_utils import utc_now_naive, to_timestamp_float, to_naive_datetime, format_bytes
from core.security import SecurityValidator
from engines.storage_analytics.analytics import StorageAnalyticsEngine
from models.file import FileRecord
from models.drive import Drive
from repositories.file_repository import FileRepository
from repositories.folder_repository import FolderRepository
from repositories.drive_repository import DriveRepository

logger = logging.getLogger(__name__)

# Pre-computed O(1) extension lookup dictionary
EXT_TO_CATEGORY: Dict[str, str] = {
    _ext.lower(): _cat
    for _cat, _ext_set in settings.category_extensions.items()
    for _ext in _ext_set
}


def get_category_for_ext(ext: str) -> str:
    return EXT_TO_CATEGORY.get(ext.lower().lstrip("."), "Others")


class RecordUpdaterEngine:
    """Synchronizes file and storage records with the physical filesystem."""

    @classmethod
    def sync_file(
        cls,
        filepath: str,
        drive_id: Optional[int] = None,
        invalidate_cache: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """
        Reconciles a single file record against disk.
        If file no longer exists on disk, marks as deleted in DB.
        If file exists, updates size, timestamps, category, and clears stale hashes if size changed.
        """
        norm_path = os.path.abspath(filepath)

        with get_db() as session:
            file_repo = FileRepository(session)
            folder_repo = FolderRepository(session)
            drive_repo = DriveRepository(session)

            if not drive_id:
                letter = norm_path.split(os.sep)[0].upper()
                if not letter.endswith(":"):
                    letter += ":"
                drive = drive_repo.get_by_letter(letter)
                drive_id = drive.id if drive else 1

            # Single-pass stat check: eliminates redundant os.path.exists() syscall
            try:
                st = os.stat(norm_path)
            except FileNotFoundError:
                rec = file_repo.mark_deleted_by_path(norm_path)
                if rec:
                    folder_repo.adjust_folder_metrics(
                        folder_path=rec.parent_folder,
                        delta_bytes=-rec.size_bytes,
                        delta_count=-1,
                        drive_id=drive_id,
                    )
                    if invalidate_cache:
                        StorageAnalyticsEngine.invalidate_cache()
                    return {"path": norm_path, "status": "MARKED_DELETED"}
                return None
            except (PermissionError, OSError) as e:
                logger.warning("Could not stat %s: %s", norm_path, e)
                return None

            filename = os.path.basename(norm_path)
            parent_folder = os.path.dirname(norm_path)
            dot_pos = filename.rfind(".")
            ext = filename[dot_pos + 1:].lower() if dot_pos > 0 else ""
            cat = get_category_for_ext(ext)
            is_prot, _ = SecurityValidator.is_protected_path(norm_path)

            old_rec = file_repo.get_by_path(norm_path)
            old_size = old_rec.size_bytes if old_rec and not old_rec.is_deleted else 0
            delta_bytes = st.st_size - old_size
            delta_count = 0 if old_rec and not old_rec.is_deleted else 1

            rec, is_new = file_repo.upsert_file({
                "path": norm_path,
                "drive_id": drive_id,
                "parent_folder": parent_folder,
                "filename": filename,
                "extension": ext,
                "category": cat,
                "size_bytes": st.st_size,
                "allocated_size_bytes": st.st_size,
                "modified_time": to_naive_datetime(st.st_mtime),
                "created_time": to_naive_datetime(st.st_ctime),
                "accessed_time": to_naive_datetime(st.st_atime),
                "is_protected": is_prot,
                "is_accessible": True,
            })

            # Adjust parent folder metrics
            folder_repo.adjust_folder_metrics(
                folder_path=parent_folder,
                delta_bytes=delta_bytes,
                delta_count=delta_count,
                drive_id=drive_id,
            )

            if invalidate_cache:
                StorageAnalyticsEngine.invalidate_cache()
            return {
                "path": norm_path,
                "status": "CREATED" if is_new else "UPDATED",
                "size_bytes": st.st_size,
                "is_new": is_new,
            }

    @classmethod
    def reconcile_records(
        cls,
        drive_id: Optional[int] = None,
        target_path: Optional[str] = None,
        max_batch: int = 5000,
    ) -> Dict[str, Any]:
        """
        Sweeps indexed file records to detect files modified or deleted outside the application.
        Updates stale database records to reflect actual disk reality.
        Rotates across least-recently verified files to guarantee whole-database coverage.
        """
        stats = {
            "verified_files": 0,
            "modified_updated": 0,
            "deleted_marked": 0,
            "errors": 0,
            "updated_items": [],
        }

        now = utc_now_naive()

        with get_db() as session:
            q = session.query(FileRecord).filter(FileRecord.is_deleted == False)
            if drive_id:
                q = q.filter(FileRecord.drive_id == drive_id)
            if target_path:
                norm_target = os.path.abspath(target_path)
                prefix = norm_target.rstrip(os.sep) + os.sep + "%"
                q = q.filter(
                    (FileRecord.path == norm_target) | (FileRecord.path.like(prefix))
                )

            # Rotate through least-recently verified files to prevent starvation
            records = (
                q.order_by(FileRecord.indexed_at.asc().nullsfirst(), FileRecord.id.asc())
                .limit(max_batch)
                .all()
            )

            file_repo = FileRepository(session)
            folder_repo = FolderRepository(session)
            folder_deltas: Dict[str, Dict[str, Any]] = {}

            for rec in records:
                stats["verified_files"] += 1
                fpath = rec.path

                # Fast single-call stat: eliminates redundant os.path.exists() round-trip
                try:
                    st = os.stat(fpath)
                except FileNotFoundError:
                    rec.is_deleted = True
                    rec.indexed_at = now
                    p = rec.parent_folder
                    if p not in folder_deltas:
                        folder_deltas[p] = {"bytes": 0, "count": 0, "drive_id": rec.drive_id}
                    folder_deltas[p]["bytes"] -= (rec.size_bytes or 0)
                    folder_deltas[p]["count"] -= 1
                    stats["deleted_marked"] += 1

                    if len(stats["updated_items"]) < 500:
                        stats["updated_items"].append({
                            "path": fpath,
                            "filename": rec.filename or os.path.basename(fpath),
                            "action": "DELETED",
                            "action_label": "Marked Deleted",
                            "old_size": rec.size_bytes or 0,
                            "new_size": 0,
                            "details": f"Missing on disk ({format_bytes(rec.size_bytes or 0)})",
                        })
                    continue
                except (PermissionError, OSError) as e:
                    stats["errors"] += 1
                    rec.indexed_at = now
                    logger.debug("Reconciliation error for %s: %s", fpath, e)
                    continue

                sz_changed = (st.st_size != rec.size_bytes)

                # Timestamp comparison
                exp_ts = to_timestamp_float(rec.modified_time)
                mtime_changed = False
                if exp_ts is not None and abs(st.st_mtime - exp_ts) > 2.0:
                    mtime_changed = True

                # Always update indexed_at so rotation progresses through other records
                rec.indexed_at = now

                if sz_changed or mtime_changed:
                    delta = st.st_size - (rec.size_bytes or 0)
                    rec.size_bytes = st.st_size
                    rec.allocated_size_bytes = st.st_size
                    rec.modified_time = to_naive_datetime(st.st_mtime)
                    rec.partial_hash = None
                    rec.sha256 = None

                    p = rec.parent_folder
                    if p not in folder_deltas:
                        folder_deltas[p] = {"bytes": 0, "count": 0, "drive_id": rec.drive_id}
                    folder_deltas[p]["bytes"] += delta

                    stats["modified_updated"] += 1

                    if len(stats["updated_items"]) < 500:
                        old_sz_str = format_bytes(rec.size_bytes or 0)
                        new_sz_str = format_bytes(st.st_size)
                        reason = "Size changed" if sz_changed else "Timestamp modified"
                        stats["updated_items"].append({
                            "path": fpath,
                            "filename": rec.filename or os.path.basename(fpath),
                            "action": "MODIFIED",
                            "action_label": "Record Updated",
                            "old_size": rec.size_bytes or 0,
                            "new_size": st.st_size,
                            "details": f"{reason} ({old_sz_str} → {new_sz_str})" if sz_changed else reason,
                        })

            # Apply batch folder metric adjustments
            for pfolder, delta_info in folder_deltas.items():
                folder_repo.adjust_folder_metrics(
                    folder_path=pfolder,
                    delta_bytes=delta_info["bytes"],
                    delta_count=delta_info["count"],
                    drive_id=delta_info["drive_id"],
                )

        if stats["modified_updated"] > 0 or stats["deleted_marked"] > 0:
            StorageAnalyticsEngine.invalidate_cache()

        # Update drive capacities as well
        cls.update_drive_capacities()
        return stats

    @classmethod
    def update_drive_capacities(cls) -> List[Dict[str, Any]]:
        """Synchronizes drive usage, free space, and total capacity in database."""
        results = []
        with get_db() as session:
            drive_repo = DriveRepository(session)
            drives = drive_repo.list_all()
            for d in drives:
                root_path = d.letter + "\\"
                # Skip non-existent or virtual test drive roots to avoid Windows disk query hangs
                if not os.path.exists(root_path):
                    continue
                try:
                    usage = psutil.disk_usage(root_path)
                    d.total_bytes = usage.total
                    d.used_bytes = usage.used
                    d.free_bytes = usage.free
                    d.updated_at = utc_now_naive()
                    results.append({
                        "letter": d.letter,
                        "total_bytes": usage.total,
                        "used_bytes": usage.used,
                        "free_bytes": usage.free,
                    })
                except Exception as e:
                    logger.debug("Could not refresh capacity for %s: %s", root_path, e)
        return results
