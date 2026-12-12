"""
Storage Analytics Engine
Aggregates file category distributions, storage trends, and recoverable space analysis.
Features short-interval in-memory caching for instantaneous UI rendering.
"""

from __future__ import annotations

import time
from typing import Dict, Any, List, Optional
from core.database import get_db
from repositories.file_repository import FileRepository
from repositories.folder_repository import FolderRepository
from repositories.duplicate_repository import DuplicateRepository
from repositories.drive_repository import DriveRepository


class StorageAnalyticsEngine:
    """Generates analytics reports and file distributions with short-TTL caching."""

    _cache: Dict[str, Any] = {}
    _cache_timestamp: float = 0.0
    _CACHE_TTL_SECONDS: float = 30.0

    @classmethod
    def invalidate_cache(cls) -> None:
        cls._cache.clear()
        cls._cache_timestamp = 0.0

    @classmethod
    def get_dashboard_summary(cls, drive_id: Optional[int] = None) -> Dict[str, Any]:
        """Provides high-level dashboard metrics with fast in-memory caching."""
        cache_key = f"dash_{drive_id}"
        now = time.time()
        if cache_key in cls._cache and (now - cls._cache_timestamp) < cls._CACHE_TTL_SECONDS:
            return cls._cache[cache_key]

        with get_db() as session:
            file_repo = FileRepository(session)
            folder_repo = FolderRepository(session)
            dup_repo = DuplicateRepository(session)
            drive_repo = DriveRepository(session)

            # Drives
            drives = drive_repo.list_all()
            total_storage = sum(d.total_bytes for d in drives)
            used_storage = sum(d.used_bytes for d in drives)
            free_storage = sum(d.free_bytes for d in drives)

            # Categories
            categories = file_repo.get_category_breakdown(drive_id=drive_id)

            # Duplicate stats
            dup_stats = dup_repo.get_total_duplicate_stats()

            # Top largest files
            largest_files = file_repo.get_large_files(drive_id=drive_id, limit=5)

            # Top largest folders
            largest_folders = folder_repo.get_top_folders(drive_id=drive_id, limit=5)

            result = {
                "drives_count": len(drives),
                "total_storage_bytes": total_storage,
                "used_storage_bytes": used_storage,
                "free_storage_bytes": free_storage,
                "category_distribution": categories,
                "duplicate_stats": dup_stats,
                "largest_files": [
                    {
                        "filename": f.filename,
                        "path": f.path,
                        "size_bytes": f.size_bytes,
                        "category": f.category,
                    }
                    for f in largest_files
                ],
                "largest_folders": [
                    {
                        "folder_name": f.folder_name,
                        "path": f.path,
                        "recursive_size_bytes": f.recursive_size_bytes,
                        "file_count": f.recursive_file_count,
                    }
                    for f in largest_folders
                ],
            }

            cls._cache[cache_key] = result
            cls._cache_timestamp = now
            return result
