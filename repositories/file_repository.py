"""
File Repository - High-performance queries, batch inserts, and filtering.
"""

from __future__ import annotations

from typing import List, Optional, Tuple, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import desc, asc, func, insert
from models.file import FileRecord
from core.datetime_utils import utc_now_naive


class FileRepository:
    def __init__(self, session: Session):
        self.session = session

    def bulk_insert_files(self, file_data: List[dict | tuple]) -> None:
        """High-speed bulk insert for scanned file metadata using direct DBAPI executemany."""
        if not file_data:
            return
        if isinstance(file_data[0], tuple):
            tuples = file_data
        else:
            tuples = [
                (
                    d["drive_id"],
                    d["scan_session_id"],
                    d["path"],
                    d["parent_folder"],
                    d["filename"],
                    d.get("extension", ""),
                    d.get("category", "Others"),
                    d.get("size_bytes", 0),
                    d.get("allocated_size_bytes", d.get("size_bytes", 0)),
                    d.get("modified_time"),
                    d.get("created_time"),
                    d.get("accessed_time"),
                    d.get("volume_id"),
                    d.get("file_id"),
                    d.get("partial_hash"),
                    d.get("sha256"),
                    1 if d.get("is_accessible", True) else 0,
                    1 if d.get("is_symlink", False) else 0,
                    1 if d.get("is_protected", False) else 0,
                    1 if d.get("is_deleted", False) else 0,
                    d.get("indexed_at"),
                )
                for d in file_data
            ]

        raw_conn = self.session.connection().connection
        cur = raw_conn.cursor()
        cur.executemany(
            """INSERT INTO files (
                drive_id, scan_session_id, path, parent_folder, filename, extension, category,
                size_bytes, allocated_size_bytes, modified_time, created_time, accessed_time,
                volume_id, file_id, partial_hash, sha256, is_accessible, is_symlink, is_protected,
                is_deleted, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            tuples,
        )

    def get_by_id(self, file_id: int) -> Optional[FileRecord]:
        return self.session.query(FileRecord).filter(FileRecord.id == file_id).first()

    def get_by_path(self, path: str) -> Optional[FileRecord]:
        return self.session.query(FileRecord).filter(FileRecord.path == path).first()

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

    def upsert_file(self, file_data: dict) -> Tuple[FileRecord, bool]:
        """
        Upserts a file record. If record exists, updates metadata and resets hashes if modified.
        Returns (record, is_new).
        """
        path = file_data["path"]
        drive_id = file_data.get("drive_id", 1)
        scan_sess_id = file_data.get("scan_session_id")
        if scan_sess_id is None:
            scan_sess_id = self._get_auto_sync_session_id(drive_id)

        rec = self.session.query(FileRecord).filter(FileRecord.path == path).first()
        is_new = False
        if not rec:
            is_new = True
            rec = FileRecord(
                path=path,
                drive_id=drive_id,
                scan_session_id=scan_sess_id,
                parent_folder=file_data.get("parent_folder", ""),
                filename=file_data.get("filename", ""),
                extension=file_data.get("extension", ""),
                category=file_data.get("category", "Others"),
                size_bytes=file_data.get("size_bytes", 0),
                allocated_size_bytes=file_data.get("allocated_size_bytes", file_data.get("size_bytes", 0)),
                modified_time=file_data.get("modified_time"),
                created_time=file_data.get("created_time"),
                accessed_time=file_data.get("accessed_time"),
                volume_id=file_data.get("volume_id"),
                file_id=file_data.get("file_id"),
                is_accessible=file_data.get("is_accessible", True),
                is_symlink=file_data.get("is_symlink", False),
                is_protected=file_data.get("is_protected", False),
                is_deleted=False,
                indexed_at=utc_now_naive(),
            )
            self.session.add(rec)
        else:
            # If size or modified time changed, invalidate stale hashes
            if rec.size_bytes != file_data.get("size_bytes", rec.size_bytes):
                rec.partial_hash = None
                rec.sha256 = None
            for key, val in file_data.items():
                if hasattr(rec, key) and key not in ("id", "partial_hash", "sha256"):
                    setattr(rec, key, val)
            rec.is_deleted = False
            rec.indexed_at = utc_now_naive()

        self.session.flush()
        return rec, is_new

    def mark_deleted_by_path(self, path: str) -> Optional[FileRecord]:
        """Marks a file record as deleted."""
        rec = self.session.query(FileRecord).filter(FileRecord.path == path).first()
        if rec and not rec.is_deleted:
            rec.is_deleted = True
            rec.indexed_at = utc_now_naive()
            self.session.flush()
        return rec

    def rename_file(self, old_path: str, new_path: str, new_filename: str, new_parent: str, new_ext: str, new_cat: str) -> Optional[FileRecord]:
        """Updates file record when moved or renamed."""
        rec = self.session.query(FileRecord).filter(FileRecord.path == old_path).first()
        if rec:
            rec.path = new_path
            rec.filename = new_filename
            rec.parent_folder = new_parent
            rec.extension = new_ext
            rec.category = new_cat
            rec.indexed_at = utc_now_naive()
            self.session.flush()
        return rec

    def query_files(
        self,
        drive_id: Optional[int] = None,
        min_size: Optional[int] = None,
        max_size: Optional[int] = None,
        category: Optional[str] = None,
        extension: Optional[str] = None,
        folder_prefix: Optional[str] = None,
        search_query: Optional[str] = None,
        sort_by: str = "size_bytes",
        ascending: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[FileRecord], int]:
        """Paginated query with multiple filtering criteria."""
        q = self.session.query(FileRecord).filter(FileRecord.is_deleted == False)

        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)
        if min_size is not None:
            q = q.filter(FileRecord.size_bytes >= min_size)
        if max_size is not None:
            q = q.filter(FileRecord.size_bytes <= max_size)
        if category and category != "All":
            q = q.filter(FileRecord.category == category)
        if extension:
            ext_clean = extension.lower().lstrip(".")
            q = q.filter(FileRecord.extension == ext_clean)
        if folder_prefix:
            q = q.filter(FileRecord.parent_folder.startswith(folder_prefix))
        if search_query:
            term = f"%{search_query.strip()}%"
            q = q.filter(FileRecord.filename.ilike(term))

        total_count = q.count()

        # Sorting
        sort_col = getattr(FileRecord, sort_by, FileRecord.size_bytes)
        order_fn = asc if ascending else desc
        q = q.order_by(order_fn(sort_col))

        results = q.limit(limit).offset(offset).all()
        return results, total_count

    def get_large_files(
        self,
        min_bytes: int = 500 * 1024 * 1024,
        drive_id: Optional[int] = None,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> List[FileRecord]:
        """Fetches the largest files sorted descending."""
        q = self.session.query(FileRecord).filter(
            FileRecord.is_deleted == False,
            FileRecord.size_bytes >= min_bytes,
        )
        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)
        if category and category != "All":
            q = q.filter(FileRecord.category == category)

        return q.order_by(desc(FileRecord.size_bytes)).limit(limit).all()

    def get_all_duplicate_candidates(
        self,
        drive_id: Optional[int] = None,
        min_size: int = 1024,
    ) -> Dict[int, List[FileRecord]]:
        """
        High-performance single-query fetch of all files sharing identical sizes.
        Eliminates N+1 queries.
        """
        subq = (
            self.session.query(FileRecord.size_bytes)
            .filter(FileRecord.is_deleted == False, FileRecord.size_bytes >= min_size)
        )
        if drive_id:
            subq = subq.filter(FileRecord.drive_id == drive_id)
        subq = subq.group_by(FileRecord.size_bytes).having(func.count(FileRecord.id) > 1).subquery()

        q = (
            self.session.query(FileRecord)
            .filter(
                FileRecord.is_deleted == False,
                FileRecord.size_bytes.in_(subq.select()),
            )
        )
        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)

        rows = q.order_by(FileRecord.size_bytes.desc()).all()

        grouped: Dict[int, List[FileRecord]] = {}
        for r in rows:
            grouped.setdefault(r.size_bytes, []).append(r)
        return grouped

    def get_duplicate_candidates_by_size(self, drive_id: Optional[int] = None, min_size: int = 1024) -> List[int]:
        """Finds file sizes having 2 or more files (excluding zero-byte files)."""
        q = self.session.query(FileRecord.size_bytes).filter(
            FileRecord.is_deleted == False,
            FileRecord.size_bytes >= min_size,
        )
        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)
        
        q = q.group_by(FileRecord.size_bytes).having(func.count(FileRecord.id) > 1)
        return [row[0] for row in q.all()]

    def get_files_with_size(self, size_bytes: int, drive_id: Optional[int] = None) -> List[FileRecord]:
        """Gets all files sharing a specific byte size."""
        q = self.session.query(FileRecord).filter(
            FileRecord.is_deleted == False,
            FileRecord.size_bytes == size_bytes,
        )
        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)
        return q.all()

    def get_category_breakdown(self, drive_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Returns byte counts and file counts per file category."""
        q = self.session.query(
            FileRecord.category,
            func.sum(FileRecord.size_bytes).label("total_bytes"),
            func.count(FileRecord.id).label("file_count"),
        ).filter(FileRecord.is_deleted == False)

        if drive_id:
            q = q.filter(FileRecord.drive_id == drive_id)

        rows = q.group_by(FileRecord.category).all()
        return [
            {
                "category": r[0] or "Others",
                "total_bytes": r[1] or 0,
                "file_count": r[2] or 0,
            }
            for r in rows
        ]
