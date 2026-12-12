"""
Drive Card Component - Visual display and interactive controller for Windows storage drives.
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable, Optional
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QProgressBar,
    QMenu, QApplication
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent, QCursor

from apps.desktop.themes.fluent import wrap_text_smart


def format_bytes(num_bytes: int) -> str:
    """Formats bytes to human-readable string (KB, MB, GB, TB)."""
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:3.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} EB"


class DriveCard(QFrame):
    def __init__(
        self,
        drive_data: dict,
        on_scan_clicked: Optional[Callable[[str], None]] = None,
        on_treemap_clicked: Optional[Callable[[str], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.drive_data = drive_data
        self.on_scan_clicked = on_scan_clicked
        self.on_treemap_clicked = on_treemap_clicked

        self.setProperty("class", "card")
        self.setObjectName("driveCard")
        self.setMinimumHeight(140)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Double-click to open in Windows File Explorer • Right-click for options")

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Top row: Letter, label, badges, and action buttons
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        letter = self.drive_data.get("letter", "C:")
        label = self.drive_data.get("label", "Local Disk")
        media = self.drive_data.get("media_type", "SSD")
        bus = self.drive_data.get("bus_type", "NVMe")

        title_lbl = QLabel(f"<b>{letter}</b> {wrap_text_smart(label, 25)}")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        title_lbl.setWordWrap(True)
        title_lbl.setToolTip(f"{letter} {label} ({media} • {bus})")
        top_row.addWidget(title_lbl)

        badge_lbl = QLabel(f"{media} • {bus}")
        badge_lbl.setStyleSheet(
            "background-color: #162c46; color: #4cc2ff; border: 1px solid #234770; border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
        )
        top_row.addWidget(badge_lbl)
        top_row.addStretch()

        open_btn = QPushButton("📂 Open")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.setToolTip(f"Open {letter}\\ in Windows File Explorer")
        open_btn.clicked.connect(self._open_in_explorer)
        top_row.addWidget(open_btn)

        if self.on_treemap_clicked:
            treemap_btn = QPushButton("📊 Treemap")
            treemap_btn.setProperty("class", "secondary-btn")
            treemap_btn.setToolTip(f"Explore {letter}\\ visual folder treemap")
            treemap_btn.clicked.connect(lambda: self.on_treemap_clicked and self.on_treemap_clicked(letter))
            top_row.addWidget(treemap_btn)

        scan_btn = QPushButton("🔍 Scan Drive")
        scan_btn.setProperty("class", "primary-btn")
        scan_btn.setToolTip(f"Start deep disk indexing on {letter}")
        scan_btn.clicked.connect(lambda: self.on_scan_clicked and self.on_scan_clicked(letter))
        top_row.addWidget(scan_btn)

        layout.addLayout(top_row)

        # Progress bar
        total = max(1, self.drive_data.get("total_bytes", 1))
        used = self.drive_data.get("used_bytes", 0)
        free = self.drive_data.get("free_bytes", 0)
        percent = int((used / total) * 100)

        pbar = QProgressBar()
        pbar.setRange(0, 100)
        pbar.setValue(percent)
        pbar.setFixedHeight(8)
        if percent > 90:
            pbar.setStyleSheet("QProgressBar::chunk { background-color: #ef4444; border-radius: 4px; }")
        elif percent > 80:
            pbar.setStyleSheet("QProgressBar::chunk { background-color: #f59e0b; border-radius: 4px; }")
        else:
            pbar.setStyleSheet("QProgressBar::chunk { background-color: #0078d4; border-radius: 4px; }")
        layout.addWidget(pbar)

        # Bottom row: Usage Details & Filesystem
        bottom_row = QHBoxLayout()
        usage_lbl = QLabel(
            f"<b>{format_bytes(free)}</b> free of <b>{format_bytes(total)}</b> ({percent}% used)"
        )
        usage_lbl.setStyleSheet("color: #a0a0ab; font-size: 12px;")
        bottom_row.addWidget(usage_lbl)
        bottom_row.addStretch()

        fs_lbl = QLabel(f"FS: {self.drive_data.get('filesystem', 'NTFS')}")
        fs_lbl.setStyleSheet("color: #70707b; font-size: 11px;")
        bottom_row.addWidget(fs_lbl)

        layout.addLayout(bottom_row)

    def _open_in_explorer(self):
        letter = self.drive_data.get("letter", "C:")
        target = f"{letter}\\"
        try:
            subprocess.Popen(f'explorer.exe "{target}"')
        except Exception as e:
            print(f"Error opening drive in explorer: {e}")

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self._open_in_explorer()
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        letter = self.drive_data.get("letter", "C:")
        menu = QMenu(self)
        open_act = menu.addAction(f"📂 Open '{letter}\\' in Windows File Explorer")
        scan_act = menu.addAction(f"🔍 Scan Drive '{letter}'")
        copy_act = menu.addAction(f"📋 Copy Drive Path ('{letter}\\')")

        chosen = menu.exec(QCursor.pos())
        if chosen == open_act:
            self._open_in_explorer()
        elif chosen == scan_act:
            if self.on_scan_clicked:
                self.on_scan_clicked(letter)
        elif chosen == copy_act:
            QApplication.clipboard().setText(f"{letter}\\")
