"""
Cold Storage & Data Age Heatmap View
Visualizes data age distribution across 5 chronological tiers (<30d, 1-6m, 6-12m, 1-2y, >2y)
and surfaces top dormant files ripe for archiving or removal.
"""

from __future__ import annotations

import os
from typing import Optional, List, Dict, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFrame, QTableWidget, QTableWidgetItem,
    QHeaderView, QLineEdit, QComboBox
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

from engines.storage_analytics.cold_storage_analyzer import ColdStorageAnalyzer
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart
from apps.desktop.qt_utils import start_worker


class ColdStorageWorker(QThread):
    finished_signal = Signal(dict, list)

    def __init__(self, drive_id: Optional[int] = None):
        super().__init__()
        self.drive_id = drive_id

    def run(self):
        try:
            dist = ColdStorageAnalyzer.analyze_age_distribution(self.drive_id)
            if self.isInterruptionRequested():
                return
            files = ColdStorageAnalyzer.get_coldest_files(self.drive_id, limit=200)
            if not self.isInterruptionRequested():
                self.finished_signal.emit(dist, files)
        except Exception:
            if not self.isInterruptionRequested():
                self.finished_signal.emit({}, [])


class NumericTableWidgetItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class ColdStorageWidget(QWidget):
    """View dedicated to analyzing data age distribution and identifying dormant files."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[ColdStorageWorker] = None
        self._raw_files: List[Dict[str, Any]] = []
        self._loaded_once: bool = False
        self._setup_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.refresh_data()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # Header Control Card
        header_card = QFrame()
        header_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 12px;")
        h_layout = QHBoxLayout(header_card)

        info_box = QVBoxLayout()
        title = QLabel("🧊 Cold Storage & Data Age Heatmap")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        desc = QLabel("Discover dormant and frozen files that have not been modified or accessed in months or years.")
        desc.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        info_box.addWidget(title)
        info_box.addWidget(desc)
        h_layout.addLayout(info_box, 1)

        self.rescan_btn = QPushButton("🔄 Re-Analyze Age Heatmap")
        self.rescan_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 7px 18px; font-weight: bold; font-size: 12px;")
        self.rescan_btn.clicked.connect(self.refresh_data)
        h_layout.addWidget(self.rescan_btn)

        main_layout.addWidget(header_card)

        # Progress bar
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(3)
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 0)
        self.pbar.hide()
        self.pbar.setStyleSheet("QProgressBar { background-color: #14141c; border: none; } QProgressBar::chunk { background-color: #0078d4; }")
        main_layout.addWidget(self.pbar)

        # 5 Tier Age Cards
        self.tier_cards_layout = QHBoxLayout()
        self.tier_cards_layout.setSpacing(10)
        self._tier_widgets: Dict[str, Dict[str, QLabel]] = {}

        tiers_spec = [
            ("recent", "Recent (< 30d)", "#00d26a", "🟢"),
            ("active", "Active (1-6m)", "#60cdff", "🟡"),
            ("dormant", "Dormant (6-12m)", "#ffaa00", "🟠"),
            ("cold", "Cold (1-2y)", "#f87171", "🔵"),
            ("frozen", "Deep Freeze (> 2y)", "#a78bfa", "🧊"),
        ]

        for key, name, color, icon in tiers_spec:
            card = QFrame()
            card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 10px;")
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(10, 10, 10, 10)
            c_layout.setSpacing(4)

            t_lbl = QLabel(f"{icon} {name}")
            t_lbl.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {color};")
            c_layout.addWidget(t_lbl)

            sz_lbl = QLabel("0 B")
            sz_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff; margin: 2px 0;")
            c_layout.addWidget(sz_lbl)

            cnt_lbl = QLabel("0 files (0%)")
            cnt_lbl.setStyleSheet("font-size: 10px; color: #767688;")
            c_layout.addWidget(cnt_lbl)

            self._tier_widgets[key] = {"size": sz_lbl, "count": cnt_lbl}
            self.tier_cards_layout.addWidget(card)

        main_layout.addLayout(self.tier_cards_layout)

        # Bottom section: Coldest Files Table
        table_card = QFrame()
        table_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 12px;")
        t_layout = QVBoxLayout(table_card)

        th_layout = QHBoxLayout()
        t_title = QLabel("❄️ Dormant Files (> 1 Year Untouched) - Prime Candidates for Archive or Deletion")
        t_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #f87171;")
        th_layout.addWidget(t_title, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter cold files...")
        self.search_input.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px; font-size: 11px; width: 220px;")
        self.search_input.textChanged.connect(self._filter_table)
        th_layout.addWidget(self.search_input)

        t_layout.addLayout(th_layout)

        self.table = QTableWidget()
        self.table.setMinimumHeight(360)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["File Name", "Size", "Days Dormant", "Last Modified", "Category", "Action"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.setStyleSheet("QTableWidget { background-color: #14141c; border: 1px solid #282838; color: #e4e4eb; }")
        t_layout.addWidget(self.table, 1)

        main_layout.addWidget(table_card, 1)

    def refresh_data(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.rescan_btn.setEnabled(False)
        self._worker = ColdStorageWorker()
        self._worker.finished_signal.connect(self._on_worker_finished)
        start_worker(self._worker)

    def _on_worker_finished(self, dist: dict, files: list):
        self.pbar.hide()
        self.rescan_btn.setEnabled(True)
        self._raw_files = files

        # Update Tier cards
        tiers = dist.get("tiers", {})
        for key, w_dict in self._tier_widgets.items():
            t_data = tiers.get(key, {})
            w_dict["size"].setText(t_data.get("formatted_bytes", "0 B"))
            w_dict["count"].setText(f"{t_data.get('count', 0):,} files ({t_data.get('percent', 0)}%)")

        self._populate_table(files)

    def _populate_table(self, files: List[Dict[str, Any]]):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(files))

        for row, f in enumerate(files):
            # Name
            self.table.setItem(row, 0, QTableWidgetItem(wrap_text_smart(f.get("filename", ""), 25)))

            # Size
            sz_item = NumericTableWidgetItem(f.get("formatted_size", ""), f.get("size_bytes", 0))
            sz_item.setForeground(QColor("#60cdff"))
            self.table.setItem(row, 1, sz_item)

            # Days dormant
            days = f.get("days_old", 365)
            d_item = NumericTableWidgetItem(f"{days:,} days", days)
            d_item.setForeground(QColor("#f87171" if days > 730 else "#ffaa00"))
            self.table.setItem(row, 2, d_item)

            # Modified date
            self.table.setItem(row, 3, QTableWidgetItem(f.get("modified_time", "")))

            # Category
            self.table.setItem(row, 4, QTableWidgetItem(f.get("category", "")))

            # Action
            path = f.get("path", "")
            btn = QPushButton("📁 Reveal")
            btn.setStyleSheet("background-color: #232332; border: 1px solid #3c3c52; border-radius: 4px; padding: 2px 8px; font-size: 11px;")
            btn.clicked.connect(lambda _, p=path: self._reveal_file(p))
            self.table.setCellWidget(row, 5, btn)

        self.table.setSortingEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 32:
                self.table.setRowHeight(r, 32)

    def _filter_table(self, query: str):
        query = query.lower().strip()
        if not query:
            self._populate_table(self._raw_files)
            return

        filtered = [f for f in self._raw_files if query in f.get("filename", "").lower() or query in f.get("path", "").lower()]
        self._populate_table(filtered)

    def _reveal_file(self, path: str):
        if not path or not os.path.exists(path):
            return
        import subprocess
        subprocess.Popen(f'explorer.exe /select,"{os.path.abspath(path)}"')
