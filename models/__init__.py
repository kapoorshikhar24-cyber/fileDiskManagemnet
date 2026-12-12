"""
Models package initialization.
Exports all database entities.
"""

from core.database import Base
from models.drive import Drive
from models.scan import ScanSession, ScanError
from models.file import FileRecord
from models.folder import FolderRecord
from models.duplicate import DuplicateGroup, DuplicateItem, FileHash
from models.recommendation import Recommendation
from models.cleanup import CleanupJob, CleanupItem
from models.analytics import StorageSnapshot, FolderSnapshotItem, ActivityLog, Setting
from models.automation import AutomationJob

__all__ = [
    "Base",
    "Drive",
    "ScanSession",
    "ScanError",
    "FileRecord",
    "FolderRecord",
    "DuplicateGroup",
    "DuplicateItem",
    "FileHash",
    "Recommendation",
    "CleanupJob",
    "CleanupItem",
    "StorageSnapshot",
    "FolderSnapshotItem",
    "ActivityLog",
    "Setting",
    "AutomationJob",
]

