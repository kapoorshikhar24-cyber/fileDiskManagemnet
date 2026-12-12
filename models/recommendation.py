"""
Cleanup Recommendation Model
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey, Index, Text
from core.database import Base
from core.datetime_utils import utc_now_naive


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_id = Column(Integer, ForeignKey("files.id", ondelete="CASCADE"), nullable=True, index=True)
    folder_id = Column(Integer, ForeignKey("folders.id", ondelete="CASCADE"), nullable=True, index=True)

    name = Column(String(255), nullable=False)
    path = Column(String(1024), nullable=False, index=True)
    size_bytes = Column(BigInteger, default=0, index=True)
    last_modified_date = Column(DateTime, nullable=True)

    recommendation_type = Column(String(50), nullable=False, index=True)  # TEMP_FILE, OLD_DOWNLOAD, DUPLICATE, EMPTY_FOLDER, LARGE_ARCHIVE, OLD_LOG
    risk_level = Column(String(20), default="LOW", index=True)  # LOW, MEDIUM, HIGH
    reason = Column(Text, default="")
    suggested_action = Column(String(255), default="Move to Recycle Bin")

    is_reviewed = Column(Boolean, default=False)
    is_dismissed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now_naive)

    __table_args__ = (
        Index("idx_rec_risk_size", "risk_level", "size_bytes"),
    )

