"""
Duplicate Repository - Data access layer for duplicate groups and items.
"""

from __future__ import annotations

from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, func
from models.duplicate import DuplicateGroup, DuplicateItem


class DuplicateRepository:
    def __init__(self, session: Session):
        self.session = session

    def create_group(
        self,
        sha256: str,
        size_bytes: int,
        file_count: int,
        category: str = "Others",
    ) -> DuplicateGroup:
        wasted = size_bytes * (file_count - 1)
        group = DuplicateGroup(
            sha256=sha256,
            size_bytes=size_bytes,
            file_count=file_count,
            wasted_bytes=wasted,
            category=category,
        )
        self.session.add(group)
        self.session.flush()
        return group

    def add_item(self, group_id: int, file_record_id: int, path: str, is_original: bool = False) -> DuplicateItem:
        item = DuplicateItem(
            group_id=group_id,
            file_record_id=file_record_id,
            path=path,
            is_suggested_original=is_original,
        )
        self.session.add(item)
        self.session.flush()
        return item

    def get_groups(self, category: Optional[str] = None, limit: int = 50, offset: int = 0) -> List[DuplicateGroup]:
        q = self.session.query(DuplicateGroup).options(joinedload(DuplicateGroup.items))
        if category and category != "All":
            q = q.filter(DuplicateGroup.category == category)
        return q.order_by(desc(DuplicateGroup.wasted_bytes)).limit(limit).offset(offset).all()

    def get_total_duplicate_stats(self) -> Dict[str, Any]:
        """Calculates total duplicate groups, total wasted bytes, and total duplicate files."""
        res = self.session.query(
            func.count(DuplicateGroup.id),
            func.coalesce(func.sum(DuplicateGroup.wasted_bytes), 0),
            func.coalesce(func.sum(DuplicateGroup.file_count), 0),
        ).first()
        return {
            "total_groups": res[0] or 0,
            "total_wasted_bytes": res[1] or 0,
            "total_duplicate_files": res[2] or 0,
        }

    def clear_all(self) -> None:
        self.session.query(DuplicateItem).delete()
        self.session.query(DuplicateGroup).delete()
        self.session.flush()

