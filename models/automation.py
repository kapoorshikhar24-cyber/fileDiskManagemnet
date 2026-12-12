"""
Automation Job Model - Background Scan and Monitoring Schedules.
"""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from core.database import Base
from core.datetime_utils import utc_now_naive


class AutomationJob(Base):
    __tablename__ = "automation_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    job_type = Column(String(50), nullable=False)  # CAPACITY_CHECK, INCREMENTAL_SCAN, FULL_SCAN, DUPLICATE_CHECK
    schedule_interval = Column(String(50), default="DAILY")  # HOURLY, DAILY, WEEKLY, MONTHLY
    cron_expression = Column(String(100), nullable=True)
    
    is_enabled = Column(Boolean, default=True)
    last_run = Column(DateTime, nullable=True)
    next_run = Column(DateTime, nullable=True)
    status = Column(String(50), default="IDLE")  # IDLE, RUNNING, COMPLETED, FAILED
    last_result = Column(Text, default="")
    created_at = Column(DateTime, default=utc_now_naive)

