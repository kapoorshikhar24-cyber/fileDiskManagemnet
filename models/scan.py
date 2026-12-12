"""
Scan Session & Scan Error Models
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, DateTime, ForeignKey, Float, Text
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class ScanSession(Base):
    __tablename__ = "scan_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    drive_id = Column(Integer, ForeignKey("drives.id", ondelete="SET NULL"), nullable=True, index=True)
    scan_type = Column(String(50), default="FULL")  # FULL, SELECTIVE, QUICK, DUPLICATE, INCREMENTAL
    target_path = Column(String(1024), default="")
    status = Column(String(50), default="PENDING", index=True)  # PENDING, RUNNING, PAUSED, COMPLETED, CANCELLED, FAILED
    
    total_files_found = Column(Integer, default=0)
    total_folders_found = Column(Integer, default=0)
    total_bytes_scanned = Column(BigInteger, default=0)
    total_errors = Column(Integer, default=0)
    
    progress_percentage = Column(Float, default=0.0)
    current_folder = Column(String(1024), default="")
    checkpoint_path = Column(String(1024), default="")

    started_at = Column(DateTime, default=utc_now_naive)
    completed_at = Column(DateTime, nullable=True)

    # Relationships
    drive = relationship("Drive", back_populates="scan_sessions")
    errors = relationship("ScanError", back_populates="scan_session", cascade="all, delete-orphan")
    files = relationship("FileRecord", back_populates="scan_session", cascade="all, delete-orphan")


class ScanError(Base):
    __tablename__ = "scan_errors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    scan_session_id = Column(Integer, ForeignKey("scan_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    path = Column(String(1024), nullable=False)
    error_type = Column(String(100), default="ACCESS_DENIED")
    error_message = Column(Text, default="")
    occurred_at = Column(DateTime, default=utc_now_naive)

    scan_session = relationship("ScanSession", back_populates="errors")

