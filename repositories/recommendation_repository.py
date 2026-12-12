"""
Recommendation Repository - Data access layer for cleanup recommendations.
"""

from __future__ import annotations

from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from models.recommendation import Recommendation


class RecommendationRepository:
    def __init__(self, session: Session):
        self.session = session

    def add_recommendation(
        self,
        name: str,
        path: str,
        size_bytes: int,
        rec_type: str,
        risk_level: str,
        reason: str,
        suggested_action: str = "Move to Recycle Bin",
        file_id: Optional[int] = None,
        folder_id: Optional[int] = None,
        last_modified=None,
    ) -> Recommendation:
        rec = Recommendation(
            name=name,
            path=path,
            size_bytes=size_bytes,
            recommendation_type=rec_type,
            risk_level=risk_level,
            reason=reason,
            suggested_action=suggested_action,
            file_id=file_id,
            folder_id=folder_id,
            last_modified_date=last_modified,
        )
        self.session.add(rec)
        self.session.flush()
        return rec

    def get_recommendations(
        self,
        risk_level: Optional[str] = None,
        rec_type: Optional[str] = None,
        limit: int = 100,
    ) -> List[Recommendation]:
        q = self.session.query(Recommendation).filter(Recommendation.is_dismissed == False)
        if risk_level and risk_level != "All":
            q = q.filter(Recommendation.risk_level == risk_level)
        if rec_type and rec_type != "All":
            q = q.filter(Recommendation.recommendation_type == rec_type)
        return q.order_by(desc(Recommendation.size_bytes)).limit(limit).all()

    def get_summary(self) -> dict:
        q = self.session.query(
            Recommendation.risk_level,
            func.count(Recommendation.id),
            func.coalesce(func.sum(Recommendation.size_bytes), 0),
        ).filter(Recommendation.is_dismissed == False).group_by(Recommendation.risk_level).all()

        summary = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "total_bytes": 0, "total_items": 0}
        for risk, count, bytes_sum in q:
            summary[risk] = count
            summary["total_bytes"] += bytes_sum
            summary["total_items"] += count
        return summary

    def clear_all(self) -> None:
        self.session.query(Recommendation).delete()
        self.session.flush()

