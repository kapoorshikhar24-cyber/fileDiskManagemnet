"""
Drive Model - Represents physical and logical drives/partitions.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime
from sqlalchemy.orm import relationship
from core.database import Base
from core.datetime_utils import utc_now_naive


class Drive(Base):
    __tablename__ = "drives"

    id = Column(Integer, primary_key=True, autoincrement=True)
    letter = Column(String(10), unique=True, nullable=False, index=True)  # e.g., "C:", "D:"
    label = Column(String(255), default="")
    filesystem = Column(String(50), default="NTFS")
    drive_type = Column(String(50), default="Fixed")  # Fixed, Removable, Network, Optical, etc.
    media_type = Column(String(50), default="SSD")    # SSD, HDD, USB, Unknown
    bus_type = Column(String(50), default="")         # NVMe, SATA, USB
    model = Column(String(255), default="")
    
    total_bytes = Column(BigInteger, default=0)
    used_bytes = Column(BigInteger, default=0)
    free_bytes = Column(BigInteger, default=0)

    is_accessible = Column(Boolean, default=True)
    is_monitored = Column(Boolean, default=True)
    
    last_scanned_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now_naive)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)

    # Relationships
    scan_sessions = relationship("ScanSession", back_populates="drive", cascade="all, delete-orphan")
    files = relationship("FileRecord", back_populates="drive", cascade="all, delete-orphan")
    folders = relationship("FolderRecord", back_populates="drive", cascade="all, delete-orphan")
    snapshots = relationship("StorageSnapshot", back_populates="drive", cascade="all, delete-orphan")

