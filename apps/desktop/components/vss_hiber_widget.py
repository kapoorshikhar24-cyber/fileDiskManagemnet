"""
System VSS & Hibernation Cleaner Widget
Cleanup Center Tab 4: Manages Volume Shadow Copies, Windows Hibernation (hiberfil.sys),
and Windows Error Reporting (WER) crash dumps.
"""

from __future__ import annotations

import os
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QMessageBox, QFrame, QScrollArea, QTableWidget,
    QTableWidgetItem, QHeaderView
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

from engines.cleanup.vss_hiber_manager import VssHiberManager
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart
from apps.desktop.qt_utils import start_worker


class VssWorker(QThread):
    task_done = Signal(dict)

    def __init__(self, action: str, **kwargs):
        super().__init__()
        self.action = action
        self.kwargs = kwargs

    def run(self):
        res = {}
        try:
            if self.action == "scan":
                shadow = VssHiberManager.get_shadow_storage("C:")
                copies = VssHiberManager.list_shadow_copies("C:")
                hiber = VssHiberManager.get_hibernation_info("C:")
                wer = VssHiberManager.get_wer_crash_dumps_info()
                res = {"shadow": shadow, "copies": copies, "hiber": hiber, "wer": wer}
            elif self.action == "prune_oldest":
                res = VssHiberManager.delete_oldest_shadow("C:")
            elif self.action == "purge_all":
                res = VssHiberManager.delete_all_shadows("C:")
            elif self.action == "set_hiber":
                mode = self.kwargs.get("mode", "reduced")
                res = VssHiberManager.set_hibernation_mode(mode)
            elif self.action == "clean_wer":
                res = VssHiberManager.clean_wer_crash_dumps()
        except Exception as e:
            res = {"success": False, "error": str(e)}
        self.task_done.emit(res)


class VssHiberWidget(QWidget):
    """Cleanup Center tab for managing System VSS, Hibernation, and Crash Dumps."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[VssWorker] = None
        self._loaded_once: bool = False
        self._setup_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.refresh_data()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(14)

        # Header card
        header_card = QFrame()
        header_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 12px;")
        h_layout = QHBoxLayout(header_card)

        info_box = QVBoxLayout()
        title = QLabel("🪟 Windows System Shadow Copies & Hibernation")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        desc = QLabel("Safely inspect and prune Windows System Restore Points, resize hiberfil.sys, and clear crash dumps.")
        desc.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        info_box.addWidget(title)
        info_box.addWidget(desc)
        h_layout.addLayout(info_box, 1)

        is_admin = VssHiberManager.is_admin()
        self.admin_badge = QLabel("🟢 Elevated Administrator" if is_admin else "🟡 Standard Rights (Read-Only)")
        self.admin_badge.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {'#00d26a' if is_admin else '#ffaa00'}; "
            f"background-color: {'#133826' if is_admin else '#382e14'}; border-radius: 5px; padding: 4px 10px;"
        )
        h_layout.addWidget(self.admin_badge)

        self.refresh_btn = QPushButton("🔄 Refresh Status")
        self.refresh_btn.setStyleSheet("background-color: #262638; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 14px; font-size: 12px;")
        self.refresh_btn.clicked.connect(self.refresh_data)
        h_layout.addWidget(self.refresh_btn)

        main_layout.addWidget(header_card)

        # Progress bar
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(3)
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 0)
        self.pbar.hide()
        self.pbar.setStyleSheet("QProgressBar { background-color: #14141c; border: none; } QProgressBar::chunk { background-color: #0078d4; }")
        main_layout.addWidget(self.pbar)

        # Content Grid (2 Columns: VSS Restore Points left, Hibernation & Crash Dumps right)
        content_layout = QHBoxLayout()
        content_layout.setSpacing(14)

        # Left Column: Shadow Storage Card
        vss_card = QFrame()
        vss_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 14px;")
        vss_layout = QVBoxLayout(vss_card)

        vss_title = QLabel("💾 Volume Shadow Storage (Restore Points)")
        vss_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #60cdff;")
        vss_layout.addWidget(vss_title)

        self.vss_usage_lbl = QLabel("Used: Querying... | Allocated: -- | Max: --")
        self.vss_usage_lbl.setStyleSheet("font-size: 11px; color: #a2a2b4; margin: 4px 0;")
        vss_layout.addWidget(self.vss_usage_lbl)

        # Shadow copies table
        self.vss_table = QTableWidget()
        self.vss_table.setMinimumHeight(240)
        self.vss_table.setColumnCount(2)
        self.vss_table.setHorizontalHeaderLabels(["Creation Time", "Shadow Copy ID"])
        self.vss_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.vss_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.vss_table.setWordWrap(True)
        self.vss_table.setTextElideMode(Qt.ElideNone)
        self.vss_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.vss_table.setStyleSheet("QTableWidget { background-color: #14141c; border: 1px solid #282838; color: #e4e4eb; }")
        vss_layout.addWidget(self.vss_table, 1)

        vss_btn_layout = QHBoxLayout()
        self.prune_old_btn = QPushButton("Prune Oldest Restore Point")
        self.prune_old_btn.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 12px; font-size: 11px;")
        self.prune_old_btn.clicked.connect(self._prune_oldest)
        vss_btn_layout.addWidget(self.prune_old_btn)

        self.purge_all_btn = QPushButton("Purge All Restore Points")
        self.purge_all_btn.setStyleSheet("background-color: #381a1a; color: #ff8080; border: 1px solid #5a2626; border-radius: 6px; padding: 6px 12px; font-size: 11px;")
        self.purge_all_btn.clicked.connect(self._purge_all)
        vss_btn_layout.addWidget(self.purge_all_btn)

        vss_layout.addLayout(vss_btn_layout)
        content_layout.addWidget(vss_card, 1)

        # Right Column: Hibernation & Crash Dumps
        right_box = QVBoxLayout()
        right_box.setSpacing(14)

        # Hibernation Card
        hiber_card = QFrame()
        hiber_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 14px;")
        hiber_layout = QVBoxLayout(hiber_card)

        h_title = QLabel("⚡ Hibernation File (hiberfil.sys)")
        h_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #4cc2ff;")
        hiber_layout.addWidget(h_title)

        self.hiber_size_lbl = QLabel("Size: Detecting...")
        self.hiber_size_lbl.setStyleSheet("font-size: 18px; font-weight: bold; color: #ffffff; margin: 4px 0;")
        hiber_layout.addWidget(self.hiber_size_lbl)

        h_desc = QLabel("hiberfil.sys reserves 40–100% of installed RAM. 'Reduced' mode preserves Fast Startup while saving 50% disk space.")
        h_desc.setWordWrap(True)
        h_desc.setStyleSheet("font-size: 11px; color: #8e8ea4; margin-bottom: 8px;")
        hiber_layout.addWidget(h_desc)

        hiber_btns = QVBoxLayout()
        hiber_btns.setSpacing(6)

        self.btn_reduced = QPushButton("⚡ Switch to Reduced Mode (Fast Startup Only)")
        self.btn_reduced.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 7px 12px; font-weight: bold; font-size: 11px;")
        self.btn_reduced.clicked.connect(lambda: self._set_hiber("reduced"))
        hiber_btns.addWidget(self.btn_reduced)

        self.btn_off = QPushButton("❌ Disable Hibernation (Reclaims 100% Space)")
        self.btn_off.setStyleSheet("background-color: #232332; color: #ff8080; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 12px; font-size: 11px;")
        self.btn_off.clicked.connect(lambda: self._set_hiber("off"))
        hiber_btns.addWidget(self.btn_off)

        self.btn_full = QPushButton("🔄 Restore Full Hibernation")
        self.btn_full.setStyleSheet("background-color: #161622; color: #a2a2b4; border: 1px solid #2e2e42; border-radius: 6px; padding: 5px 12px; font-size: 11px;")
        self.btn_full.clicked.connect(lambda: self._set_hiber("full"))
        hiber_btns.addWidget(self.btn_full)

        hiber_layout.addLayout(hiber_btns)
        right_box.addWidget(hiber_card)

        # Crash Dumps Card
        wer_card = QFrame()
        wer_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 14px;")
        wer_layout = QVBoxLayout(wer_card)

        w_title = QLabel("💥 Windows Error Reporting (WER) Crash Dumps")
        w_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #f87171;")
        wer_layout.addWidget(w_title)

        self.wer_size_lbl = QLabel("Crash Dumps: Detecting...")
        self.wer_size_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff; margin: 4px 0;")
        wer_layout.addWidget(self.wer_size_lbl)

        self.clean_wer_btn = QPushButton("Clean Crash Memory Dumps")
        self.clean_wer_btn.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 14px; font-size: 11px;")
        self.clean_wer_btn.clicked.connect(self._clean_wer)
        wer_layout.addWidget(self.clean_wer_btn)

        right_box.addWidget(wer_card)
        content_layout.addLayout(right_box, 1)

        main_layout.addLayout(content_layout, 1)

    def refresh_data(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.refresh_btn.setEnabled(False)
        self._worker = VssWorker("scan")
        self._worker.task_done.connect(self._on_scan_finished)
        start_worker(self._worker)

    def _on_scan_finished(self, data: dict):
        self.pbar.hide()
        self.refresh_btn.setEnabled(True)

        # Update VSS
        shadow = data.get("shadow", {})
        self.vss_usage_lbl.setText(
            f"Used: {shadow.get('used_formatted', '0 B')} | Allocated: {shadow.get('allocated_formatted', '0 B')} | Max: {shadow.get('max_formatted', '0 B')}"
        )

        copies = data.get("copies", [])
        self.vss_table.setRowCount(len(copies))
        for row, c in enumerate(copies):
            self.vss_table.setItem(row, 0, QTableWidgetItem(c.get("creation_time", "Unknown")))
            raw_id = c.get("id", "")
            id_item = QTableWidgetItem(wrap_text_smart(raw_id, 25))
            id_item.setData(Qt.UserRole, raw_id)
            id_item.setToolTip(raw_id)
            self.vss_table.setItem(row, 1, id_item)
        self.vss_table.resizeRowsToContents()
        for r in range(self.vss_table.rowCount()):
            if self.vss_table.rowHeight(r) < 30:
                self.vss_table.setRowHeight(r, 30)

        # Update Hibernation
        hiber = data.get("hiber", {})
        sz = hiber.get("size_bytes", 0)
        exists = hiber.get("exists", False)
        if exists and sz > 0:
            self.hiber_size_lbl.setText(f"{format_bytes(sz)} Active")
        elif exists:
            self.hiber_size_lbl.setText("Active (Windows Locked)")
        else:
            self.hiber_size_lbl.setText("Disabled (0 B)")

        # Update WER
        wer = data.get("wer", {})
        wer_bytes = wer.get("total_bytes", 0)
        wer_count = wer.get("file_count", 0)
        self.wer_size_lbl.setText(f"{format_bytes(wer_bytes)} ({wer_count} Dumps)")

    def _prune_oldest(self):
        confirm = QMessageBox.question(
            self, "Prune Oldest Shadow Copy",
            "Are you sure you want to delete the oldest Windows Restore Point? Recent restore points will be preserved.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
        )
        if confirm == QMessageBox.Yes:
            self.pbar.show()
            self._worker = VssWorker("prune_oldest")
            self._worker.task_done.connect(lambda res: (self.refresh_data(), QMessageBox.information(self, "VSS", "Oldest shadow copy pruned successfully." if res.get("success") else f"Failed: {res.get('error')}")))
            start_worker(self._worker)

    def _purge_all(self):
        confirm = QMessageBox.warning(
            self, "Purge All Shadow Copies",
            "This will delete ALL system restore points on drive C:. This reclaims maximum disk space but removes previous restore states. Proceed?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            self.pbar.show()
            self._worker = VssWorker("purge_all")
            self._worker.task_done.connect(lambda res: (self.refresh_data(), QMessageBox.information(self, "VSS", "All shadow copies purged successfully." if res.get("success") else f"Failed: {res.get('error')}")))
            start_worker(self._worker)

    def _set_hiber(self, mode: str):
        self.pbar.show()
        self._worker = VssWorker("set_hiber", mode=mode)
        self._worker.task_done.connect(lambda res: (self.refresh_data(), QMessageBox.information(self, "Hibernation", f"Hibernation mode switched to {mode}." if res.get("success") else f"Failed: {res.get('error')}")))
        start_worker(self._worker)

    def _clean_wer(self):
        self.pbar.show()
        self._worker = VssWorker("clean_wer")
        self._worker.task_done.connect(lambda res: (self.refresh_data(), QMessageBox.information(self, "Crash Dumps", f"Reclaimed {format_bytes(res.get('freed_bytes', 0))} from {res.get('deleted_count', 0)} crash dumps.")))
        start_worker(self._worker)
