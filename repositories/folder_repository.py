"""
Folder Repository - Data access layer for folder metrics and treemap exploration.
"""

from __future__ import annotations

from typing import List, Optional, Dict, Any
import os
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, insert
from models.folder import FolderRecord
from core.datetime_utils import utc_now_naive


class FolderRepository:
    def __init__(self, session: Session):
        self.session = session

    def bulk_insert_folders(self, folder_data: List[dict | tuple]) -> None:
        """High-speed bulk insert for folder hierarchy metrics using direct DBAPI executemany."""
        if not folder_data:
            return

        if isinstance(folder_data[0], tuple):
            tuples = folder_data
        else:
            tuples = [
                (
                    d["drive_id"],
                    d["scan_session_id"],
                    d["path"],
                    d.get("parent_path"),
                    d.get("folder_name", ""),
                    d.get("depth", 0),
                    d.get("direct_file_count", 0),
                    d.get("direct_size_bytes", 0),
                    d.get("recursive_file_count", 0),
                    d.get("recursive_size_bytes", 0),
                    1 if d.get("is_empty", False) else 0,
                    1 if d.get("is_accessible", True) else 0,
                    d.get("created_at"),
                )
                for d in folder_data
            ]

        raw_conn = self.session.connection().connection
        cur = raw_conn.cursor()
        cur.executemany(
            """INSERT INTO folders (
                drive_id, scan_session_id, path, parent_path, folder_name, depth,
                direct_file_count, direct_size_bytes, recursive_file_count,
                recursive_size_bytes, is_empty, is_accessible, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            tuples,
        )

    def get_by_path(self, path: str) -> Optional[FolderRecord]:
        return self.session.query(FolderRecord).filter(FolderRecord.path == path).first()

    def _get_auto_sync_session_id(self, drive_id: int) -> int:
        """Resolves or creates a system background sync session to satisfy DB foreign keys."""
        from models.scan import ScanSession
        sess = self.session.query(ScanSession).filter(
            ScanSession.scan_type == "AUTO_SYNC",
            ScanSession.drive_id == drive_id,
        ).first()
        if not sess:
            sess = ScanSession(
                drive_id=drive_id,
                scan_type="AUTO_SYNC",
                target_path="AUTO_UPDATE",
                status="COMPLETED",
                started_at=utc_now_naive(),
                completed_at=utc_now_naive(),
            )
            self.session.add(sess)
            self.session.flush()
        return sess.id

    def upsert_folder(self, folder_data: dict) -> FolderRecord:
        """Upserts a folder record."""
        path = folder_data["path"]
        drive_id = folder_data.get("drive_id", 1)
        scan_sess_id = folder_data.get("scan_session_id")
        if scan_sess_id is None:
            scan_sess_id = self._get_auto_sync_session_id(drive_id)

        rec = self.session.query(FolderRecord).filter(FolderRecord.path == path).first()
        if not rec:
            rec = FolderRecord(
                path=path,
                drive_id=drive_id,
                scan_session_id=scan_sess_id,
                parent_path=folder_data.get("parent_path"),
                folder_name=folder_data.get("folder_name", os.path.basename(path) or path),
                depth=folder_data.get("depth", path.count(os.sep)),
                direct_file_count=folder_data.get("direct_file_count", 0),
                direct_size_bytes=folder_data.get("direct_size_bytes", 0),
                recursive_file_count=folder_data.get("recursive_file_count", 0),
                recursive_size_bytes=folder_data.get("recursive_size_bytes", 0),
                is_empty=folder_data.get("is_empty", False),
                is_accessible=folder_data.get("is_accessible", True),
                created_at=utc_now_naive(),
            )
            self.session.add(rec)
        else:
            for k, v in folder_data.items():
                if hasattr(rec, k) and k != "id":
                    setattr(rec, k, v)
        self.session.flush()
        return rec

    def adjust_folder_metrics(self, folder_path: str, delta_bytes: int, delta_count: int, drive_id: int = 1) -> None:
        """
        Adjusts folder metrics up the directory tree when files change.
        """
        curr = folder_path
        is_direct = True
        while curr:
            rec = self.session.query(FolderRecord).filter(FolderRecord.path == curr).first()
            if rec:
                if is_direct:
                    rec.direct_size_bytes = max(0, (rec.direct_size_bytes or 0) + delta_bytes)
                    rec.direct_file_count = max(0, (rec.direct_file_count or 0) + delta_count)
                    is_direct = False
                rec.recursive_size_bytes = max(0, (rec.recursive_size_bytes or 0) + delta_bytes)
                rec.recursive_file_count = max(0, (rec.recursive_file_count or 0) + delta_count)
                rec.is_empty = (rec.recursive_file_count == 0)
            parent = os.path.dirname(curr)
            if not parent or parent == curr:
                break
            curr = parent
        self.session.flush()

    def get_top_folders(self, drive_id: Optional[int] = None, limit: int = 25) -> List[FolderRecord]:
        """Returns the largest folders by recursive size."""
        q = self.session.query(FolderRecord)
        if drive_id:
            q = q.filter(FolderRecord.drive_id == drive_id)
        return q.order_by(desc(FolderRecord.recursive_size_bytes)).limit(limit).all()

    def get_children(self, parent_path: str, drive_id: Optional[int] = None) -> List[FolderRecord]:
        """Gets direct subfolders of a given folder path."""
        q = self.session.query(FolderRecord).filter(FolderRecord.parent_path == parent_path)
        if drive_id:
            q = q.filter(FolderRecord.drive_id == drive_id)
        return q.order_by(desc(FolderRecord.recursive_size_bytes)).all()

    def get_empty_folders(self, drive_id: Optional[int] = None, limit: int = 100) -> List[FolderRecord]:
        """Finds empty folders (0 direct files and 0 bytes)."""
        q = self.session.query(FolderRecord).filter(
            FolderRecord.is_empty == True,
            FolderRecord.is_accessible == True,
        )
        if drive_id:
            q = q.filter(FolderRecord.drive_id == drive_id)
        return q.limit(limit).all()
