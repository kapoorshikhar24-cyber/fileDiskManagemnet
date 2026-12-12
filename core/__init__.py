"""
Core package - Runtime configuration, database engine, security validation, and events.
"""

from core.config import settings
from core.database import init_db, get_db, engine, SessionLocal, Base
from core.events import event_bus, ScanProgressEvent
from core.security import SecurityValidator
from core.exceptions import (
    DriveManagerException,
    ProtectedFileException,
    StaleFileException,
    ScanCancelledException,
)

__all__ = [
    "settings",
    "init_db",
    "get_db",
    "engine",
    "SessionLocal",
    "Base",
    "event_bus",
    "ScanProgressEvent",
    "SecurityValidator",
    "DriveManagerException",
    "ProtectedFileException",
    "StaleFileException",
    "ScanCancelledException",
]

