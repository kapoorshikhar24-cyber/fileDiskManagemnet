"""
File Record Model - Stores indexed file metadata.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class FileRecord(Base):
    __tablename__ = "files"

    id = Column(Integer, primary_key=True, autoincrement=True)
    drive_id = Column(Integer, ForeignKey("drives.id", ondelete="CASCADE"), nullable=False)
    scan_session_id = Column(Integer, ForeignKey("scan_sessions.id", ondelete="CASCADE"), nullable=True, index=True)

    path = Column(String(1024), nullable=False)
    parent_folder = Column(String(1024), nullable=False)
    filename = Column(String(255), nullable=False, index=True)
    extension = Column(String(50), default="", index=True)
    category = Column(String(50), default="Others")

    size_bytes = Column(BigInteger, default=0)
    allocated_size_bytes = Column(BigInteger, nullable=True)

    modified_time = Column(DateTime, nullable=True)
    created_time = Column(DateTime, nullable=True)
    accessed_time = Column(DateTime, nullable=True)

    # Hard-link and content fingerprinting
    volume_id = Column(String(100), nullable=True)
    file_id = Column(String(100), nullable=True)
    partial_hash = Column(String(64), nullable=True)
    sha256 = Column(String(64), nullable=True)

    is_accessible = Column(Boolean, default=True)
    is_symlink = Column(Boolean, default=False)
    is_protected = Column(Boolean, default=False)
    is_deleted = Column(Boolean, default=False)

    indexed_at = Column(DateTime, default=utc_now_naive)

    # Relationships
    drive = relationship("Drive", back_populates="files")
    scan_session = relationship("ScanSession", back_populates="files")

    __table_args__ = (
        Index("idx_file_path", "path", unique=False),
        Index("idx_file_cat_del_size", "is_deleted", "category", "size_bytes"),
        Index("idx_file_del_size", "is_deleted", "size_bytes"),
        Index("idx_file_del_drive_size", "is_deleted", "drive_id", "size_bytes"),
        Index("idx_file_del_parent", "is_deleted", "parent_folder"),
        Index("idx_file_vol_fileid", "volume_id", "file_id"),
    )

