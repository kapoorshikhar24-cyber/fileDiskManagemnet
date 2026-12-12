"""
Engines package - Core storage intelligence, traversal, analysis, and cleanup engines.
"""

from engines.scanner.scanner import SmartScanner, fast_categorize_extension
from engines.duplicate_detector.detector import DuplicateDetectionEngine
from engines.drive_discovery.detector import DriveDiscoveryEngine
from engines.drive_health.health_monitor import DriveHealthMonitor
from engines.folder_analyzer.analyzer import FolderAnalyzer
from engines.large_file_finder.finder import LargeFileFinder
from engines.recommendation.engine import RecommendationEngine
from engines.cleanup.cleanup_manager import CleanupManager
from engines.storage_analytics.analytics import StorageAnalyticsEngine

__all__ = [
    "SmartScanner",
    "fast_categorize_extension",
    "DuplicateDetectionEngine",
    "DriveDiscoveryEngine",
    "DriveHealthMonitor",
    "FolderAnalyzer",
    "LargeFileFinder",
    "RecommendationEngine",
    "CleanupManager",
    "StorageAnalyticsEngine",
]
