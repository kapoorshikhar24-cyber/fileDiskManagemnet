"""
Installed Apps & Games Real Footprint Inspector Widget
Interactive view that displays installed Windows desktop software, Steam games, and Epic games,
calculating and sorting by their true on-disk footprint to identify storage hogs.
"""

from __future__ import annotations

import os
import subprocess
from typing import Optional, List, Dict, Any

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QProgressBar,
    QMessageBox, QButtonGroup
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QCursor, QFont

from engines.storage_analytics.app_footprint_inspector import AppFootprintInspector
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import wrap_text_smart
from apps.desktop.qt_utils import start_worker


class AppScanWorker(QThread):
    progress_signal = Signal(int, str)
    finished_signal = Signal(list)

    def run(self):
        try:
            apps = AppFootprintInspector.scan_installed_apps(
                calculate_real_sizes=True,
                progress_callback=lambda pct, msg: self.progress_signal.emit(pct, msg),
            )
            self.finished_signal.emit(apps)
        except Exception:
            self.finished_signal.emit([])


class NumericAppSizeItem(QTableWidgetItem):
    """Sortable table widget item for byte sizes."""
    def __init__(self, text: str, size_bytes: int):
        super().__init__(text)
        self.size_bytes = size_bytes

    def __lt__(self, other):
        if isinstance(other, NumericAppSizeItem):
            return self.size_bytes < other.size_bytes
        return super().__lt__(other)


class AppsFootprintWidget(QWidget):
    """Visual interface for inspecting installed applications and games by real disk usage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scan_worker: Optional[AppScanWorker] = None
        self.raw_apps: List[Dict[str, Any]] = []
        self.active_filter: str = "ALL"
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Header Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)

        self.kpi_count = self._create_kpi_card("INSTALLED SOFTWARE", "--", "Discovered across Registry & Game Launchers")
        kpi_row.addWidget(self.kpi_count)

        self.kpi_size = self._create_kpi_card("TOTAL DISK FOOTPRINT", "--", "Actual measured space consumed on disk")
        kpi_row.addWidget(self.kpi_size)

        self.kpi_games = self._create_kpi_card("GAMES INSTALLED", "--", "Steam and Epic Games library items")
        kpi_row.addWidget(self.kpi_games)

        layout.addLayout(kpi_row)

        # Controls & Filter Bar
        ctrl_card = QFrame()
        ctrl_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 10px;")
        cc_layout = QHBoxLayout(ctrl_card)
        cc_layout.setContentsMargins(10, 8, 10, 8)
        cc_layout.setSpacing(10)

        # Search bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter installed apps or games by name or publisher...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 12px; font-size: 12px;")
        self.search_input.textChanged.connect(self._apply_filters)
        cc_layout.addWidget(self.search_input, stretch=2)

        # Filter Pills
        self.btn_group = QButtonGroup(self)
        filters = [("All Software", "ALL"), ("Games Only", "GAMES"), ("Large (> 1 GB)", "LARGE")]

        for text, f_key in filters:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setChecked(f_key == "ALL")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton { background-color: #232332; color: #a2a2b4; border: 1px solid #38384c; border-radius: 14px; padding: 5px 12px; font-size: 11px; font-weight: 500; }
                QPushButton:hover { background-color: #2c2c3e; color: #ffffff; }
                QPushButton:checked { background-color: #0078d4; color: #ffffff; font-weight: bold; border: 1px solid #1084d8; }
            """)
            btn.clicked.connect(lambda _, k=f_key: self._set_filter(k))
            self.btn_group.addButton(btn)
            cc_layout.addWidget(btn)

        self.rescan_btn = QPushButton("🔄 Rescan Footprint")
        self.rescan_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 6px 16px; font-weight: bold; font-size: 12px;")
        self.rescan_btn.setCursor(Qt.PointingHandCursor)
        self.rescan_btn.clicked.connect(self.start_scan)
        cc_layout.addWidget(self.rescan_btn)

        layout.addWidget(ctrl_card)

        # Progress Indicator
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(5)
        self.pbar.setRange(0, 100)
        self.pbar.setValue(0)
        self.pbar.setTextVisible(False)
        self.pbar.setStyleSheet("QProgressBar { background-color: #14141c; border: none; } QProgressBar::chunk { background-color: #0078d4; }")
        layout.addWidget(self.pbar)

        self.status_lbl = QLabel("Ready to analyze installed applications and real sizes.")
        self.status_lbl.setStyleSheet("font-size: 11px; color: #8e8ea4; padding: 0 4px;")
        layout.addWidget(self.status_lbl)

        # Table
        self.table = QTableWidget(0, 6)
        self.table.setMinimumHeight(360)
        self.table.setHorizontalHeaderLabels([
            "Application / Game Name", "Publisher", "Real Disk Footprint", "Source", "Install Location", "Actions"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        layout.addWidget(self.table)

    def _create_kpi_card(self, title: str, value: str, sub: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 12px;")
        l = QVBoxLayout(card)
        l.setSpacing(4)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #8e8ea6; letter-spacing: 0.5px;")
        l.addWidget(t_lbl)

        v_lbl = QLabel(value)
        v_lbl.setObjectName("card_val")
        v_lbl.setStyleSheet("font-size: 20px; font-weight: bold; color: #4cc2ff; margin: 2px 0;")
        l.addWidget(v_lbl)

        s_lbl = QLabel(sub)
        s_lbl.setStyleSheet("font-size: 10px; color: #767688;")
        l.addWidget(s_lbl)
        return card

    def _set_kpi(self, card: QFrame, val: str):
        lbl = card.findChild(QLabel, "card_val")
        if lbl:
            lbl.setText(val)

    def _set_filter(self, f_key: str):
        self.active_filter = f_key
        self._apply_filters()

    def start_scan(self):
        if self.scan_worker and self.scan_worker.isRunning():
            return
        self.rescan_btn.setEnabled(False)
        self.rescan_btn.setText("Scanning...")
        self.pbar.setRange(0, 0)
        self.status_lbl.setText("Inspecting Windows Registry and game launcher manifests...")

        self.scan_worker = AppScanWorker()
        self.scan_worker.progress_signal.connect(self._on_scan_progress)
        self.scan_worker.finished_signal.connect(self._on_scan_finished)
        start_worker(self.scan_worker)

    def _on_scan_progress(self, pct: int, msg: str):
        self.pbar.setRange(0, 100)
        self.pbar.setValue(pct)
        self.status_lbl.setText(msg)

    def _on_scan_finished(self, apps: list):
        self.rescan_btn.setEnabled(True)
        self.rescan_btn.setText("🔄 Rescan Footprint")
        self.pbar.setValue(100)
        self.raw_apps = apps

        total_bytes = sum(a.get("size_bytes", 0) for a in apps)
        games_count = sum(1 for a in apps if a.get("is_game"))

        self._set_kpi(self.kpi_count, f"{len(apps):,} Items")
        self._set_kpi(self.kpi_size, format_bytes(total_bytes))
        self._set_kpi(self.kpi_games, f"{games_count} Games")

        self.status_lbl.setText(
            f"Analysis complete: Discovered {len(apps):,} installed software packages consuming <b>{format_bytes(total_bytes)}</b>."
        )

        self._apply_filters()

    def _apply_filters(self):
        search = self.search_input.text().strip().lower()
        filtered = []

        for a in self.raw_apps:
            name = a.get("name", "").lower()
            pub = a.get("publisher", "").lower()
            loc = a.get("install_location", "").lower()
            sz = a.get("size_bytes", 0)
            is_game = a.get("is_game", False)

            if search and search not in name and search not in pub and search not in loc:
                continue

            if self.active_filter == "GAMES" and not is_game:
                continue
            elif self.active_filter == "LARGE" and sz < 1024 * 1024 * 1024:
                continue

            filtered.append(a)

        self._populate_table(filtered)

    def _populate_table(self, apps: list):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(apps))

        for row, a in enumerate(apps):
            # Col 0: Name (with Game icon)
            is_game = a.get("is_game", False)
            icon = "🎮 " if is_game else "💻 "
            item_name = QTableWidgetItem(wrap_text_smart(f"{icon}{a.get('name', 'Unknown')}", 25))
            f = item_name.font()
            f.setBold(True)
            item_name.setFont(f)
            item_name.setToolTip(f"{a.get('name')}\nVersion: {a.get('version', 'Unknown')}")
            self.table.setItem(row, 0, item_name)

            # Col 1: Publisher
            item_pub = QTableWidgetItem(wrap_text_smart(a.get("publisher", "Unknown"), 20))
            self.table.setItem(row, 1, item_pub)

            # Col 2: Real Disk Footprint (Numeric Sort)
            sz = a.get("size_bytes", 0)
            item_sz = NumericAppSizeItem(format_bytes(sz), sz)
            item_sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if sz > 5 * 1024 * 1024 * 1024:
                item_sz.setForeground(Qt.red if hasattr(Qt, "red") else Qt.white)
            self.table.setItem(row, 2, item_sz)

            # Col 3: Source (Registry, Steam, Epic)
            item_src = QTableWidgetItem(a.get("source", "Registry"))
            self.table.setItem(row, 3, item_src)

            # Col 4: Location
            loc = a.get("install_location", "")
            item_loc = QTableWidgetItem(wrap_text_smart(loc, 28))
            item_loc.setData(Qt.UserRole, loc)
            item_loc.setToolTip(loc)
            self.table.setItem(row, 4, item_loc)

            # Col 5: Actions Widget
            act_widget = QWidget()
            act_layout = QHBoxLayout(act_widget)
            act_layout.setContentsMargins(4, 2, 4, 2)
            act_layout.setSpacing(6)

            if loc and os.path.exists(loc):
                open_btn = QPushButton("📁")
                open_btn.setToolTip("Open Installation Folder in Explorer")
                open_btn.setStyleSheet("background-color: #232332; border: 1px solid #3c3c52; border-radius: 4px; padding: 2px 6px; font-size: 11px;")
                open_btn.setCursor(Qt.PointingHandCursor)
                open_btn.clicked.connect(lambda _, p=loc: self._open_dir(p))
                act_layout.addWidget(open_btn)

            uninst_str = a.get("uninstall_string", "")
            if uninst_str:
                uninst_btn = QPushButton("🗑️")
                uninst_btn.setToolTip("Launch Native Uninstaller")
                uninst_btn.setStyleSheet("background-color: #381a1a; border: 1px solid #5a2626; color: #ff8080; border-radius: 4px; padding: 2px 6px; font-size: 11px;")
                uninst_btn.setCursor(Qt.PointingHandCursor)
                uninst_btn.clicked.connect(lambda _, u=uninst_str, n=a.get("name"): self._launch_uninstaller(u, n))
                act_layout.addWidget(uninst_btn)

            act_layout.addStretch()
            self.table.setCellWidget(row, 5, act_widget)

        self.table.setSortingEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 36:
                self.table.setRowHeight(r, 36)

    def _open_dir(self, path: str):
        if path and os.path.exists(path):
            subprocess.Popen(f'explorer.exe "{os.path.normpath(path)}"')

    def _launch_uninstaller(self, uninstall_cmd: str, app_name: str):
        confirm = QMessageBox.question(
            self,
            "Launch Uninstaller",
            f"Do you want to run the official uninstaller for:\n\n{app_name}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if confirm == QMessageBox.Yes:
            try:
                subprocess.Popen(uninstall_cmd, shell=True)
            except Exception as e:
                QMessageBox.warning(self, "Uninstaller Error", f"Failed to execute uninstaller: {e}")
