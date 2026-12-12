"""
Analytics, Snapshots, Settings & Activity Log Models
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class StorageSnapshot(Base):
    __tablename__ = "storage_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    drive_id = Column(Integer, ForeignKey("drives.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp = Column(DateTime, default=utc_now_naive, index=True)
    label = Column(String(255), default="System Snapshot", nullable=True)
    used_bytes = Column(BigInteger, default=0)
    free_bytes = Column(BigInteger, default=0)
    total_bytes = Column(BigInteger, default=0)

    drive = relationship("Drive", back_populates="snapshots")
    folder_items = relationship("FolderSnapshotItem", back_populates="snapshot", cascade="all, delete-orphan")


class FolderSnapshotItem(Base):
    __tablename__ = "folder_snapshot_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    snapshot_id = Column(Integer, ForeignKey("storage_snapshots.id", ondelete="CASCADE"), nullable=False, index=True)
    path = Column(String(1024), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    size_bytes = Column(BigInteger, default=0)
    files_count = Column(Integer, default=0)

    snapshot = relationship("StorageSnapshot", back_populates="folder_items")



class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    level = Column(String(20), default="INFO", index=True)  # INFO, WARNING, ERROR
    category = Column(String(50), default="SYSTEM", index=True)  # SCAN, CLEANUP, DRIVE, AUTOMATION
    message = Column(Text, nullable=False)
    details = Column(Text, default="")
    timestamp = Column(DateTime, default=utc_now_naive, index=True)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)

