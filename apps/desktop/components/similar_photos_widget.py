"""
Visual Similar Photos Widget
Tab component for Duplicate Finder that scans for visually similar, scaled, or burst photos
using fast perceptual hashing and allows side-by-side comparison and 1-click recycling.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Dict, Any, List
import send2trash

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QFileDialog, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressBar, QMessageBox, QComboBox
)
from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtGui import QIcon, QFont, QCursor, QPixmap

from engines.duplicate_detector.similar_photo_finder import SimilarPhotoFinder
from apps.desktop.dialogs.similar_photo_dialog import SimilarPhotoDialog
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart
from apps.desktop.qt_utils import start_worker


class SimilarPhotoScanWorker(QThread):
    progress_signal = Signal(int, int, str)
    finished_signal = Signal(dict)

    def __init__(self, target_dir: str, max_distance: int = 6):
        super().__init__()
        self.target_dir = target_dir
        self.max_distance = max_distance

    def run(self):
        try:
            res = SimilarPhotoFinder.scan_directory(
                self.target_dir,
                max_distance=self.max_distance,
                progress_callback=lambda cur, tot, msg: self.progress_signal.emit(cur, tot, msg),
            )
            self.finished_signal.emit(res)
        except Exception as e:
            self.finished_signal.emit({"groups": [], "total_photos": 0, "error": str(e)})


class SimilarPhotosWidget(QWidget):
    """Component for scanning and reviewing visually similar photos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scan_worker: Optional[SimilarPhotoScanWorker] = None
        self.photo_groups: List[Dict[str, Any]] = []
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Controls Bar
        ctrl_card = QFrame()
        ctrl_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 10px;")
        cc_layout = QHBoxLayout(ctrl_card)
        cc_layout.setContentsMargins(8, 6, 8, 6)
        cc_layout.setSpacing(10)

        cc_layout.addWidget(QLabel("<b>Photo Folder:</b>"))
        default_pic = str(Path.home() / "Pictures")
        self.path_input = QLineEdit(default_pic if os.path.exists(default_pic) else "C:\\")
        self.path_input.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 10px; font-size: 12px;")
        cc_layout.addWidget(self.path_input, stretch=2)

        browse_btn = QPushButton("📁 Browse...")
        browse_btn.setStyleSheet("background-color: #262638; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 14px; font-size: 12px;")
        browse_btn.setCursor(Qt.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_folder)
        cc_layout.addWidget(browse_btn)

        cc_layout.addWidget(QLabel("<b>Tolerance:</b>"))
        self.tolerance_combo = QComboBox()
        self.tolerance_combo.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        self.tolerance_combo.addItem("Strict (Identical & Resized)", 4)
        self.tolerance_combo.addItem("Balanced (Near Duplicates)", 6)
        self.tolerance_combo.addItem("Relaxed (Burst & Same Scene)", 10)
        self.tolerance_combo.setCurrentIndex(1)
        cc_layout.addWidget(self.tolerance_combo)

        self.scan_btn = QPushButton("🔍 Scan Similar Photos")
        self.scan_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 7px 18px; font-weight: bold; font-size: 12px;")
        self.scan_btn.setCursor(Qt.PointingHandCursor)
        self.scan_btn.clicked.connect(self.start_scan)
        cc_layout.addWidget(self.scan_btn)

        layout.addWidget(ctrl_card)

        # Progress Indicator
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(6)
        self.pbar.setRange(0, 100)
        self.pbar.setValue(0)
        self.pbar.setTextVisible(False)
        self.pbar.setStyleSheet("QProgressBar { background-color: #14141c; border: none; } QProgressBar::chunk { background-color: #0078d4; }")
        layout.addWidget(self.pbar)

        # Summary Header & Filter Row
        hdr_row = QHBoxLayout()
        self.summary_lbl = QLabel("Select a folder to detect visual photo duplicates, resized images, and burst shots.")
        self.summary_lbl.setStyleSheet("font-size: 12px; color: #9c9cb0; padding: 2px 4px;")
        self.summary_lbl.setWordWrap(True)
        hdr_row.addWidget(self.summary_lbl)
        hdr_row.addStretch()

        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("🔍 Filter similar photos by name...")
        self.filter_input.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 12px; font-size: 11px; min-width: 230px;")
        self.filter_input.textChanged.connect(self._populate_table)
        hdr_row.addWidget(self.filter_input)
        layout.addLayout(hdr_row)

        # Results Table with High-Visibility Row Heights & Thumbnail Support
        self.table = QTableWidget(0, 5)
        self.table.setMinimumHeight(340)
        self.table.setHorizontalHeaderLabels([
            "Recommended Keeper (Best Quality)", "Highest Resolution", "Related Copies", "Reclaimable Space", "Actions"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.verticalHeader().setDefaultSectionSize(50)
        self.table.verticalHeader().setVisible(False)
        self.table.setIconSize(QSize(42, 42))
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #14141c;
                border: 1px solid #282838;
                border-radius: 6px;
                color: #e4e4eb;
                gridline-color: #1e1e28;
            }
            QTableWidget::item {
                padding: 4px 8px;
            }
            QTableWidget::item:selected {
                background-color: #19385c;
                color: #ffffff;
            }
        """)
        layout.addWidget(self.table)

    def _browse_folder(self):
        f = QFileDialog.getExistingDirectory(self, "Select Photos Directory", self.path_input.text())
        if f:
            self.path_input.setText(f)

    def start_scan(self):
        if self.scan_worker and self.scan_worker.isRunning():
            return
        target = self.path_input.text().strip()
        if not os.path.exists(target) or not os.path.isdir(target):
            QMessageBox.warning(self, "Invalid Directory", "Please select a valid folder containing photos.")
            return

        tol = self.tolerance_combo.currentData()
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Scanning Photos...")
        self.pbar.setRange(0, 0)
        self.summary_lbl.setText("Extracting perceptual hashes and calculating image dimensions...")

        self.scan_worker = SimilarPhotoScanWorker(target, max_distance=tol)
        self.scan_worker.progress_signal.connect(self._on_scan_progress)
        self.scan_worker.finished_signal.connect(self._on_scan_finished)
        start_worker(self.scan_worker)

    def _on_scan_progress(self, cur: int, tot: int, msg: str):
        if tot > 0:
            self.pbar.setRange(0, tot)
            self.pbar.setValue(cur)
        self.summary_lbl.setText(msg)

    def _on_scan_finished(self, res: dict):
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("🔍 Scan Similar Photos")
        self.pbar.setRange(0, 100)
        self.pbar.setValue(100)

        self.photo_groups = res.get("groups", [])
        total_sim = res.get("total_similar_photos", 0)
        reclaimable_b = res.get("reclaimable_bytes", 0)
        scanned_count = res.get("scanned_files_count", 0)

        self.summary_lbl.setText(
            f"Scanned {scanned_count:,} photos • Found <b>{len(self.photo_groups):,} similar photo groups</b> ({total_sim:,} total files) • <b>{format_bytes(reclaimable_b)}</b> reclaimable space."
        )

        self._populate_table()

    def _populate_table(self):
        query = self.filter_input.text().strip().lower()
        filtered = []
        for g in self.photo_groups:
            k = g.get("keeper", {})
            fname = k.get("filename", "").lower()
            fpath = k.get("path", "").lower()
            if query and (query not in fname and query not in fpath):
                continue
            filtered.append(g)

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(filtered))
        for row, group in enumerate(filtered):
            keeper = group.get("keeper", {})
            dups = group.get("duplicates", [])

            # Col 0: Keeper Filename & Visual Thumbnail
            k_name = keeper.get("filename", "Unknown")
            k_path = keeper.get("path", "")
            item_k = QTableWidgetItem(f" ⭐ {wrap_text_smart(k_name, 25)}")
            item_k.setToolTip(k_path)
            item_k.setData(Qt.UserRole, group)

            # Load thumbnail icon for instant visual identification
            if k_path and os.path.exists(k_path):
                pix = QPixmap(k_path)
                if not pix.isNull():
                    thumb = pix.scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    item_k.setIcon(QIcon(thumb))

            self.table.setItem(row, 0, item_k)

            # Col 1: Resolution
            w = keeper.get("width", 0)
            h = keeper.get("height", 0)
            mp = keeper.get("megapixels", 0.0)
            item_res = QTableWidgetItem(f"{w}×{h} ({mp} MP)")
            item_res.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 1, item_res)

            # Col 2: Related copies count
            item_cnt = QTableWidgetItem(f"{len(dups)} copies")
            item_cnt.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 2, item_cnt)

            # Col 3: Reclaimable Space
            reclaimable = group.get("reclaimable_bytes", 0)
            item_rec = QTableWidgetItem(format_bytes(reclaimable))
            item_rec.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 3, item_rec)

            # Col 4: Action Button with High Visibility
            comp_btn = QPushButton("👁️ Compare")
            comp_btn.setStyleSheet("""
                QPushButton {
                    background-color: #232332;
                    color: #60cdff;
                    border: 1px solid #3c3c52;
                    border-radius: 6px;
                    padding: 6px 14px;
                    font-weight: 600;
                    font-size: 11px;
                }
                QPushButton:hover {
                    background-color: #2e2e42;
                    color: #ffffff;
                    border: 1px solid #60cdff;
                }
            """)
            comp_btn.setCursor(Qt.PointingHandCursor)
            comp_btn.clicked.connect(lambda _, grp=group: self._open_compare_dialog_for_group(grp))
            self.table.setCellWidget(row, 4, comp_btn)

        self.table.setUpdatesEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 50:
                self.table.setRowHeight(r, 50)

    def _on_row_double_clicked(self, row: int, col: int):
        item = self.table.item(row, 0)
        if item:
            group = item.data(Qt.UserRole)
            if group:
                self._open_compare_dialog_for_group(group)

    def _open_compare_dialog_for_group(self, group: Dict[str, Any]):
        dialog = SimilarPhotoDialog(group, self)
        dialog.exec()
