"""
Drive Repository - Data access layer for storage drives.
"""

from __future__ import annotations

from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from models.drive import Drive
from core.datetime_utils import utc_now_naive


class DriveRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_letter(self, letter: str) -> Optional[Drive]:
        normalized = letter.upper().strip()
        if not normalized.endswith(":"):
            normalized = f"{normalized}:"
        return self.session.query(Drive).filter(Drive.letter == normalized).first()

    def get_by_id(self, drive_id: int) -> Optional[Drive]:
        return self.session.query(Drive).filter(Drive.id == drive_id).first()

    def list_all(self) -> List[Drive]:
        return self.session.query(Drive).order_by(Drive.letter.asc()).all()

    def upsert_drive(self, drive_data: dict) -> Drive:
        letter = drive_data.get("letter", "").upper().strip()
        if not letter.endswith(":"):
            letter = f"{letter}:"
        
        drive = self.get_by_letter(letter)
        if not drive:
            drive = Drive(letter=letter)
            self.session.add(drive)

        for key, value in drive_data.items():
            if hasattr(drive, key) and key != "id":
                setattr(drive, key, value)
        
        drive.updated_at = utc_now_naive()
        self.session.flush()
        return drive

