"""
Storage Growth & Delta Tracking Dialog
Enables users to take storage snapshots and review differential growth reports.
"""

from __future__ import annotations

import os
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
    QFrame, QMessageBox, QApplication
)
from PySide6.QtGui import QColor, QFont
from PySide6.QtCore import Qt

from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import enable_dark_title_bar, wrap_text_smart
from engines.storage_analytics.growth_tracker import GrowthTracker


class NumericTableWidgetItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: float | int):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class GrowthTrackerDialog(QDialog):
    """Interactive Storage Growth & Delta Tracking Dialog."""

    def __init__(self, drive_id: int = 1, parent=None):
        super().__init__(parent)
        self.drive_id = drive_id
        self.setWindowTitle("Storage Growth & Trend Tracker")
        self.resize(880, 540)
        self.setStyleSheet("background-color: #1e1e24; color: #ffffff;")
        enable_dark_title_bar(self)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Header
        top_bar = QHBoxLayout()
        h_lbl = QLabel("<b>📈 Storage Growth & Delta Tracker</b>")
        h_lbl.setStyleSheet("font-size: 15px; color: #60cdff;")
        top_bar.addWidget(h_lbl)
        top_bar.addStretch()

        self.snap_btn = QPushButton("📸 Take Snapshot Now")
        self.snap_btn.setProperty("class", "primary-btn")
        self.snap_btn.setStyleSheet("font-weight: bold; padding: 6px 14px; background-color: #0078d4; color: white;")
        self.snap_btn.setCursor(Qt.PointingHandCursor)
        self.snap_btn.clicked.connect(self._take_snapshot)
        top_bar.addWidget(self.snap_btn)
        layout.addLayout(top_bar)

        sub_lbl = QLabel(
            "Track which folders are growing over time. Compare historical snapshots to identify runaway caches, log bloat, and growth velocity."
        )
        sub_lbl.setStyleSheet("color: #a0a0ab; font-size: 12px;")
        layout.addWidget(sub_lbl)

        # Comparison Controls Bar
        ctrl_card = QFrame()
        ctrl_card.setStyleSheet("background-color: #16161c; border: 1px solid #2a2a38; border-radius: 6px; padding: 6px;")
        c_layout = QHBoxLayout(ctrl_card)
        c_layout.setSpacing(10)

        c_layout.addWidget(QLabel("<b>Baseline (Older):</b>"))
        self.old_combo = QComboBox()
        self.old_combo.setMinimumWidth(180)
        c_layout.addWidget(self.old_combo)

        c_layout.addWidget(QLabel("<b>Target (Newer):</b>"))
        self.new_combo = QComboBox()
        self.new_combo.setMinimumWidth(180)
        c_layout.addWidget(self.new_combo)

        compare_btn = QPushButton("🔍 Compare Snapshots")
        compare_btn.setProperty("class", "secondary-btn")
        compare_btn.setCursor(Qt.PointingHandCursor)
        compare_btn.clicked.connect(self._run_comparison)
        c_layout.addWidget(compare_btn)

        c_layout.addStretch()
        layout.addWidget(ctrl_card)

        # Summary Delta Card
        self.summary_card = QFrame()
        self.summary_card.setStyleSheet("background-color: #16161e; border: 1px solid #2e2e40; border-radius: 6px; padding: 8px;")
        s_layout = QHBoxLayout(self.summary_card)
        self.summary_lbl = QLabel("Select two snapshots to compare differential storage growth.")
        self.summary_lbl.setStyleSheet("color: #60cdff; font-weight: bold; font-size: 13px;")
        s_layout.addWidget(self.summary_lbl)
        layout.addWidget(self.summary_card)

        # Delta Table: [Status, Change, Folder Name, Previous Size, Current Size, Full Path]
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            "Status", "Storage Delta", "Folder Name", "Previous Size", "Current Size", "Full Path"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        layout.addWidget(self.table)

        # Bottom Buttons
        btn_bar = QHBoxLayout()
        copy_btn = QPushButton("📋 Copy Path")
        copy_btn.setProperty("class", "secondary-btn")
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_path)
        btn_bar.addWidget(copy_btn)

        btn_bar.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setProperty("class", "secondary-btn")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        btn_bar.addWidget(close_btn)
        layout.addLayout(btn_bar)

        self._refresh_snapshots()

    def _refresh_snapshots(self):
        snaps = GrowthTracker.list_snapshots(self.drive_id)
        self.old_combo.blockSignals(True)
        self.new_combo.blockSignals(True)
        self.old_combo.clear()
        self.new_combo.clear()

        for s in snaps:
            label = f"{s['timestamp']} - {s['label']} ({format_bytes(s['used_bytes'])})"
            self.old_combo.addItem(label, s["id"])
            self.new_combo.addItem(label, s["id"])

        if len(snaps) >= 2:
            self.new_combo.setCurrentIndex(0)
            self.old_combo.setCurrentIndex(1)
        elif len(snaps) == 1:
            self.new_combo.setCurrentIndex(0)
            self.old_combo.setCurrentIndex(0)

        self.old_combo.blockSignals(False)
        self.new_combo.blockSignals(False)

        if len(snaps) >= 2:
            self._run_comparison()
        elif len(snaps) == 1:
            self.summary_lbl.setText("1 snapshot available. Take a second snapshot after performing scans to track growth.")
        else:
            self.summary_lbl.setText("No snapshots captured yet. Click '📸 Take Snapshot Now' to create your first baseline!")

    def _take_snapshot(self):
        res = GrowthTracker.take_snapshot(self.drive_id)
        if res.get("success"):
            QMessageBox.information(
                self,
                "Snapshot Saved",
                f"Successfully recorded storage baseline!\n\n"
                f"• Used Space: {format_bytes(res['used_bytes'])}\n"
                f"• Folders Indexed: {res['folders_captured']}\n"
                f"• Timestamp: {res['timestamp']}"
            )
            self._refresh_snapshots()
        else:
            QMessageBox.warning(self, "Error", f"Failed to capture snapshot: {res.get('error')}")

    def _run_comparison(self):
        old_id = self.old_combo.currentData()
        new_id = self.new_combo.currentData()
        if not old_id or not new_id:
            return

        res = GrowthTracker.compare_snapshots(old_id, new_id)
        if not res.get("success"):
            self.summary_lbl.setText(f"Error: {res.get('error')}")
            return

        drive_delta = res.get("drive_delta_bytes", 0)
        sign = "+" if drive_delta > 0 else ""
        delta_str = f"{sign}{format_bytes(drive_delta)}"
        color = "#ff5252" if drive_delta > 0 else ("#26a69a" if drive_delta < 0 else "#60cdff")

        old_lbl = res["old_snapshot"]["label"]
        new_lbl = res["new_snapshot"]["label"]
        self.summary_lbl.setText(
            f"Overall Drive Delta: <span style='color: {color}; font-size: 14px;'>{delta_str}</span> "
            f"between [{old_lbl}] and [{new_lbl}]"
        )

        deltas = res.get("folder_deltas", [])
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(deltas))

        for row, d in enumerate(deltas):
            delta_b = d["delta_bytes"]
            delta_sign = "+" if delta_b > 0 else ""
            delta_text = f"{delta_sign}{format_bytes(delta_b)}"

            # Col 0: Status badge
            if d["status"] == "GROWTH":
                status_item = QTableWidgetItem("🔴 Grew")
                status_item.setForeground(QColor("#ff5252"))
            elif d["status"] == "RECLAIMED":
                status_item = QTableWidgetItem("🟢 Shrunk")
                status_item.setForeground(QColor("#26a69a"))
            else:
                status_item = QTableWidgetItem("⚪ Stable")
                status_item.setForeground(QColor("#a0a0ab"))
            self.table.setItem(row, 0, status_item)

            # Col 1: Delta size (Numeric)
            d_item = NumericTableWidgetItem(delta_text, delta_b)
            d_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if delta_b > 0:
                d_item.setForeground(QColor("#ff5252"))
            elif delta_b < 0:
                d_item.setForeground(QColor("#26a69a"))
            self.table.setItem(row, 1, d_item)

            # Col 2: Folder Name
            n_item = QTableWidgetItem(f"📁 {wrap_text_smart(d['name'], 25)}")
            fnt = n_item.font()
            fnt.setBold(True)
            n_item.setFont(fnt)
            n_item.setToolTip(d.get("name", ""))
            self.table.setItem(row, 2, n_item)

            # Col 3: Previous Size
            prev_item = NumericTableWidgetItem(format_bytes(d["previous_size_bytes"]), d["previous_size_bytes"])
            prev_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 3, prev_item)

            # Col 4: Current Size
            curr_item = NumericTableWidgetItem(format_bytes(d["current_size_bytes"]), d["current_size_bytes"])
            curr_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 4, curr_item)

            # Col 5: Path
            raw_path = d["path"]
            p_item = QTableWidgetItem(wrap_text_smart(raw_path, 28))
            p_item.setData(Qt.UserRole, raw_path)
            p_item.setToolTip(raw_path)
            p_item.setForeground(Qt.gray)
            self.table.setItem(row, 5, p_item)

        self.table.setSortingEnabled(True)
        self.table.sortItems(1, Qt.DescendingOrder)  # Biggest growth on top
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 32:
                self.table.setRowHeight(r, 32)
        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)

    def _on_cell_double_clicked(self, row: int, col: int):
        p_item = self.table.item(row, 5)
        if p_item:
            path = p_item.data(Qt.UserRole)
            if path and os.path.exists(path):
                import subprocess
                subprocess.Popen(f'explorer.exe "{path}"')

    def _copy_path(self):
        curr = self.table.currentRow()
        if curr >= 0:
            item = self.table.item(curr, 5)
            if item:
                path = item.data(Qt.UserRole) or item.text().replace("\u200b", "")
                QApplication.clipboard().setText(path)
