"""
Cleanup Job and Cleanup Item Models
Audit log for all user-approved file deletions / recycle operations.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, DateTime, ForeignKey, Text, Float
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class CleanupJob(Base):
    __tablename__ = "cleanup_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    status = Column(String(50), default="PENDING")  # PENDING, IN_PROGRESS, COMPLETED, FAILED
    total_items = Column(Integer, default=0)
    total_bytes_requested = Column(BigInteger, default=0)
    total_bytes_freed = Column(BigInteger, default=0)
    
    started_at = Column(DateTime, default=utc_now_naive)
    completed_at = Column(DateTime, nullable=True)

    items = relationship("CleanupItem", back_populates="job", cascade="all, delete-orphan")


class CleanupItem(Base):
    __tablename__ = "cleanup_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cleanup_job_id = Column(Integer, ForeignKey("cleanup_jobs.id", ondelete="CASCADE"), nullable=False, index=True)

    file_path = Column(String(1024), nullable=False)
    file_size = Column(BigInteger, default=0)
    original_modified_time = Column(Float, nullable=True)  # Unix timestamp for validation
    
    volume_id = Column(String(100), nullable=True)
    file_id = Column(String(100), nullable=True)
    
    target_operation = Column(String(50), default="RECYCLE_BIN")  # RECYCLE_BIN, PERMANENT
    status = Column(String(50), default="PENDING")  # PENDING, SUCCESS, FAILED, INVALIDATED, ABORTED
    error_details = Column(Text, default="")
    
    approved_at = Column(DateTime, default=utc_now_naive)
    executed_at = Column(DateTime, nullable=True)

    job = relationship("CleanupJob", back_populates="items")

