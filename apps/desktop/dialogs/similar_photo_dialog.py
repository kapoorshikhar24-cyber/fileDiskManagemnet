"""
Visual Similar Photo Comparison Dialog
Provides interactive side-by-side comparison of duplicate and similar photos,
highlighting resolution differences, file sizes, and enabling 1-click recycling of inferior copies.
"""

from __future__ import annotations

import os
from typing import Dict, Any, Optional
import send2trash

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QMessageBox, QScrollArea, QWidget
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QImage

from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import enable_dark_title_bar, wrap_text_smart


class SimilarPhotoDialog(QDialog):
    """Side-by-side comparison modal for visual photo duplicates."""

    def __init__(self, group_data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Side-by-Side Similar Photo Comparison")
        self.resize(920, 660)
        self.setStyleSheet("background-color: #1a1a24; color: #ffffff;")
        enable_dark_title_bar(self)

        self.group_data = group_data
        self.keeper = group_data.get("keeper", {})
        self.duplicates = group_data.get("duplicates", [])
        self.active_dup_idx = 0
        self.dup_col_layout: Optional[QVBoxLayout] = None
        self.dup_card: Optional[QFrame] = None
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(14)

        # Header
        top_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("🖼️ Visual Similar Photo Comparison")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        title_box.addWidget(title_lbl)

        sub_lbl = QLabel("Review visual differences and recycle lower quality or downscaled copies.")
        sub_lbl.setStyleSheet("font-size: 11px; color: #a2a2b4;")
        sub_lbl.setWordWrap(True)
        title_box.addWidget(sub_lbl)
        top_row.addLayout(title_box)
        top_row.addStretch()

        count_badge = QLabel(f"<b>{len(self.duplicates) + 1}</b> Related Photos")
        count_badge.setStyleSheet("background-color: #16263e; color: #60cdff; border: 1px solid #1a3f68; border-radius: 6px; padding: 4px 12px; font-size: 11px;")
        top_row.addWidget(count_badge)
        layout.addLayout(top_row)

        # Main Comparison Columns
        cols_row = QHBoxLayout()
        cols_row.setSpacing(14)

        # Left Column: Best Quality / Keeper
        self.keeper_card = self._create_photo_card(self.keeper, is_keeper=True)
        cols_row.addWidget(self.keeper_card, stretch=1)

        # Center vs indicator
        vs_box = QVBoxLayout()
        vs_box.addStretch()
        vs_lbl = QLabel("VS")
        vs_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #60cdff; background: #232334; border-radius: 18px; padding: 10px;")
        vs_box.addWidget(vs_lbl)
        vs_box.addStretch()
        cols_row.addLayout(vs_box)

        # Right Column: Duplicate Candidate Container with Multi-Candidate Navigation
        self.right_col_box = QVBoxLayout()
        self.right_col_box.setSpacing(6)

        if len(self.duplicates) > 1:
            nav_row = QHBoxLayout()
            self.prev_btn = QPushButton("◀ Prev Duplicate")
            self.prev_btn.setStyleSheet("background-color: #232332; color: #60cdff; border: 1px solid #3c3c52; border-radius: 4px; padding: 4px 10px; font-size: 11px;")
            self.prev_btn.setCursor(Qt.PointingHandCursor)
            self.prev_btn.clicked.connect(self._prev_candidate)

            self.candidate_lbl = QLabel(f"Candidate {self.active_dup_idx + 1} of {len(self.duplicates)}")
            self.candidate_lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #ffaa00;")
            self.candidate_lbl.setAlignment(Qt.AlignCenter)

            self.next_btn = QPushButton("Next Duplicate ▶")
            self.next_btn.setStyleSheet("background-color: #232332; color: #60cdff; border: 1px solid #3c3c52; border-radius: 4px; padding: 4px 10px; font-size: 11px;")
            self.next_btn.setCursor(Qt.PointingHandCursor)
            self.next_btn.clicked.connect(self._next_candidate)

            nav_row.addWidget(self.prev_btn)
            nav_row.addWidget(self.candidate_lbl, stretch=1)
            nav_row.addWidget(self.next_btn)
            self.right_col_box.addLayout(nav_row)

        dup_item = self.duplicates[self.active_dup_idx] if self.duplicates else {}
        self.dup_card = self._create_photo_card(dup_item, is_keeper=False)
        self.right_col_box.addWidget(self.dup_card, stretch=1)

        cols_row.addLayout(self.right_col_box, stretch=1)
        layout.addLayout(cols_row)

        # Comparison Analysis Banner
        self.analysis_banner = QLabel()
        self.analysis_banner.setStyleSheet("background-color: #1f1f2e; border: 1px solid #2e2e42; border-radius: 6px; padding: 8px 14px; font-size: 12px; color: #e4e4eb;")
        self.analysis_banner.setWordWrap(True)
        self._update_analysis_text()
        layout.addWidget(self.analysis_banner)

        # Bottom Actions
        act_row = QHBoxLayout()
        act_row.setSpacing(10)

        open_folder_btn = QPushButton("📁 Open Location")
        open_folder_btn.setStyleSheet("background-color: #262638; color: #ffffff; border: 1px solid #3c3c52; padding: 7px 14px; border-radius: 6px; font-size: 12px;")
        open_folder_btn.setCursor(Qt.PointingHandCursor)
        open_folder_btn.clicked.connect(self._open_keeper_folder)
        act_row.addWidget(open_folder_btn)

        act_row.addStretch()

        recycle_dup_btn = QPushButton("🗑️ Recycle Lower Quality Copy")
        recycle_dup_btn.setStyleSheet("background-color: #b3261e; color: #ffffff; font-weight: bold; padding: 8px 18px; border-radius: 6px; border: 1px solid #c9352c; font-size: 12px;")
        recycle_dup_btn.setCursor(Qt.PointingHandCursor)
        recycle_dup_btn.clicked.connect(self._recycle_duplicate)
        act_row.addWidget(recycle_dup_btn)

        close_btn = QPushButton("Close")
        close_btn.setStyleSheet("background-color: #262638; color: #ffffff; padding: 7px 16px; border-radius: 6px; border: 1px solid #3c3c52;")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        act_row.addWidget(close_btn)

        layout.addLayout(act_row)

    def _create_photo_card(self, photo: Dict[str, Any], is_keeper: bool) -> QFrame:
        card = QFrame()
        card.setStyleSheet("background-color: #15151f; border: 1px solid #2a2a3e; border-radius: 8px; padding: 12px;")
        c_layout = QVBoxLayout(card)
        c_layout.setSpacing(8)

        # Top Badge
        badge_row = QHBoxLayout()
        if is_keeper:
            badge = QLabel("⭐ RECOMMENDED KEEPER (HIGHEST QUALITY)")
            badge.setStyleSheet("color: #00e676; font-size: 10px; font-weight: bold; background: #143322; padding: 2px 8px; border-radius: 4px;")
        else:
            badge = QLabel("⚠️ DUPLICATE / LOWER QUALITY")
            badge.setStyleSheet("color: #ffaa00; font-size: 10px; font-weight: bold; background: #382814; padding: 2px 8px; border-radius: 4px;")
        badge_row.addWidget(badge)
        badge_row.addStretch()
        c_layout.addLayout(badge_row)

        # Image Thumbnail Preview
        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignCenter)
        img_lbl.setStyleSheet("background-color: #0e0e14; border-radius: 6px; min-height: 250px; max-height: 250px;")

        path = photo.get("path", "")
        if path and os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                scaled = pix.scaled(360, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                img_lbl.setPixmap(scaled)
            else:
                img_lbl.setText("Unable to load preview")
        else:
            img_lbl.setText("File not found")
        c_layout.addWidget(img_lbl)

        # Metadata Details
        name_lbl = QLabel(f"<b>{wrap_text_smart(photo.get('filename', 'Unknown'), 25)}</b>")
        name_lbl.setStyleSheet("font-size: 12px; color: #ffffff;")
        name_lbl.setWordWrap(True)
        c_layout.addWidget(name_lbl)

        meta_row = QHBoxLayout()
        w = photo.get("width", 0)
        h = photo.get("height", 0)
        mp = photo.get("megapixels", 0.0)
        res_lbl = QLabel(f"Resolution: <b>{w} × {h}</b> ({mp} MP)")
        res_lbl.setStyleSheet("font-size: 11px; color: #60cdff;")
        meta_row.addWidget(res_lbl)
        meta_row.addStretch()

        sz_lbl = QLabel(format_bytes(photo.get("size_bytes", 0)))
        sz_lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #e4e4eb;")
        meta_row.addWidget(sz_lbl)
        c_layout.addLayout(meta_row)

        path_lbl = QLabel(wrap_text_smart(path, 28))
        path_lbl.setStyleSheet("font-size: 10px; color: #7e7e92; font-family: monospace;")
        path_lbl.setWordWrap(True)
        c_layout.addWidget(path_lbl)

        return card

    def _prev_candidate(self):
        if self.duplicates:
            self.active_dup_idx = (self.active_dup_idx - 1) % len(self.duplicates)
            self._refresh_candidate_view()

    def _next_candidate(self):
        if self.duplicates:
            self.active_dup_idx = (self.active_dup_idx + 1) % len(self.duplicates)
            self._refresh_candidate_view()

    def _refresh_candidate_view(self):
        if hasattr(self, "candidate_lbl"):
            self.candidate_lbl.setText(f"Candidate {self.active_dup_idx + 1} of {len(self.duplicates)}")
        dup_item = self.duplicates[self.active_dup_idx] if self.duplicates else {}
        if self.dup_card:
            self.right_col_box.removeWidget(self.dup_card)
            self.dup_card.deleteLater()
        self.dup_card = self._create_photo_card(dup_item, is_keeper=False)
        self.right_col_box.addWidget(self.dup_card, stretch=1)
        self._update_analysis_text()

    def _update_analysis_text(self):
        kw = self.keeper.get("width", 0)
        kh = self.keeper.get("height", 0)
        k_pixels = kw * kh

        dup = self.duplicates[self.active_dup_idx] if self.duplicates else {}
        dw = dup.get("width", 0)
        dh = dup.get("height", 0)
        d_pixels = dw * dh

        if k_pixels > d_pixels and d_pixels > 0:
            ratio = round(k_pixels / d_pixels, 1)
            self.analysis_banner.setText(
                f"💡 <b>Recommendation</b>: Keep the left image ({kw}×{kh}). It has <b>{ratio}x higher pixel detail</b> than candidate #{self.active_dup_idx + 1} ({dw}×{dh})."
            )
        else:
            self.analysis_banner.setText(
                f"💡 <b>Recommendation</b>: Both images have matching resolution. The left image has larger filesize ({format_bytes(self.keeper.get('size_bytes', 0))}) with less compression artifacting."
            )

    def _open_keeper_folder(self):
        path = self.keeper.get("path")
        if path and os.path.exists(path):
            import subprocess
            subprocess.Popen(f'explorer.exe /select,"{os.path.normpath(path)}"')

    def _open_candidate_folder(self):
        if not self.duplicates:
            return
        path = self.duplicates[self.active_dup_idx].get("path")
        if path and os.path.exists(path):
            import subprocess
            subprocess.Popen(f'explorer.exe /select,"{os.path.normpath(path)}"')

    def _recycle_duplicate(self):
        if not self.duplicates:
            return
        dup = self.duplicates[self.active_dup_idx]
        path = dup.get("path")
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Error", "Duplicate file path no longer exists.")
            return

        confirm = QMessageBox.question(
            self,
            "Confirm Recycle",
            f"Are you sure you want to move this lower-quality duplicate to the Windows Recycle Bin?\n\n{dup.get('filename')}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm == QMessageBox.Yes:
            try:
                send2trash.send2trash(path)
                QMessageBox.information(self, "Recycled", "Duplicate file moved to Windows Recycle Bin successfully.")
                self.accept()
            except Exception as e:
                QMessageBox.warning(self, "Recycle Error", f"Failed to recycle file: {e}")
