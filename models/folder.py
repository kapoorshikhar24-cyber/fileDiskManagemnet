"""
Folder Record Model - Stores folder hierarchy, size calculations, and treemap metrics.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class FolderRecord(Base):
    __tablename__ = "folders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    drive_id = Column(Integer, ForeignKey("drives.id", ondelete="CASCADE"), nullable=False)
    scan_session_id = Column(Integer, ForeignKey("scan_sessions.id", ondelete="CASCADE"), nullable=True, index=True)

    path = Column(String(1024), nullable=False, index=True)
    parent_path = Column(String(1024), nullable=True)
    folder_name = Column(String(255), nullable=False)
    depth = Column(Integer, default=0)

    direct_file_count = Column(Integer, default=0)
    direct_size_bytes = Column(BigInteger, default=0)
    recursive_file_count = Column(Integer, default=0)
    recursive_size_bytes = Column(BigInteger, default=0)

    is_empty = Column(Boolean, default=False, index=True)
    is_accessible = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now_naive)

    # Relationships
    drive = relationship("Drive", back_populates="folders")

    __table_args__ = (
        Index("idx_folder_drive_size", "drive_id", "recursive_size_bytes"),
        Index("idx_folder_parent_path", "parent_path"),
    )

