"""
Cleanup Repository - Auditing and transaction records for all cleanup actions.
"""

from __future__ import annotations

from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy import desc
from models.cleanup import CleanupJob, CleanupItem
from core.datetime_utils import utc_now_naive


class CleanupRepository:
    def __init__(self, session: Session):
        self.session = session

    def create_job(self, total_items: int, total_bytes: int) -> CleanupJob:
        job = CleanupJob(
            total_items=total_items,
            total_bytes_requested=total_bytes,
            status="PENDING",
            started_at=utc_now_naive(),
        )
        self.session.add(job)
        self.session.flush()
        return job

    def add_item(
        self,
        job_id: int,
        file_path: str,
        file_size: int,
        modified_time: Optional[float] = None,
        volume_id: Optional[str] = None,
        file_id: Optional[str] = None,
        target_op: str = "RECYCLE_BIN",
    ) -> CleanupItem:
        item = CleanupItem(
            cleanup_job_id=job_id,
            file_path=file_path,
            file_size=file_size,
            original_modified_time=modified_time,
            volume_id=volume_id,
            file_id=file_id,
            target_operation=target_op,
            status="PENDING",
        )
        self.session.add(item)
        self.session.flush()
        return item

    def update_item_status(
        self,
        item_id: int,
        status: str,
        error_details: str = "",
    ) -> None:
        self.session.query(CleanupItem).filter(CleanupItem.id == item_id).update(
            {
                CleanupItem.status: status,
                CleanupItem.error_details: error_details,
                CleanupItem.executed_at: utc_now_naive(),
            }
        )
        self.session.flush()

    def complete_job(self, job_id: int, total_freed: int, status: str = "COMPLETED") -> None:
        self.session.query(CleanupJob).filter(CleanupJob.id == job_id).update(
            {
                CleanupJob.status: status,
                CleanupJob.total_bytes_freed: total_freed,
                CleanupJob.completed_at: utc_now_naive(),
            }
        )
        self.session.flush()

    def list_history(self, limit: int = 50) -> List[CleanupJob]:
        return self.session.query(CleanupJob).order_by(desc(CleanupJob.started_at)).limit(limit).all()

