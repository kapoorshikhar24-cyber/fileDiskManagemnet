"""
Cleanup Approval Dialog
Requires explicit user confirmation before files are moved to the Windows Recycle Bin.
"""

from __future__ import annotations

from typing import List, Dict, Any
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QMessageBox
)
from PySide6.QtCore import Qt
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import enable_dark_title_bar, wrap_text_smart


class CleanupApprovalDialog(QDialog):
    def __init__(self, items: List[Dict[str, Any]], parent=None):
        super().__init__(parent)
        self.items = items
        self.approved = False

        self.setWindowTitle("Confirm Recycle Bin Cleanup")
        self.resize(700, 480)
        self.setStyleSheet("""
            QDialog { background-color: #1e1e24; color: #ffffff; }
            QLabel { color: #ffffff; }
        """)
        enable_dark_title_bar(self)

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        # Warning Card
        banner = QFrame()
        banner.setStyleSheet("background-color: #3b2022; border: 1px solid #7a2729; border-radius: 6px; padding: 12px;")
        b_layout = QVBoxLayout(banner)
        title = QLabel("⚠️ Manual Approval Required for Deletion")
        title.setStyleSheet("font-weight: bold; color: #ff8b8b; font-size: 14px;")
        b_layout.addWidget(title)

        desc = QLabel(
            "Selected files will be safely moved to the Windows Recycle Bin.\n"
            "System protected files and directories are automatically restricted and excluded."
        )
        desc.setStyleSheet("color: #d0d0d0; font-size: 12px;")
        b_layout.addWidget(desc)
        layout.addWidget(banner)

        # Statistics summary
        total_bytes = sum(i.get("size_bytes", 0) for i in self.items)
        stats_lbl = QLabel(f"<b>{len(self.items)} items</b> selected • <b>{format_bytes(total_bytes)}</b> recoverable storage")
        stats_lbl.setStyleSheet("font-size: 14px; color: #60cdff;")
        layout.addWidget(stats_lbl)

        # Items Table
        table = QTableWidget(len(self.items), 2)
        table.setHorizontalHeaderLabels(["File Path", "Size"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.ElideNone)
        table.setSelectionBehavior(QTableWidget.SelectRows)

        for row, item in enumerate(self.items):
            raw_path = str(item.get("path", ""))
            p_item = QTableWidgetItem(wrap_text_smart(raw_path, 30))
            p_item.setData(Qt.UserRole, raw_path)
            p_item.setToolTip(raw_path)
            p_item.setFlags(p_item.flags() & ~Qt.ItemIsEditable)
            table.setItem(row, 0, p_item)

            s_item = QTableWidgetItem(format_bytes(item.get("size_bytes", 0)))
            s_item.setFlags(s_item.flags() & ~Qt.ItemIsEditable)
            table.setItem(row, 1, s_item)

        table.resizeRowsToContents()
        for r in range(table.rowCount()):
            if table.rowHeight(r) < 32:
                table.setRowHeight(r, 32)

        layout.addWidget(table)

        # Actions
        btn_layout = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setProperty("class", "secondary-btn")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        btn_layout.addStretch()

        recycle_btn = QPushButton("Send to Windows Recycle Bin")
        recycle_btn.setProperty("class", "danger-btn")
        recycle_btn.clicked.connect(self._confirm_and_accept)
        btn_layout.addWidget(recycle_btn)

        layout.addLayout(btn_layout)

    def _confirm_and_accept(self):
        self.approved = True
        self.accept()

