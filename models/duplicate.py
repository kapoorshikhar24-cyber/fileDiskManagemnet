"""
Duplicate Models - Duplicate Groups, Duplicate Items, and Content Fingerprints.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sha256 = Column(String(64), nullable=False, index=True)
    size_bytes = Column(BigInteger, nullable=False, index=True)
    file_count = Column(Integer, default=2)
    wasted_bytes = Column(BigInteger, default=0, index=True)  # size_bytes * (file_count - 1)
    category = Column(String(50), default="Others")
    created_at = Column(DateTime, default=utc_now_naive)

    items = relationship("DuplicateItem", back_populates="group", cascade="all, delete-orphan")


class DuplicateItem(Base):
    __tablename__ = "duplicate_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column(Integer, ForeignKey("duplicate_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    file_record_id = Column(Integer, ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True)
    path = Column(String(1024), nullable=False)
    is_suggested_original = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now_naive)

    group = relationship("DuplicateGroup", back_populates="items")
    file_record = relationship("FileRecord")


class FileHash(Base):
    __tablename__ = "file_hashes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_id = Column(Integer, ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True)
    partial_hash = Column(String(64), index=True)
    sha256 = Column(String(64), index=True)
    calculated_at = Column(DateTime, default=utc_now_naive)

