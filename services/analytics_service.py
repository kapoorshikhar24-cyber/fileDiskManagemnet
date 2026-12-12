"""
Analytics Service - Bridges storage analytics, duplicates, and recommendation engines.
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional
from engines.storage_analytics.analytics import StorageAnalyticsEngine
from engines.large_file_finder.finder import LargeFileFinder
from engines.duplicate_detector.detector import DuplicateDetectionEngine
from engines.folder_analyzer.analyzer import FolderAnalyzer
from engines.recommendation.engine import RecommendationEngine
from core.database import get_db
from repositories.duplicate_repository import DuplicateRepository
from repositories.recommendation_repository import RecommendationRepository


class AnalyticsService:
    @staticmethod
    def get_dashboard(drive_id: Optional[int] = None) -> Dict[str, Any]:
        return StorageAnalyticsEngine.get_dashboard_summary(drive_id=drive_id)

    @staticmethod
    def get_large_files(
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
    ) -> Dict[str, Any]:
        files, total = LargeFileFinder.query_large_files(
            tier=tier,
            custom_min_bytes=custom_min_bytes,
            drive_id=drive_id,
            category=category,
            extension=extension,
            folder_prefix=folder_prefix,
            search_query=search_query,
            sort_by=sort_by,
            ascending=ascending,
            limit=limit,
            offset=offset,
        )
        return {"items": files, "total": total}

    @staticmethod
    def run_duplicate_analysis(drive_id: Optional[int] = None, min_size: int = 1024) -> int:
        return DuplicateDetectionEngine.find_duplicates(drive_id=drive_id, min_size=min_size)

    @staticmethod
    def get_duplicates(category: Optional[str] = None, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with get_db() as session:
            repo = DuplicateRepository(session)
            groups = repo.get_groups(category=category, limit=limit, offset=offset)
            results = []
            for g in groups:
                results.append(
                    {
                        "id": g.id,
                        "sha256": g.sha256,
                        "size_bytes": g.size_bytes,
                        "file_count": g.file_count,
                        "wasted_bytes": g.wasted_bytes,
                        "category": g.category,
                        "items": [
                            {
                                "id": item.id,
                                "path": item.path,
                                "is_suggested_original": item.is_suggested_original,
                            }
                            for item in g.items
                        ],
                    }
                )
            return results

    @staticmethod
    def get_folder_treemap(root_path: str, max_depth: int = 2) -> Dict[str, Any]:
        return FolderAnalyzer.get_treemap_data(target_root=root_path, max_depth=max_depth)

    @staticmethod
    def get_folder_breakdown(folder_path: str, drive_id: Optional[int] = None) -> Dict[str, Any]:
        return FolderAnalyzer.get_folder_breakdown(target_path=folder_path, drive_id=drive_id)

    @staticmethod
    def get_empty_folders(drive_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
        return FolderAnalyzer.get_empty_folders(drive_id=drive_id, limit=limit)

    @staticmethod
    def get_top_folders(drive_id: Optional[int] = None, limit: int = 25) -> List[Dict[str, Any]]:
        return FolderAnalyzer.get_top_folders(drive_id=drive_id, limit=limit)

    @staticmethod
    def generate_recommendations(drive_id: Optional[int] = None) -> int:
        return RecommendationEngine.generate_recommendations(drive_id=drive_id)

    @staticmethod
    def get_recommendations(risk_level: Optional[str] = None, rec_type: Optional[str] = None) -> List[Dict[str, Any]]:
        with get_db() as session:
            repo = RecommendationRepository(session)
            recs = repo.get_recommendations(risk_level=risk_level, rec_type=rec_type)
            return [
                {
                    "id": r.id,
                    "name": r.name,
                    "path": r.path,
                    "size_bytes": r.size_bytes,
                    "type": r.recommendation_type,
                    "risk_level": r.risk_level,
                    "reason": r.reason,
                    "suggested_action": r.suggested_action,
                    "last_modified": r.last_modified_date.isoformat() if r.last_modified_date else None,
                }
                for r in recs
            ]

    @staticmethod
    def prune_empty_folders(folder_paths: List[str]) -> Dict[str, Any]:
        return FolderAnalyzer.prune_empty_folders(folder_paths)

