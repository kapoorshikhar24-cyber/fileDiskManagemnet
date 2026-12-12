"""
Orphaned Program Data & Leftover AppData Cleaner Widget
Cleanup Center Tab 5: Detects and removes leftover caches and settings directories
belonging to uninstalled software across LocalAppData, Roaming, and ProgramData.
"""

from __future__ import annotations

import os
from typing import Optional, List, Dict, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QMessageBox, QFrame, QTableWidget, QTableWidgetItem,
    QHeaderView, QCheckBox
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

from engines.cleanup.orphaned_appdata_cleaner import OrphanedAppDataCleaner
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart
from apps.desktop.qt_utils import start_worker


class OrphanedScanWorker(QThread):
    scan_finished = Signal(list)
    clean_finished = Signal(dict)

    def __init__(self, action: str = "scan", target_path: str = ""):
        super().__init__()
        self.action = action
        self.target_path = target_path

    def run(self):
        try:
            if self.action == "scan":
                results = OrphanedAppDataCleaner.scan_orphaned_directories()
                self.scan_finished.emit(results)
            elif self.action == "clean":
                res = OrphanedAppDataCleaner.clean_orphaned_folder(self.target_path)
                self.clean_finished.emit(res)
        except Exception as e:
            if self.action == "scan":
                self.scan_finished.emit([])
            else:
                self.clean_finished.emit({"success": False, "error": str(e)})


class NumericTableWidgetItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericTableWidgetItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class OrphanedAppDataWidget(QWidget):
    """Cleanup Center tab for cleaning leftover directories from uninstalled apps."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[OrphanedScanWorker] = None
        self._items: List[Dict[str, Any]] = []
        self._loaded_once: bool = False
        self._setup_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.rescan()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(14)

        # Header card
        header_card = QFrame()
        header_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 12px;")
        h_layout = QHBoxLayout(header_card)

        info_box = QVBoxLayout()
        title = QLabel("🧹 Orphaned AppData & Uninstalled Program Leftovers")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        desc = QLabel("Cross-references %AppData%, %LocalAppData%, and %ProgramData% against installed applications to purge abandoned caches.")
        desc.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        info_box.addWidget(title)
        info_box.addWidget(desc)
        h_layout.addLayout(info_box, 1)

        self.summary_lbl = QLabel("Scanning...")
        self.summary_lbl.setStyleSheet("font-size: 12px; font-weight: bold; color: #60cdff; padding: 0 10px;")
        h_layout.addWidget(self.summary_lbl)

        self.rescan_btn = QPushButton("🔄 Rescan Leftovers")
        self.rescan_btn.setStyleSheet("background-color: #262638; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 14px; font-size: 12px;")
        self.rescan_btn.clicked.connect(self.rescan)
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

        # Table
        self.table = QTableWidget()
        self.table.setMinimumHeight(360)
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Directory Name", "Location", "Size", "Reason", "Action"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.setStyleSheet("QTableWidget { background-color: #14141c; border: 1px solid #282838; color: #e4e4eb; }")
        main_layout.addWidget(self.table, 1)

    def rescan(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.rescan_btn.setEnabled(False)
        self.summary_lbl.setText("Inspecting AppData folders...")
        self._worker = OrphanedScanWorker("scan")
        self._worker.scan_finished.connect(self._on_scan_finished)
        start_worker(self._worker)

    def _on_scan_finished(self, items: list):
        self.pbar.hide()
        self.rescan_btn.setEnabled(True)
        self._items = items

        total_bytes = sum(i.get("size_bytes", 0) for i in items)
        self.summary_lbl.setText(f"Found {len(items)} Leftovers ({format_bytes(total_bytes)})")

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(items))

        for row, item in enumerate(items):
            # Name
            self.table.setItem(row, 0, QTableWidgetItem(wrap_text_smart(item.get("folder_name", ""), 22)))

            # Location
            self.table.setItem(row, 1, QTableWidgetItem(item.get("category", "")))

            # Size
            sz_item = NumericTableWidgetItem(item.get("formatted_size", ""), item.get("size_bytes", 0))
            sz_item.setForeground(QColor("#60cdff"))
            self.table.setItem(row, 2, sz_item)

            # Reason
            self.table.setItem(row, 3, QTableWidgetItem(wrap_text_smart(item.get("reason", ""), 30)))

            # Action
            path = item.get("path", "")
            btn = QPushButton("🗑️ Recycle")
            btn.setStyleSheet("background-color: #381a1a; color: #ff8080; border: 1px solid #5a2626; border-radius: 4px; padding: 2px 10px; font-size: 11px;")
            btn.clicked.connect(lambda _, p=path, n=item.get("folder_name"): self._recycle_folder(p, n))
            self.table.setCellWidget(row, 4, btn)

        self.table.setSortingEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 32:
                self.table.setRowHeight(r, 32)

    def _recycle_folder(self, folder_path: str, name: str):
        confirm = QMessageBox.question(
            self, "Recycle Orphaned Directory",
            f"Are you sure you want to move the orphaned folder '{name}' to the Windows Recycle Bin?\n\nPath: {folder_path}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
        )
        if confirm == QMessageBox.Yes:
            res = OrphanedAppDataCleaner.clean_orphaned_folder(folder_path)
            if res.get("success"):
                QMessageBox.information(self, "Recycled", f"Successfully moved '{name}' to Windows Recycle Bin ({format_bytes(res.get('reclaimed_bytes', 0))} reclaimed).")
                self.rescan()
            else:
                QMessageBox.warning(self, "Error", f"Failed to recycle folder: {res.get('error')}")
