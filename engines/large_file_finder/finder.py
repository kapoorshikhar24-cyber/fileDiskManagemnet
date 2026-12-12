"""
Large File Finder Engine
Filters, ranks, and retrieves large files exceeding configurable storage thresholds.
"""

from __future__ import annotations

from typing import List, Optional, Tuple, Dict, Any
from core.config import settings
from core.database import get_db
from models.file import FileRecord
from repositories.file_repository import FileRepository


class LargeFileFinder:
    """Finds storage-heavy files across drives and folders."""

    THRESHOLDS = {
        "very_large": settings.very_large_threshold,   # 5 GB
        "large": settings.large_threshold,             # 1 GB
        "medium": settings.medium_threshold,           # 500 MB
        "small": 100 * 1024 * 1024,                    # 100 MB
        "small50": 50 * 1024 * 1024,                   # 50 MB
        "small10": 10 * 1024 * 1024,                   # 10 MB
    }

    @classmethod
    def query_large_files(
        cls,
        tier: str = "medium",
        custom_min_bytes: Optional[int] = None,
        drive_id: Optional[int] = None,
        category: Optional[str] = None,
        extension: Optional[str] = None,
        folder_prefix: Optional[str] = None,
        search_query: Optional[str] = None,
        sort_by: str = "size_bytes",
        ascending: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Queries large files using selected threshold tier and filters."""
        min_bytes = custom_min_bytes if custom_min_bytes is not None else cls.THRESHOLDS.get(tier, settings.medium_threshold)

        with get_db() as session:
            repo = FileRepository(session)
            records, total = repo.query_files(
                drive_id=drive_id,
                min_size=min_bytes,
                category=category,
                extension=extension,
                folder_prefix=folder_prefix,
                search_query=search_query,
                sort_by=sort_by,
                ascending=ascending,
                limit=limit,
                offset=offset,
            )

            results = [
                {
                    "id": r.id,
                    "filename": r.filename,
                    "path": r.path,
                    "size_bytes": r.size_bytes,
                    "category": r.category,
                    "extension": r.extension,
                    "modified_time": r.modified_time.isoformat() if r.modified_time else None,
                    "is_protected": r.is_protected,
                }
                for r in records
            ]
            return results, total

