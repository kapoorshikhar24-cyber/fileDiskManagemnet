"""
Cleanup Manager Engine
Strict manual-approval file cleanup with Windows Recycle Bin support,
pre-flight validation, and transactional audit logging.
"""

from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional
import send2trash

from core.database import get_db
from core.security import SecurityValidator
from core.exceptions import ProtectedFileException, StaleFileException, RecycleBinError
from models.file import FileRecord
from repositories.cleanup_repository import CleanupRepository

logger = logging.getLogger(__name__)


class CleanupManager:
    """Safely executes user-approved file removals to the Windows Recycle Bin."""

    @classmethod
    def preview_cleanup(cls, file_paths: List[str]) -> Dict[str, Any]:
        """
        Validates target files and returns a pre-cleanup simulation summary.
        Calculates total bytes, validates accessibility, and checks protection.
        """
        valid_items: List[Dict[str, Any]] = []
        invalid_items: List[Dict[str, Any]] = []
        total_bytes = 0

        for fpath in file_paths:
            p = Path(fpath)
            if not p.exists():
                invalid_items.append({"path": fpath, "reason": "File does not exist"})
                continue

            is_prot, reason = SecurityValidator.is_protected_path(fpath)
            if is_prot:
                invalid_items.append({"path": fpath, "reason": f"Protected: {reason}"})
                continue

            try:
                stat_info = p.stat()
                total_bytes += stat_info.st_size
                valid_items.append(
                    {
                        "path": fpath,
                        "size_bytes": stat_info.st_size,
                        "modified_time": stat_info.st_mtime,
                    }
                )
            except OSError as e:
                invalid_items.append({"path": fpath, "reason": f"Access error: {str(e)}"})

        return {
            "total_items": len(file_paths),
            "valid_count": len(valid_items),
            "invalid_count": len(invalid_items),
            "total_recoverable_bytes": total_bytes,
            "valid_items": valid_items,
            "invalid_items": invalid_items,
        }

    @classmethod
    def execute_cleanup(
        cls,
        approved_items: List[Dict[str, Any]],
        permanent: bool = False,
    ) -> Dict[str, Any]:
        """
        Executes approved file removals.
        DEFAULT: Moves to Windows Recycle Bin via send2trash.
        Does NOT silently fall back to permanent deletion if Recycle Bin fails!
        """
        if permanent:
            raise ProtectedFileException("Permanent deletion disabled by default policy.")

        total_requested = sum(item.get("size_bytes", 0) for item in approved_items)
        freed_bytes = 0
        success_count = 0
        failure_count = 0

        with get_db() as session:
            cleanup_repo = CleanupRepository(session)
            job = cleanup_repo.create_job(
                total_items=len(approved_items),
                total_bytes=total_requested,
            )

            for item in approved_items:
                fpath = item.get("path", "")
                expected_size = item.get("size_bytes")
                expected_mtime = item.get("modified_time")

                # Create audit record
                audit_item = cleanup_repo.add_item(
                    job_id=job.id,
                    file_path=fpath,
                    file_size=expected_size or 0,
                    modified_time=expected_mtime,
                    target_op="RECYCLE_BIN",
                )

                try:
                    # 1. Strict pre-flight validation
                    SecurityValidator.validate_file_for_cleanup(
                        fpath,
                        expected_size=expected_size,
                        expected_mtime=expected_mtime,
                    )

                    # 2. Recycle Bin operation
                    send2trash.send2trash(fpath)

                    # 3. Mark file as deleted in indexed database
                    session.query(FileRecord).filter(FileRecord.path == fpath).update(
                        {FileRecord.is_deleted: True}
                    )

                    cleanup_repo.update_item_status(audit_item.id, status="SUCCESS")
                    freed_bytes += expected_size or 0
                    success_count += 1
                    logger.info("Moved to Recycle Bin: %s", fpath)

                except (ProtectedFileException, StaleFileException) as e:
                    failure_count += 1
                    cleanup_repo.update_item_status(
                        audit_item.id,
                        status="INVALIDATED",
                        error_details=str(e),
                    )
                    logger.warning("File validation failed for %s: %s", fpath, e)

                except Exception as e:
                    failure_count += 1
                    cleanup_repo.update_item_status(
                        audit_item.id,
                        status="FAILED",
                        error_details=f"Recycle bin error: {str(e)}",
                    )
                    logger.error("Failed to move %s to Recycle Bin: %s", fpath, e)

            cleanup_repo.complete_job(job.id, total_freed=freed_bytes)

        return {
            "job_id": job.id,
            "success_count": success_count,
            "failure_count": failure_count,
            "freed_bytes": freed_bytes,
        }

