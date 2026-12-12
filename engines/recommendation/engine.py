"""
Cleanup Recommendation Engine
Analyzes indexed files and patterns to surface safe, prioritized cleanup candidates.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from core.database import get_db
from core.datetime_utils import utc_now_naive, to_naive_datetime
from core.security import SecurityValidator
from models.file import FileRecord
from models.duplicate import DuplicateItem
from repositories.file_repository import FileRepository
from repositories.folder_repository import FolderRepository
from repositories.duplicate_repository import DuplicateRepository
from repositories.recommendation_repository import RecommendationRepository


class RecommendationEngine:
    """Surfaces cleanup opportunities with risk classifications."""

    @classmethod
    def generate_recommendations(cls, drive_id: Optional[int] = None) -> int:
        """
        Runs heuristics to identify cleanup candidates.
        Returns total recommendations generated.
        """
        with get_db() as session:
            rec_repo = RecommendationRepository(session)
            file_repo = FileRepository(session)
            folder_repo = FolderRepository(session)
            dup_repo = DuplicateRepository(session)

            rec_repo.clear_all()
            count = 0

            # 1. Temporary Files (Low Risk)
            # Find files with category 'Temporary' or extensions tmp, temp, log
            temp_files, _ = file_repo.query_files(
                drive_id=drive_id,
                category="Temporary",
                limit=200,
            )
            for f in temp_files:
                is_prot, _ = SecurityValidator.is_protected_path(f.path)
                if not is_prot:
                    rec_repo.add_recommendation(
                        name=f.filename,
                        path=f.path,
                        size_bytes=f.size_bytes,
                        rec_type="TEMP_FILE",
                        risk_level="LOW",
                        reason=f"Temporary file (extension .{f.extension}) rarely needed after execution.",
                        suggested_action="Move to Recycle Bin",
                        file_id=f.id,
                        last_modified=f.modified_time,
                    )
                    count += 1

            # 2. Empty Folders (Low Risk)
            empty_folders = folder_repo.get_empty_folders(drive_id=drive_id, limit=50)
            for ef in empty_folders:
                is_prot, _ = SecurityValidator.is_protected_path(ef.path)
                if not is_prot:
                    rec_repo.add_recommendation(
                        name=ef.folder_name,
                        path=ef.path,
                        size_bytes=0,
                        rec_type="EMPTY_FOLDER",
                        risk_level="LOW",
                        reason="Folder is completely empty and consumes directory indexing space.",
                        suggested_action="Delete empty folder",
                        folder_id=ef.id,
                    )
                    count += 1

            # 3. Old Downloads (> 90 days modified) (Medium Risk)
            cutoff_date = utc_now_naive() - timedelta(days=90)
            downloads_query = session.query(FileRecord).filter(
                FileRecord.is_deleted == False,
                FileRecord.parent_folder.ilike("%downloads%"),
                FileRecord.modified_time <= cutoff_date,
            ).limit(100).all()

            now_naive = utc_now_naive()
            for df in downloads_query:
                is_prot, _ = SecurityValidator.is_protected_path(df.path)
                if not is_prot:
                    mtime_dt = to_naive_datetime(df.modified_time)
                    days_old = (now_naive - mtime_dt).days if mtime_dt else 90
                    rec_repo.add_recommendation(
                        name=df.filename,
                        path=df.path,
                        size_bytes=df.size_bytes,
                        rec_type="OLD_DOWNLOAD",
                        risk_level="MEDIUM",
                        reason=f"Downloaded file unused for {days_old} days.",
                        suggested_action="Review and move to Recycle Bin",
                        file_id=df.id,
                        last_modified=df.modified_time,
                    )
                    count += 1

            # 4. Duplicate Copies (copies that are not original) (Medium Risk)
            dup_items = session.query(DuplicateItem).filter(
                DuplicateItem.is_suggested_original == False
            ).limit(100).all()

            for ditem in dup_items:
                f_rec = ditem.file_record
                if f_rec and not f_rec.is_deleted:
                    is_prot, _ = SecurityValidator.is_protected_path(ditem.path)
                    if not is_prot:
                        rec_repo.add_recommendation(
                            name=f_rec.filename,
                            path=ditem.path,
                            size_bytes=f_rec.size_bytes,
                            rec_type="DUPLICATE",
                            risk_level="MEDIUM",
                            reason="Identical content verified against another file copy on disk.",
                            suggested_action="Remove duplicate copy to Recycle Bin",
                            file_id=f_rec.id,
                            last_modified=f_rec.modified_time,
                        )
                        count += 1

            # 5. Large Archives (> 1 GB) (Medium Risk)
            large_archives = file_repo.get_large_files(
                min_bytes=1024 * 1024 * 1024,
                drive_id=drive_id,
                category="Archives",
                limit=30,
            )
            for arc in large_archives:
                is_prot, _ = SecurityValidator.is_protected_path(arc.path)
                if not is_prot:
                    rec_repo.add_recommendation(
                        name=arc.filename,
                        path=arc.path,
                        size_bytes=arc.size_bytes,
                        rec_type="LARGE_ARCHIVE",
                        risk_level="MEDIUM",
                        reason=f"Large archive file ({round(arc.size_bytes / (1024**3), 2)} GB) consuming significant storage.",
                        suggested_action="Extract or archive to secondary storage",
                        file_id=arc.id,
                        last_modified=arc.modified_time,
                    )
                    count += 1

            return count

