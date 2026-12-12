"""
Cold Storage & Data Age Heatmap Analyzer
Categorizes indexed storage into chronological age tiers based on file last modified/accessed dates:
- Recent (< 30 days)
- Active (1 to 6 months)
- Dormant (6 to 12 months)
- Cold (1 to 2 years)
- Frozen / Archive (> 2 years)
Helps users identify forgotten gigabytes of stale assets, dormant archives, and abandoned downloads.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

from core.database import get_db
from models.file import FileRecord
from core.datetime_utils import format_bytes

logger = logging.getLogger(__name__)


class ColdStorageAnalyzer:
    """Analyzes filesystem age distribution and surfaces dormant, cold assets."""

    @classmethod
    def analyze_age_distribution(cls, drive_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Calculates file count and byte footprint across 5 distinct chronological age tiers.
        """
        now = datetime.now()
        t30 = now - timedelta(days=30)
        t180 = now - timedelta(days=180)
        t365 = now - timedelta(days=365)
        t730 = now - timedelta(days=730)

        tiers = {
            "recent": {"label": "Recent (< 30 Days)", "color": "#00d26a", "bytes": 0, "count": 0, "icon": "🟢"},
            "active": {"label": "Active (1 – 6 Months)", "color": "#60cdff", "bytes": 0, "count": 0, "icon": "🟡"},
            "dormant": {"label": "Dormant (6 – 12 Months)", "color": "#ffaa00", "bytes": 0, "count": 0, "icon": "🟠"},
            "cold": {"label": "Cold (1 – 2 Years)", "color": "#f87171", "bytes": 0, "count": 0, "icon": "🔵"},
            "frozen": {"label": "Deep Freeze (> 2 Years)", "color": "#a78bfa", "bytes": 0, "count": 0, "icon": "🧊"},
        }

        from sqlalchemy import func, case

        with get_db() as session:
            q = session.query(
                func.count(FileRecord.id),
                func.coalesce(func.sum(FileRecord.size_bytes), 0),
                # Recent (>= t30)
                func.coalesce(func.sum(case((FileRecord.modified_time >= t30, FileRecord.size_bytes), else_=0)), 0),
                func.count(case((FileRecord.modified_time >= t30, 1), else_=None)),
                # Active (t180 to t30)
                func.coalesce(func.sum(case(((FileRecord.modified_time < t30) & (FileRecord.modified_time >= t180), FileRecord.size_bytes), else_=0)), 0),
                func.count(case(((FileRecord.modified_time < t30) & (FileRecord.modified_time >= t180), 1), else_=None)),
                # Dormant (t365 to t180 or NULL)
                func.coalesce(func.sum(case((((FileRecord.modified_time < t180) & (FileRecord.modified_time >= t365)) | (FileRecord.modified_time == None), FileRecord.size_bytes), else_=0)), 0),
                func.count(case((((FileRecord.modified_time < t180) & (FileRecord.modified_time >= t365)) | (FileRecord.modified_time == None), 1), else_=None)),
                # Cold (t730 to t365)
                func.coalesce(func.sum(case(((FileRecord.modified_time < t365) & (FileRecord.modified_time >= t730), FileRecord.size_bytes), else_=0)), 0),
                func.count(case(((FileRecord.modified_time < t365) & (FileRecord.modified_time >= t730), 1), else_=None)),
                # Frozen (< t730)
                func.coalesce(func.sum(case(((FileRecord.modified_time != None) & (FileRecord.modified_time < t730), FileRecord.size_bytes), else_=0)), 0),
                func.count(case(((FileRecord.modified_time != None) & (FileRecord.modified_time < t730), 1), else_=None)),
            ).filter(FileRecord.is_deleted == False)

            if drive_id:
                q = q.filter(FileRecord.drive_id == drive_id)

            row = q.first()
            if row:
                total_files = row[0] or 0
                total_bytes = row[1] or 0
                tiers["recent"]["bytes"] = row[2] or 0
                tiers["recent"]["count"] = row[3] or 0
                tiers["active"]["bytes"] = row[4] or 0
                tiers["active"]["count"] = row[5] or 0
                tiers["dormant"]["bytes"] = row[6] or 0
                tiers["dormant"]["count"] = row[7] or 0
                tiers["cold"]["bytes"] = row[8] or 0
                tiers["cold"]["count"] = row[9] or 0
                tiers["frozen"]["bytes"] = row[10] or 0
                tiers["frozen"]["count"] = row[11] or 0

        # Format tiers
        for key, val in tiers.items():
            pct = round((val["bytes"] / max(1, total_bytes)) * 100, 1)
            val["percent"] = pct
            val["formatted_bytes"] = format_bytes(val["bytes"])

        reclaimable_cold_bytes = tiers["cold"]["bytes"] + tiers["frozen"]["bytes"]

        return {
            "total_bytes": total_bytes,
            "total_files": total_files,
            "formatted_total": format_bytes(total_bytes),
            "reclaimable_cold_bytes": reclaimable_cold_bytes,
            "formatted_cold": format_bytes(reclaimable_cold_bytes),
            "tiers": tiers,
        }

    @classmethod
    def get_coldest_files(cls, drive_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Retrieves top largest files that have not been modified in > 1 year (> 365 days).
        """
        one_year_ago = datetime.now() - timedelta(days=365)
        cold_files: List[Dict[str, Any]] = []

        with get_db() as session:
            q = session.query(FileRecord).filter(
                FileRecord.is_deleted == False,
                FileRecord.modified_time != None,
                FileRecord.modified_time < one_year_ago,
            )
            if drive_id:
                q = q.filter(FileRecord.drive_id == drive_id)

            records = q.order_by(FileRecord.size_bytes.desc()).limit(limit).all()

            for r in records:
                days_old = (datetime.now() - r.modified_time).days if r.modified_time else 365
                cold_files.append({
                    "id": r.id,
                    "filename": r.filename,
                    "path": r.path,
                    "size_bytes": r.size_bytes,
                    "formatted_size": format_bytes(r.size_bytes),
                    "modified_time": r.modified_time.strftime("%Y-%m-%d") if r.modified_time else "Unknown",
                    "days_old": days_old,
                    "category": r.category or "Unknown",
                })

        return cold_files
