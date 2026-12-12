"""
Windows Update & WinSxS Component Store UI Component
Visual interface for analyzing and reclaiming gigabytes of superseded Windows updates,
service pack backups, and delivery optimization payloads via Microsoft DISM.
"""

from __future__ import annotations

import os
from typing import Optional, Dict, Any

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QProgressBar, QTextEdit, QMessageBox, QGridLayout
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont

from engines.cleanup.winsxs_cleaner import WinSxSCleaner, is_admin
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.qt_utils import start_worker


class WinSxSScanWorker(QThread):
    finished_signal = Signal(dict)

    def run(self):
        try:
            res = WinSxSCleaner.analyze_component_store()
            self.finished_signal.emit(res)
        except Exception as e:
            self.finished_signal.emit({"success": False, "error": str(e)})


class WinSxSCleanWorker(QThread):
    progress_signal = Signal(int, str)
    finished_signal = Signal(dict)

    def __init__(self, reset_base: bool = True):
        super().__init__()
        self.reset_base = reset_base

    def run(self):
        try:
            res = WinSxSCleaner.clean_winsxs_component_store(
                reset_base=self.reset_base,
                progress_callback=lambda pct, msg: self.progress_signal.emit(pct, msg),
            )
            self.finished_signal.emit(res)
        except Exception as e:
            self.finished_signal.emit({"success": False, "error": str(e)})


class WinSxSWidget(QWidget):
    """Component for Windows Update & WinSxS Component Store analysis and cleanup."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scan_worker: Optional[WinSxSScanWorker] = None
        self.clean_worker: Optional[WinSxSCleanWorker] = None
        self._loaded_once: bool = False
        self._init_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded_once:
            self._loaded_once = True
            self.refresh_metrics()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        # Header with Admin Badge
        hdr_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("🪟 Windows Update & WinSxS Component Cleaner")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        title_box.addWidget(title_lbl)

        sub_lbl = QLabel(
            "Reclaims 5 to 15+ GB of superseded OS updates, service pack backups, and delivery payloads via Microsoft DISM."
        )
        sub_lbl.setStyleSheet("font-size: 11px; color: #a2a2b4;")
        title_box.addWidget(sub_lbl)
        hdr_row.addLayout(title_box)
        hdr_row.addStretch()

        self.admin_badge = QLabel()
        if is_admin():
            self.admin_badge.setText("🛡️ Administrator (DISM Enabled)")
            self.admin_badge.setStyleSheet(
                "background-color: #143322; color: #00e676; border: 1px solid #1e4a30; border-radius: 6px; padding: 4px 12px; font-size: 11px; font-weight: bold;"
            )
        else:
            self.admin_badge.setText("⚠️ Standard User (Run as Admin for DISM)")
            self.admin_badge.setStyleSheet(
                "background-color: #3b2818; color: #ffaa00; border: 1px solid #553c20; border-radius: 6px; padding: 4px 12px; font-size: 11px; font-weight: bold;"
            )
        hdr_row.addWidget(self.admin_badge)
        layout.addLayout(hdr_row)

        # KPI Metric Cards
        grid = QGridLayout()
        grid.setSpacing(12)

        # Card 1: SoftwareDistribution
        self.sd_card = self._create_metric_card("WINDOWS UPDATE DOWNLOAD CACHE", "Calculating...", "Installer packages in SoftwareDistribution\\Download")
        grid.addWidget(self.sd_card, 0, 0)

        # Card 2: Delivery Optimization
        self.do_card = self._create_metric_card("DELIVERY OPTIMIZATION CACHE", "Calculating...", "P2P and background update download cache")
        grid.addWidget(self.do_card, 0, 1)

        # Card 3: WinSxS Store Status
        self.winsxs_card = self._create_metric_card("WINSXS COMPONENT STORE", "Requires Analysis", "Superseded components in C:\\Windows\\WinSxS")
        grid.addWidget(self.winsxs_card, 0, 2)

        layout.addLayout(grid)

        # Progress Bar
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(8)
        self.pbar.setRange(0, 100)
        self.pbar.setValue(0)
        self.pbar.setTextVisible(False)
        self.pbar.setStyleSheet("QProgressBar { background-color: #161622; border-radius: 4px; border: 1px solid #2a2a3e; } QProgressBar::chunk { background-color: #0078d4; border-radius: 4px; }")
        layout.addWidget(self.pbar)

        # Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.scan_btn = QPushButton("🔍 Analyze Component Store (DISM)")
        self.scan_btn.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 8px 16px; font-weight: 600; font-size: 12px;")
        self.scan_btn.setCursor(Qt.PointingHandCursor)
        self.scan_btn.clicked.connect(self.run_analysis)
        btn_row.addWidget(self.scan_btn)

        self.clean_cache_btn = QPushButton("⚡ Clean Download Caches")
        self.clean_cache_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 8px 18px; font-weight: bold; font-size: 12px;")
        self.clean_cache_btn.setCursor(Qt.PointingHandCursor)
        self.clean_cache_btn.clicked.connect(self._clean_download_caches)
        btn_row.addWidget(self.clean_cache_btn)

        self.dism_clean_btn = QPushButton("🚀 Deep WinSxS Component Reset (/ResetBase)")
        self.dism_clean_btn.setStyleSheet("background-color: #2e1e3b; color: #d699ff; border: 1px solid #5a3577; border-radius: 6px; padding: 8px 18px; font-weight: bold; font-size: 12px;")
        self.dism_clean_btn.setCursor(Qt.PointingHandCursor)
        self.dism_clean_btn.clicked.connect(self._run_dism_cleanup)
        btn_row.addWidget(self.dism_clean_btn)

        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Output / Status Console
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setStyleSheet("background-color: #121218; color: #8a8a9e; font-family: monospace; font-size: 11px; border: 1px solid #282838; border-radius: 6px; padding: 8px;")
        self.console.setMaximumHeight(140)
        self.console.setPlaceholderText("DISM and cleaner execution logs will appear here...")
        layout.addWidget(self.console)

    def _create_metric_card(self, title: str, value: str, subtitle: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 12px;")
        c_layout = QVBoxLayout(card)
        c_layout.setSpacing(4)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #8e8ea6; letter-spacing: 0.5px;")
        c_layout.addWidget(t_lbl)

        v_lbl = QLabel(value)
        v_lbl.setObjectName("card_val")
        v_lbl.setStyleSheet("font-size: 20px; font-weight: bold; color: #4cc2ff; margin: 2px 0;")
        c_layout.addWidget(v_lbl)

        s_lbl = QLabel(subtitle)
        s_lbl.setStyleSheet("font-size: 10px; color: #767688;")
        c_layout.addWidget(s_lbl)
        return card

    def refresh_metrics(self):
        """Quick non-blocking scan of SoftwareDistribution and DeliveryOptimization sizes."""
        metrics = WinSxSCleaner.get_download_cache_metrics()
        sd_size = metrics["software_distribution_size"]
        do_size = metrics["delivery_optimization_size"]

        self._set_card_val(self.sd_card, format_bytes(sd_size))
        self._set_card_val(self.do_card, format_bytes(do_size))

    def _set_card_val(self, card: QFrame, val: str):
        lbl = card.findChild(QLabel, "card_val")
        if lbl:
            lbl.setText(val)

    def run_analysis(self):
        if not is_admin():
            QMessageBox.warning(
                self,
                "Admin Privileges Required",
                "Executing Microsoft DISM Component Store analysis requires administrative privileges.\n\nPlease relaunch Windows Drive Space Manager as Administrator.",
            )
            return

        if self.scan_worker and self.scan_worker.isRunning():
            return
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Analyzing Component Store...")
        self.pbar.setRange(0, 0)
        self.console.append(">>> Starting DISM /Online /Cleanup-Image /AnalyzeComponentStore...")

        self.scan_worker = WinSxSScanWorker()
        self.scan_worker.finished_signal.connect(self._on_analysis_finished)
        start_worker(self.scan_worker)

    def _on_analysis_finished(self, res: dict):
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("🔍 Analyze Component Store (DISM)")
        self.pbar.setRange(0, 100)
        self.pbar.setValue(100)

        if res.get("success"):
            store_size = res.get("component_store_size_str", "Active")
            reclaimable = res.get("reclaimable_packages", 0)
            rec_text = "Cleanup Recommended" if res.get("cleanup_recommended") else "Healthy"
            self._set_card_val(self.winsxs_card, f"{store_size} ({rec_text})")
            self.console.append(f">>> Analysis Complete: Found {reclaimable} reclaimable update package backups.")
            self.console.append(res.get("raw_output", ""))
        else:
            self.console.append(f">>> Analysis Warning: {res.get('error', 'Execution completed with warnings')}")

    def _clean_download_caches(self):
        confirm = QMessageBox.question(
            self,
            "Clean Update Caches",
            "This will delete downloaded update installer files and delivery optimization temp files.\n\nActive Windows installations and installed updates will NOT be affected.\n\nProceed?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if confirm != QMessageBox.Yes:
            return

        res = WinSxSCleaner.clean_software_distribution()
        reclaimed_str = format_bytes(res["reclaimed_bytes"])
        self.console.append(f">>> Cleaned Windows Update Caches: Reclaimed {reclaimed_str} ({res['deleted_count']} files deleted).")
        QMessageBox.information(
            self,
            "Caches Cleaned",
            f"Successfully reclaimed {reclaimed_str} of disk space from Windows Update download caches!",
        )
        self.refresh_metrics()

    def _run_dism_cleanup(self):
        if not is_admin():
            QMessageBox.warning(
                self,
                "Admin Privileges Required",
                "Deep Component Store cleanup requires Administrator privileges.\nPlease restart Windows Drive Space Manager as Administrator.",
            )
            return

        confirm = QMessageBox.question(
            self,
            "Confirm Deep WinSxS Cleanup",
            "Deep Component Cleanup (/ResetBase) permanently removes all superseded versions of Windows update packages.\n\nNOTE: You will not be able to uninstall previous updates once reset.\n\nDo you want to proceed with deep cleanup?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        if self.clean_worker and self.clean_worker.isRunning():
            return
        self.dism_clean_btn.setEnabled(False)
        self.pbar.setValue(0)
        self.console.append(">>> Initiating DISM /Online /Cleanup-Image /StartComponentCleanup /ResetBase...")

        self.clean_worker = WinSxSCleanWorker(reset_base=True)
        self.clean_worker.progress_signal.connect(self._on_dism_progress)
        self.clean_worker.finished_signal.connect(self._on_dism_finished)
        start_worker(self.clean_worker)

    def _on_dism_progress(self, pct: int, msg: str):
        self.pbar.setValue(pct)
        self.console.append(f">>> {msg}")

    def _on_dism_finished(self, res: dict):
        self.dism_clean_btn.setEnabled(True)
        self.pbar.setValue(100)

        if res.get("success"):
            reclaimed_cache = format_bytes(res.get("reclaimed_cache_bytes", 0))
            self.console.append(">>> DISM Component Store Cleanup Completed Successfully!")
            QMessageBox.information(
                self,
                "WinSxS Cleanup Complete",
                f"Windows Component Store cleanup finished successfully!\n\nReclaimed update caches: {reclaimed_cache}\nAll superseded Windows components have been pruned.",
            )
        else:
            err = res.get("error", "Unknown error")
            self.console.append(f">>> Error during DISM cleanup: {err}")
            QMessageBox.warning(self, "Cleanup Notice", f"DISM execution reported:\n{err}")

        self.refresh_metrics()
