"""
Old Windows Driver Store (pnputil) & Windows.old Cleaner Widget
Cleanup Center Tab 7:
1. Enumerates superseded OEM driver packages (old GPU/chipset/printer drivers) and safely prunes them.
2. Detects and removes Windows.old, $WINDOWS.~BT, and $WINDOWS.~WS upgrade leftovers.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.components.drive_card import format_bytes
from apps.desktop.qt_utils import start_worker
from apps.desktop.themes.fluent import wrap_text_smart
from engines.cleanup.dev_virtualization_cleaner import is_admin
from engines.cleanup.driver_windows_old_cleaner import DriverWindowsOldCleaner


class NumericSortItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericSortItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class DriverCleanerWorker(QThread):
    scan_done = Signal(dict)
    action_done = Signal(dict)

    def __init__(self, action: str, **kwargs):
        super().__init__()
        self.action = action
        self.kwargs = kwargs

    def run(self):
        try:
            if self.action == "scan":
                drv = DriverWindowsOldCleaner.scan_driver_store()
                if self.isInterruptionRequested():
                    return
                win_old = DriverWindowsOldCleaner.scan_windows_old_leftovers()
                self.scan_done.emit({"driver_data": drv, "win_old": win_old})
            elif self.action == "delete_drivers":
                res = DriverWindowsOldCleaner.delete_driver_packages(self.kwargs.get("names", []))
                self.action_done.emit({"action": "delete_drivers", **res})
            elif self.action == "clean_win_old":
                res = DriverWindowsOldCleaner.clean_windows_old_folder(self.kwargs.get("path", ""))
                self.action_done.emit({"action": "clean_win_old", **res})
        except Exception as e:
            if self.action == "scan":
                self.scan_done.emit({"driver_data": {"drivers": [], "total_bytes": 0, "superseded_bytes": 0}, "win_old": [], "error": str(e)})
            else:
                self.action_done.emit({"action": self.action, "success": False, "error": str(e)})


class DriverCleanerWidget(QWidget):
    """Cleanup Center tab for Old Driver Store packages and Windows.old."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[DriverCleanerWorker] = None
        self._loaded_once: bool = False
        self._drivers: List[Dict[str, Any]] = []
        self._win_old: List[Dict[str, Any]] = []
        self._init_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.rescan()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Header
        hdr = QFrame()
        hdr.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 10px;")
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(10, 8, 10, 8)

        t_box = QVBoxLayout()
        t_lbl = QLabel("🚘 Old Driver Store (pnputil) & Windows.old Cleaner")
        t_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        d_lbl = QLabel(
            "Identify superseded GPU/chipset/peripheral driver packages in DriverStore and remove old Windows upgrade leftovers."
        )
        d_lbl.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        d_lbl.setWordWrap(True)
        t_box.addWidget(t_lbl)
        t_box.addWidget(d_lbl)
        h_lay.addLayout(t_box, 1)

        admin_ok = is_admin()
        badge = QLabel("🛡️ Admin (Full Pruning Enabled)" if admin_ok else "⚠️ Standard User (Run as Admin to Prune)")
        badge.setStyleSheet(
            f"font-size: 11px; font-weight: 600; padding: 4px 10px; border-radius: 6px; "
            f"color: {'#4ade80' if admin_ok else '#fbbf24'}; background-color: {'#143322' if admin_ok else '#382b14'};"
        )
        h_lay.addWidget(badge)

        self.rescan_btn = QPushButton("🔄 Scan Drivers & Windows.old")
        self.rescan_btn.setProperty("class", "primary-btn")
        self.rescan_btn.setCursor(Qt.PointingHandCursor)
        self.rescan_btn.clicked.connect(self.rescan)
        h_lay.addWidget(self.rescan_btn)
        layout.addWidget(hdr)

        # KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_drv_total = self._make_kpi("TOTAL DRIVER STORE", "--", "#38bdf8")
        self.kpi_superseded = self._make_kpi("SUPERSEDED DRIVERS", "--", "#fbbf24")
        self.kpi_win_old = self._make_kpi("WINDOWS.OLD LEFTOVERS", "--", "#f87171")
        kpi_row.addWidget(self.kpi_drv_total)
        kpi_row.addWidget(self.kpi_superseded)
        kpi_row.addWidget(self.kpi_win_old)
        layout.addLayout(kpi_row)

        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(4)
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 0)
        self.pbar.hide()
        layout.addWidget(self.pbar)

        self.status_lbl = QLabel("Ready to inspect DriverStore\\FileRepository and Windows.old.")
        self.status_lbl.setStyleSheet("font-size: 11px; color: #8e8ea6;")
        layout.addWidget(self.status_lbl)

        # Section 1: Windows.old & Upgrade Leftovers
        win_card = QFrame()
        win_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #28283a; border-radius: 8px; padding: 10px;")
        w_lay = QVBoxLayout(win_card)
        w_hdr = QHBoxLayout()
        w_title = QLabel("🪟 Windows Upgrade Leftovers (Windows.old / $WINDOWS.~BT)")
        w_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #f87171;")
        w_hdr.addWidget(w_title)
        w_hdr.addStretch()
        clean_win_btn = QPushButton("🗑️ Remove Selected Upgrade Folder")
        clean_win_btn.setProperty("class", "danger-btn")
        clean_win_btn.setCursor(Qt.PointingHandCursor)
        clean_win_btn.clicked.connect(self._clean_selected_win_old)
        w_hdr.addWidget(clean_win_btn)
        w_lay.addLayout(w_hdr)

        self.win_table = QTableWidget(0, 4)
        self.win_table.setMinimumHeight(130)
        self.win_table.setMaximumHeight(190)
        self.win_table.setHorizontalHeaderLabels(["Leftover Folder", "Size", "Age", "Full Path"])
        self.win_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.win_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.win_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.win_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.win_table.setWordWrap(True)
        self.win_table.setTextElideMode(Qt.ElideNone)
        self.win_table.setSelectionBehavior(QTableWidget.SelectRows)
        w_lay.addWidget(self.win_table)
        layout.addWidget(win_card)

        # Section 2: Driver Store Packages
        drv_card = QFrame()
        drv_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #28283a; border-radius: 8px; padding: 10px;")
        d_lay = QVBoxLayout(drv_card)
        d_bar = QHBoxLayout()

        self.drv_search = QLineEdit()
        self.drv_search.setPlaceholderText("🔍 Filter drivers (e.g., NVIDIA, AMD, Realtek, oem)...")
        self.drv_search.setClearButtonEnabled(True)
        self.drv_search.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        self.drv_search.textChanged.connect(self._populate_driver_table)
        d_bar.addWidget(self.drv_search, 2)

        self.drv_filter_combo = QComboBox()
        self.drv_filter_combo.addItem("All Drivers", "ALL")
        self.drv_filter_combo.addItem("Superseded (Older) Only", "SUPERSEDED")
        self.drv_filter_combo.currentIndexChanged.connect(self._populate_driver_table)
        d_bar.addWidget(self.drv_filter_combo)

        sel_sup_btn = QPushButton("☑️ Select Superseded")
        sel_sup_btn.setProperty("class", "secondary-btn")
        sel_sup_btn.setCursor(Qt.PointingHandCursor)
        sel_sup_btn.clicked.connect(self._select_superseded)
        d_bar.addWidget(sel_sup_btn)

        open_drv_btn = QPushButton("📂 Open Store Folder")
        open_drv_btn.setProperty("class", "secondary-btn")
        open_drv_btn.setCursor(Qt.PointingHandCursor)
        open_drv_btn.clicked.connect(self._open_selected_driver_repo)
        d_bar.addWidget(open_drv_btn)

        del_drv_btn = QPushButton("🗑️ Prune Checked Drivers")
        del_drv_btn.setProperty("class", "danger-btn")
        del_drv_btn.setCursor(Qt.PointingHandCursor)
        del_drv_btn.clicked.connect(self._delete_checked_drivers)
        d_bar.addWidget(del_drv_btn)
        d_lay.addLayout(d_bar)

        self.drv_table = QTableWidget(0, 7)
        self.drv_table.setMinimumHeight(320)
        self.drv_table.setHorizontalHeaderLabels([
            "Select", "Status", "Published Name", "Original INF", "Provider / Class", "Version", "Size"
        ])
        self.drv_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.drv_table.setColumnWidth(0, 55)
        self.drv_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.drv_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.drv_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.drv_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.drv_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.drv_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.drv_table.setWordWrap(True)
        self.drv_table.setTextElideMode(Qt.ElideNone)
        self.drv_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.drv_table.setSortingEnabled(True)
        d_lay.addWidget(self.drv_table, 1)

        layout.addWidget(drv_card, 1)

    def _make_kpi(self, title: str, value: str, color: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("background-color: #1a1a26; border: 1px solid #28283a; border-radius: 8px; padding: 10px;")
        l = QVBoxLayout(card)
        l.setContentsMargins(10, 8, 10, 8)
        t = QLabel(title)
        t.setStyleSheet("font-size: 10px; font-weight: bold; color: #8e8ea6;")
        l.addWidget(t)
        v = QLabel(value)
        v.setObjectName("kpi_val")
        v.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {color};")
        l.addWidget(v)
        return card

    def _set_kpi(self, card: QFrame, val: str):
        lbl = card.findChild(QLabel, "kpi_val")
        if lbl:
            lbl.setText(val)

    def rescan(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.rescan_btn.setEnabled(False)
        self.status_lbl.setText("Enumerating OEM drivers with pnputil and measuring DriverStore...")
        self._worker = DriverCleanerWorker("scan")
        self._worker.scan_done.connect(self._on_scan_done)
        start_worker(self._worker)

    def _on_scan_done(self, data: dict):
        self.pbar.hide()
        self.rescan_btn.setEnabled(True)

        drv_data = data.get("driver_data", {})
        self._drivers = drv_data.get("drivers", [])
        self._win_old = data.get("win_old", [])

        win_old_bytes = sum(x.get("size_bytes", 0) for x in self._win_old)
        self._set_kpi(self.kpi_drv_total, drv_data.get("formatted_total", "0 B"))
        self._set_kpi(self.kpi_superseded, drv_data.get("formatted_superseded", "0 B"))
        self._set_kpi(self.kpi_win_old, format_bytes(win_old_bytes))

        self._populate_win_table()
        self._populate_driver_table()

        sup_cnt = sum(1 for d in self._drivers if d.get("is_superseded"))
        self.status_lbl.setText(
            f"Found {len(self._drivers)} OEM driver packages ({sup_cnt} superseded) and {len(self._win_old)} Windows upgrade leftover folder(s)."
        )

    def _populate_win_table(self):
        self.win_table.setRowCount(len(self._win_old))
        for r, item in enumerate(self._win_old):
            self.win_table.setItem(r, 0, QTableWidgetItem(wrap_text_smart(item.get("name", ""), 24)))
            sz_item = NumericSortItem(item.get("formatted_size", "0 B"), item.get("size_bytes", 0))
            sz_item.setForeground(QColor("#f87171"))
            self.win_table.setItem(r, 1, sz_item)
            self.win_table.setItem(r, 2, QTableWidgetItem(f"{item.get('age_days', 0)}d"))
            raw_p = item.get("path", "")
            p_item = QTableWidgetItem(wrap_text_smart(raw_p, 28))
            p_item.setData(Qt.UserRole, raw_p)
            p_item.setToolTip(raw_p)
            self.win_table.setItem(r, 3, p_item)
        self.win_table.resizeRowsToContents()

    def _populate_driver_table(self):
        q = self.drv_search.text().strip().lower()
        mode = self.drv_filter_combo.currentData() or "ALL"

        filtered = []
        for d in self._drivers:
            if mode == "SUPERSEDED" and not d.get("is_superseded"):
                continue
            blob = " ".join([
                d.get("published_name", ""),
                d.get("original_name", ""),
                d.get("provider_name", ""),
                d.get("class_name", ""),
                d.get("driver_version", ""),
            ]).lower()
            if q and q not in blob:
                continue
            filtered.append(d)

        self.drv_table.setSortingEnabled(False)
        self.drv_table.setRowCount(len(filtered))
        for r, d in enumerate(filtered):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked)
            self.drv_table.setItem(r, 0, chk)

            is_sup = d.get("is_superseded", False)
            st_item = QTableWidgetItem("🟡 Superseded" if is_sup else "🟢 Latest")
            st_item.setForeground(QColor("#fbbf24" if is_sup else "#4ade80"))
            self.drv_table.setItem(r, 1, st_item)

            pub_item = QTableWidgetItem(d.get("published_name", ""))
            pub_item.setData(Qt.UserRole, d.get("repo_path", ""))
            self.drv_table.setItem(r, 2, pub_item)

            self.drv_table.setItem(r, 3, QTableWidgetItem(wrap_text_smart(d.get("original_name", ""), 22)))

            prov_cls = f"{d.get('provider_name', '')} ({d.get('class_name', '')})"
            self.drv_table.setItem(r, 4, QTableWidgetItem(wrap_text_smart(prov_cls, 26)))

            self.drv_table.setItem(r, 5, QTableWidgetItem(wrap_text_smart(d.get("driver_version", ""), 20)))

            sz = d.get("size_bytes", 0)
            sz_item = NumericSortItem(d.get("formatted_size", "Unknown"), sz)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.drv_table.setItem(r, 6, sz_item)

        self.drv_table.setSortingEnabled(True)
        self.drv_table.resizeRowsToContents()
        for r in range(self.drv_table.rowCount()):
            if self.drv_table.rowHeight(r) < 32:
                self.drv_table.setRowHeight(r, 32)

    def _select_superseded(self):
        for r in range(self.drv_table.rowCount()):
            st = self.drv_table.item(r, 1)
            chk = self.drv_table.item(r, 0)
            if st and chk and "Superseded" in st.text():
                chk.setCheckState(Qt.Checked)

    def _open_selected_driver_repo(self):
        r = self.drv_table.currentRow()
        if r < 0:
            return
        pub_item = self.drv_table.item(r, 2)
        repo_p = pub_item.data(Qt.UserRole) if pub_item else ""
        if repo_p and os.path.exists(repo_p):
            subprocess.Popen(f'explorer.exe "{os.path.normpath(repo_p)}"')

    def _delete_checked_drivers(self):
        if self._worker and self._worker.isRunning():
            return
        names: List[str] = []
        for r in range(self.drv_table.rowCount()):
            chk = self.drv_table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                pub_item = self.drv_table.item(r, 2)
                if pub_item and pub_item.text():
                    names.append(pub_item.text().strip())
        if not names:
            QMessageBox.information(self, "No Drivers Checked", "Please check one or more superseded driver packages to prune.")
            return
        ans = QMessageBox.question(
            self,
            "Prune Driver Store Packages",
            f"Remove {len(names)} selected OEM driver package(s) via `pnputil /delete-driver`?\n\n"
            f"🛡️ Safe: Windows automatically refuses to remove any driver currently in use.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText(f"Pruning {len(names)} driver package(s)...")
        self._worker = DriverCleanerWorker("delete_drivers", names=names)
        self._worker.action_done.connect(self._on_action_done)
        start_worker(self._worker)

    def _clean_selected_win_old(self):
        if self._worker and self._worker.isRunning():
            return
        r = self.win_table.currentRow()
        if r < 0:
            QMessageBox.information(self, "No Folder Selected", "Please select a Windows upgrade leftover row to remove.")
            return
        p_item = self.win_table.item(r, 3)
        path = p_item.data(Qt.UserRole) if p_item else ""
        if not path:
            return
        ans = QMessageBox.warning(
            self,
            "Remove Windows Upgrade Folder",
            f"Permanently delete:\n{path}\n\nWarning: Removing Windows.old prevents rolling back to your previous Windows version.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText(f"Removing {path}...")
        self._worker = DriverCleanerWorker("clean_win_old", path=path)
        self._worker.action_done.connect(self._on_action_done)
        start_worker(self._worker)

    def _on_action_done(self, res: dict):
        self.pbar.hide()
        if res.get("action") == "delete_drivers":
            if res.get("success"):
                QMessageBox.information(
                    self,
                    "Driver Store Cleanup",
                    f"Removed {res.get('deleted_count', 0)} driver package(s).\nSkipped/In-Use: {res.get('failed_count', 0)}",
                )
            else:
                QMessageBox.warning(self, "Driver Cleanup Notice", res.get("error", "Could not delete selected drivers."))
        elif res.get("action") == "clean_win_old":
            if res.get("success"):
                QMessageBox.information(
                    self,
                    "Upgrade Leftover Removed",
                    f"Successfully reclaimed {res.get('formatted_reclaimed', '0 B')}!",
                )
            else:
                QMessageBox.warning(self, "Cleanup Error", res.get("error", "Failed to remove folder."))
        self.rescan()
