"""
OneDrive "Free Up Space" (Cloud Files Dehydration) Widget
Cleanup Center Tab 8:
Identifies locally hydrated files inside OneDrive consuming physical SSD space and
dehydrates them to cloud-only placeholders (`attrib +U -P`) without deleting cloud files.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog,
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
from engines.cleanup.onedrive_dehydrator import OneDriveDehydrator


class NumericSortItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericSortItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class OneDriveWorker(QThread):
    scan_done = Signal(dict)
    dehydrate_done = Signal(dict)

    def __init__(self, action: str, **kwargs):
        super().__init__()
        self.action = action
        self.kwargs = kwargs

    def run(self):
        try:
            if self.action == "scan":
                res = OneDriveDehydrator.scan_hydrated_items(root_path=self.kwargs.get("root_path"))
                self.scan_done.emit(res)
            elif self.action == "free_up":
                res = OneDriveDehydrator.free_up_space(self.kwargs.get("paths", []))
                self.dehydrate_done.emit(res)
        except Exception as e:
            if self.action == "scan":
                self.scan_done.emit({"roots": [], "items": [], "total_local_bytes": 0, "cloud_only_count": 0, "error": str(e)})
            else:
                self.dehydrate_done.emit({"success": False, "reclaimed_bytes": 0, "error": str(e)})


class OneDriveWidget(QWidget):
    """Cleanup Center tab for dehydrating local OneDrive files to cloud-only placeholders."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[OneDriveWorker] = None
        self._loaded_once: bool = False
        self._custom_root: Optional[str] = None
        self._items: List[Dict[str, Any]] = []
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
        t_lbl = QLabel("☁️ OneDrive 'Free Up Space' (Smart Cloud Dehydration)")
        t_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        d_lbl = QLabel(
            "Convert locally cached OneDrive files back into cloud-only placeholders (`attrib +U -P`) to reclaim SSD space without deleting anything from OneDrive."
        )
        d_lbl.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        d_lbl.setWordWrap(True)
        t_box.addWidget(t_lbl)
        t_box.addWidget(d_lbl)
        h_lay.addLayout(t_box, 1)

        pick_btn = QPushButton("📁 Select OneDrive Folder...")
        pick_btn.setProperty("class", "secondary-btn")
        pick_btn.setCursor(Qt.PointingHandCursor)
        pick_btn.clicked.connect(self._pick_root)
        h_lay.addWidget(pick_btn)

        self.rescan_btn = QPushButton("🔄 Scan Local Copies")
        self.rescan_btn.setProperty("class", "primary-btn")
        self.rescan_btn.setCursor(Qt.PointingHandCursor)
        self.rescan_btn.clicked.connect(self.rescan)
        h_lay.addWidget(self.rescan_btn)
        layout.addWidget(hdr)

        # KPI Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_local = self._make_kpi("LOCAL ONEDRIVE FOOTPRINT", "--", "#38bdf8")
        self.kpi_hydrated = self._make_kpi("LARGE LOCAL FILES (>=5 MB)", "--", "#fbbf24")
        self.kpi_cloud = self._make_kpi("ALREADY CLOUD-ONLY", "--", "#4ade80")
        kpi_row.addWidget(self.kpi_local)
        kpi_row.addWidget(self.kpi_hydrated)
        kpi_row.addWidget(self.kpi_cloud)
        layout.addLayout(kpi_row)

        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(4)
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 0)
        self.pbar.hide()
        layout.addWidget(self.pbar)

        # Controls Bar
        bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter OneDrive files by name or path...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        self.search_input.textChanged.connect(self._populate_table)
        bar.addWidget(self.search_input, 2)

        sel_old_btn = QPushButton("☑️ Select >30d Local")
        sel_old_btn.setProperty("class", "secondary-btn")
        sel_old_btn.setCursor(Qt.PointingHandCursor)
        sel_old_btn.clicked.connect(self._select_old_items)
        bar.addWidget(sel_old_btn)

        open_btn = QPushButton("📂 Open in Explorer")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self._open_selected)
        bar.addWidget(open_btn)

        self.free_btn = QPushButton("☁️ Free Up Space (Cloud-Only)")
        self.free_btn.setProperty("class", "primary-btn")
        self.free_btn.setCursor(Qt.PointingHandCursor)
        self.free_btn.clicked.connect(self._free_checked)
        bar.addWidget(self.free_btn)
        layout.addLayout(bar)

        self.status_lbl = QLabel("Ready to scan OneDrive folders.")
        self.status_lbl.setStyleSheet("font-size: 11px; color: #8e8ea6;")
        layout.addWidget(self.status_lbl)

        self.table = QTableWidget(0, 6)
        self.table.setMinimumHeight(340)
        self.table.setHorizontalHeaderLabels(["Select", "File Name", "Local Size", "Age", "Sync State", "Full Path"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 55)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSortingEnabled(True)
        layout.addWidget(self.table, 1)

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

    def _pick_root(self):
        chosen = QFileDialog.getExistingDirectory(self, "Select OneDrive Folder")
        if chosen:
            self._custom_root = chosen
            self.rescan()

    def rescan(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.rescan_btn.setEnabled(False)
        self.status_lbl.setText("Scanning OneDrive directories for locally hydrated files...")
        self._worker = OneDriveWorker("scan", root_path=self._custom_root)
        self._worker.scan_done.connect(self._on_scan_done)
        start_worker(self._worker)

    def _on_scan_done(self, data: dict):
        self.pbar.hide()
        self.rescan_btn.setEnabled(True)
        self._items = data.get("items", [])
        roots = data.get("roots", [])

        self._set_kpi(self.kpi_local, data.get("formatted_total", "0 B"))
        self._set_kpi(self.kpi_hydrated, f"{len(self._items):,}")
        self._set_kpi(self.kpi_cloud, f"{data.get('cloud_only_count', 0):,} files")

        if not roots:
            self.status_lbl.setText("No OneDrive sync folder detected automatically. Use 'Select OneDrive Folder...' to browse.")
        else:
            self.status_lbl.setText(f"Scanned {', '.join(roots)} — {len(self._items)} large local files can be dehydrated to cloud-only.")

        self._populate_table()

    def _populate_table(self):
        q = self.search_input.text().strip().lower()
        filtered = [
            it for it in self._items
            if not q or q in it.get("filename", "").lower() or q in it.get("path", "").lower()
        ]

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(filtered))
        for r, it in enumerate(filtered):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked)
            self.table.setItem(r, 0, chk)

            self.table.setItem(r, 1, QTableWidgetItem(wrap_text_smart(it.get("filename", ""), 22)))

            sz_item = NumericSortItem(it.get("formatted_size", "0 B"), it.get("local_bytes", 0))
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sz_item.setForeground(QColor("#38bdf8"))
            self.table.setItem(r, 2, sz_item)

            age = it.get("age_days", 0)
            age_item = NumericSortItem(f"{age}d", age)
            age_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 3, age_item)

            st_item = QTableWidgetItem(it.get("status", ""))
            st_item.setForeground(QColor("#fbbf24" if it.get("is_pinned") else "#60cdff"))
            self.table.setItem(r, 4, st_item)

            raw_p = it.get("path", "")
            p_item = QTableWidgetItem(wrap_text_smart(raw_p, 28))
            p_item.setData(Qt.UserRole, raw_p)
            p_item.setToolTip(raw_p)
            self.table.setItem(r, 5, p_item)

        self.table.setSortingEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) < 32:
                self.table.setRowHeight(r, 32)

    def _select_old_items(self):
        for r in range(self.table.rowCount()):
            age_item = self.table.item(r, 3)
            chk = self.table.item(r, 0)
            if age_item and chk and getattr(age_item, "sort_key", 0) >= 30:
                chk.setCheckState(Qt.Checked)

    def _open_selected(self):
        r = self.table.currentRow()
        if r < 0:
            return
        p_item = self.table.item(r, 5)
        path = (p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")) if p_item else ""
        if path and os.path.exists(path):
            subprocess.Popen(f'explorer.exe /select,"{os.path.normpath(path)}"')

    def _free_checked(self):
        if self._worker and self._worker.isRunning():
            return
        paths: List[str] = []
        for r in range(self.table.rowCount()):
            chk = self.table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                p_item = self.table.item(r, 5)
                if p_item:
                    raw = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                    if raw:
                        paths.append(raw)
        if not paths:
            QMessageBox.information(self, "No Files Checked", "Please check one or more OneDrive files to convert to cloud-only.")
            return
        ans = QMessageBox.question(
            self,
            "Free Up OneDrive Space",
            f"Convert {len(paths)} selected file(s) to cloud-only placeholders (`attrib +U -P`)?\n\n"
            f"☁️ Safe: Files remain in OneDrive cloud and re-download automatically if opened.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText(f"Dehydrating {len(paths)} file(s) to cloud-only...")
        self._worker = OneDriveWorker("free_up", paths=paths)
        self._worker.dehydrate_done.connect(self._on_dehydrate_done)
        start_worker(self._worker)

    def _on_dehydrate_done(self, res: dict):
        self.pbar.hide()
        if res.get("success"):
            QMessageBox.information(
                self,
                "OneDrive Space Freed",
                f"Processed {res.get('processed_count', 0)} file(s).\nLocal SSD Space Reclaimed: {res.get('formatted_reclaimed', '0 B')}",
            )
        else:
            QMessageBox.warning(self, "OneDrive Notice", res.get("error", "Could not dehydrate selected files."))
        self.rescan()
