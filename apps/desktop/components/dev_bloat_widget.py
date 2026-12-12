"""
Deep Developer, Virtualization & AI/ML Bloat Cleaner Widget
Cleanup Center Tab 6:
1. Docker & WSL2 Virtual Disk (.vhdx) Compactor
2. Dev Environment & Package Store Inspector (node_modules, .venv, Rust target, .NET bin/obj, Gradle, Conda)
3. AI/ML Model Cache Manager (HuggingFace, Ollama, PyTorch, LM Studio, Whisper)
"""

from __future__ import annotations

import os
import subprocess
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.components.drive_card import format_bytes
from apps.desktop.qt_utils import start_worker
from apps.desktop.themes.fluent import wrap_text_smart
from engines.cleanup.dev_virtualization_cleaner import DevVirtualizationCleaner, is_admin


class NumericSortItem(QTableWidgetItem):
    """Numeric-sortable QTableWidgetItem for byte sizes and ages."""

    def __init__(self, text: str, sort_key: int | float):
        super().__init__(text)
        self.sort_key = sort_key

    def __lt__(self, other):
        if isinstance(other, NumericSortItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class DevBloatWorker(QThread):
    """Background worker for scanning/compacting/cleaning developer & virtualization bloat."""

    scan_all_done = Signal(dict)
    action_done = Signal(dict)

    def __init__(self, action: str, **kwargs):
        super().__init__()
        self.action = action
        self.kwargs = kwargs

    def run(self):
        try:
            if self.action == "scan_all":
                custom_root = self.kwargs.get("custom_root")
                roots = [custom_root] if custom_root else None
                vhdx = DevVirtualizationCleaner.scan_wsl_docker_vhdx()
                if self.isInterruptionRequested():
                    return
                dev = DevVirtualizationCleaner.scan_dev_environments(search_roots=roots)
                if self.isInterruptionRequested():
                    return
                ai = DevVirtualizationCleaner.scan_ai_ml_models()
                self.scan_all_done.emit({"vhdx": vhdx, "dev": dev, "ai": ai})
            elif self.action == "compact_vhdx":
                res = DevVirtualizationCleaner.compact_vhdx(self.kwargs.get("path", ""))
                self.action_done.emit({"action": "compact_vhdx", **res})
            elif self.action == "docker_prune":
                res = DevVirtualizationCleaner.run_docker_prune(include_volumes=self.kwargs.get("include_volumes", False))
                self.action_done.emit({"action": "docker_prune", **res})
            elif self.action == "delete_batch":
                paths: List[str] = self.kwargs.get("paths", [])
                freed = 0
                ok_cnt = 0
                fail_cnt = 0
                last_err = ""
                for p in paths:
                    if self.isInterruptionRequested():
                        break
                    r = DevVirtualizationCleaner.delete_target(p, use_recycle_bin=True)
                    if r.get("success"):
                        ok_cnt += 1
                        freed += r.get("reclaimed_bytes", 0)
                    else:
                        fail_cnt += 1
                        last_err = r.get("error", "")
                self.action_done.emit({
                    "action": "delete_batch",
                    "success": ok_cnt > 0 or fail_cnt == 0,
                    "reclaimed_bytes": freed,
                    "ok_count": ok_cnt,
                    "fail_count": fail_cnt,
                    "error": last_err,
                })
        except Exception as e:
            if self.action == "scan_all":
                self.scan_all_done.emit({"vhdx": {"items": [], "total_bytes": 0}, "dev": [], "ai": [], "error": str(e)})
            else:
                self.action_done.emit({"action": self.action, "success": False, "error": str(e)})


class DevBloatWidget(QWidget):
    """Unified Cleanup Center tab for Docker/WSL2 VHDX, Dev Environments, and AI/ML Models."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._worker: Optional[DevBloatWorker] = None
        self._loaded_once: bool = False
        self._custom_root: Optional[str] = None

        self._vhdx_data: Dict[str, Any] = {"items": [], "total_bytes": 0}
        self._dev_items: List[Dict[str, Any]] = []
        self._ai_items: List[Dict[str, Any]] = []

        self._init_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.rescan_all()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(12)

        # 1. Header Card
        header_card = QFrame()
        header_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 10px;")
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(10, 8, 10, 8)

        title_box = QVBoxLayout()
        title_lbl = QLabel("🐳 Deep Developer, Virtualization & AI/ML Bloat Cleaner")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        desc_lbl = QLabel(
            "Compact Docker/WSL2 ext4.vhdx disks, prune stale node_modules/.venv/target builds, and remove unused HuggingFace/Ollama models."
        )
        desc_lbl.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        desc_lbl.setWordWrap(True)
        title_box.addWidget(title_lbl)
        title_box.addWidget(desc_lbl)
        h_layout.addLayout(title_box, 1)

        admin_ok = is_admin()
        admin_badge = QLabel("🛡️ Admin (VHDX Compact Ready)" if admin_ok else "⚠️ Standard User (Run as Admin for VHDX Compact)")
        admin_badge.setStyleSheet(
            f"font-size: 11px; font-weight: 600; padding: 4px 10px; border-radius: 6px; "
            f"color: {'#4ade80' if admin_ok else '#fbbf24'}; "
            f"background-color: {'#143322' if admin_ok else '#382b14'};"
        )
        h_layout.addWidget(admin_badge)

        self.rescan_btn = QPushButton("🔄 Scan Dev & AI Bloat")
        self.rescan_btn.setStyleSheet(
            "background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 6px 14px; font-weight: bold; font-size: 12px;"
        )
        self.rescan_btn.setCursor(Qt.PointingHandCursor)
        self.rescan_btn.clicked.connect(self.rescan_all)
        h_layout.addWidget(self.rescan_btn)

        main_layout.addWidget(header_card)

        # 2. KPI Summary Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_total = self._make_kpi("TOTAL DEV & AI BLOAT", "--", "#60cdff")
        self.kpi_vhdx = self._make_kpi("DOCKER & WSL2 VHDX", "--", "#38bdf8")
        self.kpi_dev = self._make_kpi("DEV ENVIRONMENTS", "--", "#fbbf24")
        self.kpi_ai = self._make_kpi("AI / ML MODELS", "--", "#a78bfa")
        kpi_row.addWidget(self.kpi_total)
        kpi_row.addWidget(self.kpi_vhdx)
        kpi_row.addWidget(self.kpi_dev)
        kpi_row.addWidget(self.kpi_ai)
        main_layout.addLayout(kpi_row)

        # Progress bar & status
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(4)
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 0)
        self.pbar.hide()
        main_layout.addWidget(self.pbar)

        self.status_lbl = QLabel("Ready to inspect Docker/WSL2 virtual disks, dev projects, and AI model caches.")
        self.status_lbl.setStyleSheet("font-size: 11px; color: #8e8ea6;")
        main_layout.addWidget(self.status_lbl)

        # 3. Sub-Tabs
        self.sub_tabs = QTabWidget()
        self.sub_tabs.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #282838; background-color: #161620; border-radius: 6px; }
            QTabBar::tab { background: #181822; color: #a0a0b0; padding: 7px 14px; font-weight: 600; font-size: 11px; border: 1px solid #262634; border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 4px; }
            QTabBar::tab:selected { background: #222232; color: #60cdff; border-bottom: 2px solid #0078d4; }
        """)

        self.sub_tabs.addTab(self._build_vhdx_tab(), "🐳 Docker & WSL2 (.vhdx)")
        self.sub_tabs.addTab(self._build_dev_tab(), "💻 Dev Environments & Caches")
        self.sub_tabs.addTab(self._build_ai_tab(), "🤖 AI/ML Models (HF / Ollama / PyTorch)")

        main_layout.addWidget(self.sub_tabs, 1)

    def _make_kpi(self, title: str, value: str, color: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("background-color: #1a1a26; border: 1px solid #28283a; border-radius: 8px; padding: 10px;")
        l = QVBoxLayout(card)
        l.setContentsMargins(10, 8, 10, 8)
        l.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("font-size: 10px; font-weight: bold; color: #8e8ea6; letter-spacing: 0.5px;")
        l.addWidget(t)
        v = QLabel(value)
        v.setObjectName("kpi_val")
        v.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {color};")
        l.addWidget(v)
        return card

    def _set_kpi(self, card: QFrame, value: str) -> None:
        lbl = card.findChild(QLabel, "kpi_val")
        if lbl:
            lbl.setText(value)

    # ------------------------------------------------------------------
    # Sub-Tab 1: Docker & WSL2 VHDX
    # ------------------------------------------------------------------
    def _build_vhdx_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        self.docker_prune_btn = QPushButton("🐳 Docker System Prune")
        self.docker_prune_btn.setProperty("class", "secondary-btn")
        self.docker_prune_btn.setCursor(Qt.PointingHandCursor)
        self.docker_prune_btn.setToolTip("Run `docker system prune -f` to clear unused containers, networks, and dangling images")
        self.docker_prune_btn.clicked.connect(self._run_docker_prune)
        bar.addWidget(self.docker_prune_btn)

        self.compact_vhdx_btn = QPushButton("⚡ Shutdown WSL & Compact Selected .vhdx")
        self.compact_vhdx_btn.setProperty("class", "primary-btn")
        self.compact_vhdx_btn.setCursor(Qt.PointingHandCursor)
        self.compact_vhdx_btn.setToolTip("Runs `wsl --shutdown` and compacts sparse blocks in the selected .vhdx file")
        self.compact_vhdx_btn.clicked.connect(self._compact_selected_vhdx)
        bar.addWidget(self.compact_vhdx_btn)

        open_btn = QPushButton("📂 Open Location")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda: self._reveal_selected_from_table(self.vhdx_table, 4))
        bar.addWidget(open_btn)
        bar.addStretch()
        layout.addLayout(bar)

        self.vhdx_table = QTableWidget(0, 5)
        self.vhdx_table.setMinimumHeight(260)
        self.vhdx_table.setHorizontalHeaderLabels(["Virtual Disk / Distro", "On-Disk Size", "Virtual Size", "Age", "Full Path"])
        self.vhdx_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.vhdx_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.vhdx_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.vhdx_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.vhdx_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.vhdx_table.setWordWrap(True)
        self.vhdx_table.setTextElideMode(Qt.ElideNone)
        self.vhdx_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.vhdx_table.setSortingEnabled(True)
        layout.addWidget(self.vhdx_table, 1)
        return w

    # ------------------------------------------------------------------
    # Sub-Tab 2: Dev Environments & Package Stores
    # ------------------------------------------------------------------
    def _build_dev_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        self.dev_search = QLineEdit()
        self.dev_search.setPlaceholderText("🔍 Filter projects or paths...")
        self.dev_search.setClearButtonEnabled(True)
        self.dev_search.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        self.dev_search.textChanged.connect(self._populate_dev_table)
        bar.addWidget(self.dev_search, 2)

        self.dev_cat_combo = QComboBox()
        self.dev_cat_combo.addItem("All Types", "ALL")
        self.dev_cat_combo.addItem("Node.js (node_modules)", "Node.js")
        self.dev_cat_combo.addItem("Python VirtualEnv", "Python")
        self.dev_cat_combo.addItem("Rust / .NET / Gradle", "Build")
        self.dev_cat_combo.addItem("Global Package Stores & Conda", "Global")
        self.dev_cat_combo.currentIndexChanged.connect(self._populate_dev_table)
        bar.addWidget(self.dev_cat_combo)

        pick_root_btn = QPushButton("📁 Scan Custom Folder...")
        pick_root_btn.setProperty("class", "secondary-btn")
        pick_root_btn.setCursor(Qt.PointingHandCursor)
        pick_root_btn.clicked.connect(self._pick_custom_dev_root)
        bar.addWidget(pick_root_btn)

        sel_old_btn = QPushButton("☑️ Select >30d")
        sel_old_btn.setProperty("class", "secondary-btn")
        sel_old_btn.setCursor(Qt.PointingHandCursor)
        sel_old_btn.clicked.connect(self._select_old_dev_items)
        bar.addWidget(sel_old_btn)

        open_btn = QPushButton("📂 Open")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda: self._reveal_selected_from_table(self.dev_table, 5))
        bar.addWidget(open_btn)

        del_btn = QPushButton("🗑️ Recycle Checked")
        del_btn.setProperty("class", "danger-btn")
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.clicked.connect(lambda: self._recycle_checked(self.dev_table, 5))
        bar.addWidget(del_btn)
        layout.addLayout(bar)

        self.dev_table = QTableWidget(0, 6)
        self.dev_table.setMinimumHeight(320)
        self.dev_table.setHorizontalHeaderLabels(["Select", "Project / Store", "Type", "Size", "Age", "Full Path"])
        self.dev_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.dev_table.setColumnWidth(0, 55)
        self.dev_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.dev_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.dev_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.dev_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.dev_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.dev_table.setWordWrap(True)
        self.dev_table.setTextElideMode(Qt.ElideNone)
        self.dev_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.dev_table.setSortingEnabled(True)
        layout.addWidget(self.dev_table, 1)
        return w

    # ------------------------------------------------------------------
    # Sub-Tab 3: AI/ML Model Caches
    # ------------------------------------------------------------------
    def _build_ai_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        self.ai_search = QLineEdit()
        self.ai_search.setPlaceholderText("🔍 Filter AI models (e.g., llama, safetensors, whisper)...")
        self.ai_search.setClearButtonEnabled(True)
        self.ai_search.setStyleSheet("background-color: #121217; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        self.ai_search.textChanged.connect(self._populate_ai_table)
        bar.addWidget(self.ai_search, 2)

        self.ai_fw_combo = QComboBox()
        self.ai_fw_combo.addItem("All Frameworks", "ALL")
        self.ai_fw_combo.addItem("HuggingFace", "HuggingFace")
        self.ai_fw_combo.addItem("Ollama", "Ollama")
        self.ai_fw_combo.addItem("PyTorch", "PyTorch")
        self.ai_fw_combo.addItem("LM Studio / Whisper / pip", "OTHER")
        self.ai_fw_combo.currentIndexChanged.connect(self._populate_ai_table)
        bar.addWidget(self.ai_fw_combo)

        open_btn = QPushButton("📂 Open")
        open_btn.setProperty("class", "secondary-btn")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda: self._reveal_selected_from_table(self.ai_table, 5))
        bar.addWidget(open_btn)

        del_btn = QPushButton("🗑️ Recycle Checked Models")
        del_btn.setProperty("class", "danger-btn")
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.clicked.connect(lambda: self._recycle_checked(self.ai_table, 5))
        bar.addWidget(del_btn)
        layout.addLayout(bar)

        self.ai_table = QTableWidget(0, 6)
        self.ai_table.setMinimumHeight(320)
        self.ai_table.setHorizontalHeaderLabels(["Select", "Model / Cache Name", "Framework", "Size", "Age", "Full Path"])
        self.ai_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.ai_table.setColumnWidth(0, 55)
        self.ai_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.ai_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.ai_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.ai_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.ai_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.ai_table.setWordWrap(True)
        self.ai_table.setTextElideMode(Qt.ElideNone)
        self.ai_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.ai_table.setSortingEnabled(True)
        layout.addWidget(self.ai_table, 1)
        return w

    # ------------------------------------------------------------------
    # Worker Dispatch & Handlers
    # ------------------------------------------------------------------
    def rescan_all(self):
        if self._worker and self._worker.isRunning():
            return
        self.pbar.show()
        self.rescan_btn.setEnabled(False)
        self.status_lbl.setText("Scanning Docker/WSL2 virtual disks, developer projects, and AI/ML model caches...")
        self._worker = DevBloatWorker("scan_all", custom_root=self._custom_root)
        self._worker.scan_all_done.connect(self._on_scan_all_done)
        start_worker(self._worker)

    def _on_scan_all_done(self, payload: dict):
        self.pbar.hide()
        self.rescan_btn.setEnabled(True)

        self._vhdx_data = payload.get("vhdx", {"items": [], "total_bytes": 0})
        self._dev_items = payload.get("dev", [])
        self._ai_items = payload.get("ai", [])

        vhdx_b = self._vhdx_data.get("total_bytes", 0)
        dev_b = sum(i.get("size_bytes", 0) for i in self._dev_items)
        ai_b = sum(i.get("size_bytes", 0) for i in self._ai_items)
        total_b = vhdx_b + dev_b + ai_b

        self._set_kpi(self.kpi_total, format_bytes(total_b))
        self._set_kpi(self.kpi_vhdx, format_bytes(vhdx_b))
        self._set_kpi(self.kpi_dev, format_bytes(dev_b))
        self._set_kpi(self.kpi_ai, format_bytes(ai_b))

        self._populate_vhdx_table()
        self._populate_dev_table()
        self._populate_ai_table()

        self.status_lbl.setText(
            f"Found {len(self._vhdx_data.get('items', []))} VHDX disks, "
            f"{len(self._dev_items)} dev bloat folders, and {len(self._ai_items)} AI/ML model caches."
        )

    def _populate_vhdx_table(self):
        items = self._vhdx_data.get("items", [])
        self.vhdx_table.setSortingEnabled(False)
        self.vhdx_table.setRowCount(len(items))
        for row, it in enumerate(items):
            name_item = QTableWidgetItem(wrap_text_smart(it.get("name", ""), 24))
            name_item.setToolTip(it.get("name", ""))
            self.vhdx_table.setItem(row, 0, name_item)

            sz_item = NumericSortItem(it.get("formatted_size", "0 B"), it.get("physical_bytes", 0))
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sz_item.setForeground(QColor("#38bdf8"))
            self.vhdx_table.setItem(row, 1, sz_item)

            log_item = NumericSortItem(it.get("formatted_logical", "0 B"), it.get("logical_bytes", 0))
            log_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.vhdx_table.setItem(row, 2, log_item)

            age = it.get("age_days", 0)
            age_item = NumericSortItem(f"{age}d", age)
            age_item.setTextAlignment(Qt.AlignCenter)
            self.vhdx_table.setItem(row, 3, age_item)

            raw_p = it.get("path", "")
            p_item = QTableWidgetItem(wrap_text_smart(raw_p, 28))
            p_item.setData(Qt.UserRole, raw_p)
            p_item.setToolTip(raw_p)
            self.vhdx_table.setItem(row, 4, p_item)

        self.vhdx_table.setSortingEnabled(True)
        self.vhdx_table.resizeRowsToContents()
        for r in range(self.vhdx_table.rowCount()):
            if self.vhdx_table.rowHeight(r) < 32:
                self.vhdx_table.setRowHeight(r, 32)

    def _populate_dev_table(self):
        q = self.dev_search.text().strip().lower()
        cat_filter = self.dev_cat_combo.currentData() or "ALL"

        filtered = []
        for it in self._dev_items:
            cat = it.get("category", "")
            if cat_filter == "Node.js" and "node.js" not in cat.lower():
                continue
            elif cat_filter == "Python" and "python" not in cat.lower():
                continue
            elif cat_filter == "Build" and not any(k in cat.lower() for k in ("rust", ".net", "gradle project", "frontend")):
                continue
            elif cat_filter == "Global" and not it.get("is_global_cache", False) and "conda" not in cat.lower():
                continue
            if q and q not in it.get("project_name", "").lower() and q not in it.get("path", "").lower() and q not in cat.lower():
                continue
            filtered.append(it)

        self.dev_table.setSortingEnabled(False)
        self.dev_table.setRowCount(len(filtered))
        for row, it in enumerate(filtered):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked)
            self.dev_table.setItem(row, 0, chk)

            n_item = QTableWidgetItem(wrap_text_smart(it.get("project_name", ""), 22))
            self.dev_table.setItem(row, 1, n_item)

            t_item = QTableWidgetItem(wrap_text_smart(it.get("category", ""), 20))
            t_item.setForeground(QColor("#fbbf24"))
            self.dev_table.setItem(row, 2, t_item)

            sz = it.get("size_bytes", 0)
            sz_item = NumericSortItem(it.get("formatted_size", "0 B"), sz)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.dev_table.setItem(row, 3, sz_item)

            age = it.get("age_days", 0)
            age_item = NumericSortItem(f"{age}d", age)
            age_item.setTextAlignment(Qt.AlignCenter)
            self.dev_table.setItem(row, 4, age_item)

            raw_p = it.get("path", "")
            p_item = QTableWidgetItem(wrap_text_smart(raw_p, 28))
            p_item.setData(Qt.UserRole, raw_p)
            p_item.setToolTip(raw_p)
            self.dev_table.setItem(row, 5, p_item)

        self.dev_table.setSortingEnabled(True)
        self.dev_table.resizeRowsToContents()
        for r in range(self.dev_table.rowCount()):
            if self.dev_table.rowHeight(r) < 32:
                self.dev_table.setRowHeight(r, 32)

    def _populate_ai_table(self):
        q = self.ai_search.text().strip().lower()
        fw_filter = self.ai_fw_combo.currentData() or "ALL"

        filtered = []
        for it in self._ai_items:
            fw = it.get("framework", "")
            if fw_filter == "OTHER" and fw in ("HuggingFace", "Ollama", "PyTorch"):
                continue
            elif fw_filter not in ("ALL", "OTHER") and fw != fw_filter:
                continue
            if q and q not in it.get("model_name", "").lower() and q not in it.get("path", "").lower() and q not in fw.lower():
                continue
            filtered.append(it)

        self.ai_table.setSortingEnabled(False)
        self.ai_table.setRowCount(len(filtered))
        for row, it in enumerate(filtered):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked)
            self.ai_table.setItem(row, 0, chk)

            m_item = QTableWidgetItem(wrap_text_smart(it.get("model_name", ""), 24))
            self.ai_table.setItem(row, 1, m_item)

            fw_item = QTableWidgetItem(it.get("framework", ""))
            fw_item.setForeground(QColor("#a78bfa"))
            self.ai_table.setItem(row, 2, fw_item)

            sz = it.get("size_bytes", 0)
            sz_item = NumericSortItem(it.get("formatted_size", "0 B"), sz)
            sz_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.ai_table.setItem(row, 3, sz_item)

            age = it.get("age_days", 0)
            age_item = NumericSortItem(f"{age}d", age)
            age_item.setTextAlignment(Qt.AlignCenter)
            self.ai_table.setItem(row, 4, age_item)

            raw_p = it.get("path", "")
            p_item = QTableWidgetItem(wrap_text_smart(raw_p, 28))
            p_item.setData(Qt.UserRole, raw_p)
            p_item.setToolTip(raw_p)
            self.ai_table.setItem(row, 5, p_item)

        self.ai_table.setSortingEnabled(True)
        self.ai_table.resizeRowsToContents()
        for r in range(self.ai_table.rowCount()):
            if self.ai_table.rowHeight(r) < 32:
                self.ai_table.setRowHeight(r, 32)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _pick_custom_dev_root(self):
        chosen = QFileDialog.getExistingDirectory(self, "Select Developer Projects Folder to Scan")
        if chosen:
            self._custom_root = chosen
            self.rescan_all()

    def _select_old_dev_items(self):
        for r in range(self.dev_table.rowCount()):
            age_item = self.dev_table.item(r, 4)
            chk = self.dev_table.item(r, 0)
            if age_item and chk:
                if getattr(age_item, "sort_key", 0) >= 30:
                    chk.setCheckState(Qt.Checked)

    def _reveal_selected_from_table(self, table: QTableWidget, path_col: int):
        row = table.currentRow()
        if row < 0:
            QMessageBox.information(self, "No Row Selected", "Please select a row first.")
            return
        p_item = table.item(row, path_col)
        path = (p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")) if p_item else ""
        if path and os.path.exists(path):
            clean = os.path.normpath(path)
            if os.path.isfile(clean):
                subprocess.Popen(f'explorer.exe /select,"{clean}"')
            else:
                subprocess.Popen(f'explorer.exe "{clean}"')

    def _run_docker_prune(self):
        if self._worker and self._worker.isRunning():
            return
        ans = QMessageBox.question(
            self,
            "Docker System Prune",
            "Run `docker system prune -f` to remove stopped containers, unused networks, and dangling build cache?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText("Running `docker system prune -f`...")
        self._worker = DevBloatWorker("docker_prune")
        self._worker.action_done.connect(self._on_action_done)
        start_worker(self._worker)

    def _compact_selected_vhdx(self):
        if self._worker and self._worker.isRunning():
            return
        row = self.vhdx_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Select Virtual Disk", "Please select a .vhdx row in the table to compact.")
            return
        p_item = self.vhdx_table.item(row, 4)
        vhdx_path = p_item.data(Qt.UserRole) if p_item else ""
        if not vhdx_path:
            return
        ans = QMessageBox.question(
            self,
            "Shutdown WSL & Compact VHDX",
            f"This will run `wsl --shutdown` (closing active WSL/Docker sessions) and compact sparse space in:\n\n{vhdx_path}\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText(f"Shrinking {os.path.basename(vhdx_path)} (this may take 1–3 minutes)...")
        self._worker = DevBloatWorker("compact_vhdx", path=vhdx_path)
        self._worker.action_done.connect(self._on_action_done)
        start_worker(self._worker)

    def _recycle_checked(self, table: QTableWidget, path_col: int):
        if self._worker and self._worker.isRunning():
            return
        paths: List[str] = []
        for r in range(table.rowCount()):
            chk = table.item(r, 0)
            if chk and chk.checkState() == Qt.Checked:
                p_item = table.item(r, path_col)
                if p_item:
                    raw = p_item.data(Qt.UserRole) or p_item.toolTip() or p_item.text().replace("\u200b", "")
                    if raw:
                        paths.append(raw)
        if not paths:
            QMessageBox.information(self, "No Items Checked", "Please check one or more items to move to the Windows Recycle Bin.")
            return
        ans = QMessageBox.question(
            self,
            "Confirm Recycle Bin Cleanup",
            f"Move {len(paths)} selected developer/model item(s) to the Windows Recycle Bin?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self.pbar.show()
        self.status_lbl.setText(f"Moving {len(paths)} selected item(s) to Recycle Bin...")
        self._worker = DevBloatWorker("delete_batch", paths=paths)
        self._worker.action_done.connect(self._on_action_done)
        start_worker(self._worker)

    def _on_action_done(self, res: dict):
        self.pbar.hide()
        action = res.get("action")
        if action == "compact_vhdx":
            if res.get("success"):
                QMessageBox.information(
                    self,
                    "VHDX Compaction Complete",
                    f"Method: {res.get('method')}\n"
                    f"Before: {format_bytes(res.get('before_bytes', 0))}\n"
                    f"After: {format_bytes(res.get('after_bytes', 0))}\n"
                    f"Reclaimed: {res.get('formatted_reclaimed', '0 B')}",
                )
            else:
                QMessageBox.warning(self, "VHDX Compaction Failed", res.get("error", "Unknown error"))
        elif action == "docker_prune":
            if res.get("success"):
                QMessageBox.information(self, "Docker Prune Complete", res.get("output") or "Docker system prune completed.")
            else:
                QMessageBox.warning(self, "Docker Prune Error", res.get("error", "Failed to run docker prune."))
        elif action == "delete_batch":
            freed = format_bytes(res.get("reclaimed_bytes", 0))
            QMessageBox.information(
                self,
                "Cleanup Complete",
                f"Moved {res.get('ok_count', 0)} item(s) to Windows Recycle Bin ({freed} reclaimed).\n"
                f"Skipped/Failed: {res.get('fail_count', 0)}",
            )
        self.rescan_all()
