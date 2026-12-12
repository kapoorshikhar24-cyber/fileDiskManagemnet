"""
Scan Repository - Data access layer for scan sessions and scan errors.
"""

from __future__ import annotations

from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from models.scan import ScanSession, ScanError
from core.datetime_utils import utc_now_naive


class ScanRepository:
    def __init__(self, session: Session):
        self.session = session

    def create_session(self, drive_id: Optional[int], scan_type: str, target_path: str) -> ScanSession:
        session_record = ScanSession(
            drive_id=drive_id,
            scan_type=scan_type,
            target_path=target_path,
            status="RUNNING",
            started_at=utc_now_naive(),
        )
        self.session.add(session_record)
        self.session.flush()
        return session_record

    def get_session(self, session_id: int) -> Optional[ScanSession]:
        return self.session.query(ScanSession).filter(ScanSession.id == session_id).first()

    def update_progress(
        self,
        session_id: int,
        files_found: int,
        folders_found: int,
        bytes_scanned: int,
        errors_count: int,
        current_folder: str,
        percentage: float,
    ) -> None:
        self.session.query(ScanSession).filter(ScanSession.id == session_id).update(
            {
                ScanSession.total_files_found: files_found,
                ScanSession.total_folders_found: folders_found,
                ScanSession.total_bytes_scanned: bytes_scanned,
                ScanSession.total_errors: errors_count,
                ScanSession.current_folder: current_folder,
                ScanSession.progress_percentage: percentage,
            }
        )
        self.session.flush()

    def complete_session(self, session_id: int, status: str = "COMPLETED") -> None:
        self.session.query(ScanSession).filter(ScanSession.id == session_id).update(
            {
                ScanSession.status: status,
                ScanSession.completed_at: utc_now_naive(),
                ScanSession.progress_percentage: 100.0 if status == "COMPLETED" else None,
            }
        )
        self.session.flush()

    def log_error(self, session_id: int, path: str, error_type: str, error_message: str) -> None:
        err = ScanError(
            scan_session_id=session_id,
            path=path,
            error_type=error_type,
            error_message=error_message,
        )
        self.session.add(err)
        self.session.flush()

    def list_recent(self, limit: int = 10) -> List[ScanSession]:
        return self.session.query(ScanSession).order_by(ScanSession.started_at.desc()).limit(limit).all()

