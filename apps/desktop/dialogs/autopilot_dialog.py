"""
Auto-Pilot Scheduled Maintenance Dialog
Provides visual configuration for autonomous background disk maintenance,
allowing users to adjust low-disk warning thresholds, routine schedules, and monitor lifetime savings.
"""

from __future__ import annotations

import os
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QCheckBox, QSpinBox, QMessageBox, QProgressBar
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont

from services.autopilot_service import AutoPilotService
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import enable_dark_title_bar
from apps.desktop.qt_utils import start_worker


class AutoPilotWorker(QThread):
    finished_signal = Signal(dict)

    def run(self):
        try:
            res = AutoPilotService.check_and_run_autopilot(force=True)
            self.finished_signal.emit(res)
        except Exception as e:
            self.finished_signal.emit({"formatted_reclaimed": "0 B", "reason": f"Error: {e}"})


class AutoPilotDialog(QDialog):
    """Configuration modal for Auto-Pilot autonomous maintenance."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Auto-Pilot Scheduled Maintenance")
        self.resize(520, 480)
        self.setStyleSheet("background-color: #1c1c28; color: #ffffff;")
        enable_dark_title_bar(self)

        self.worker: Optional[AutoPilotWorker] = None
        self.config = AutoPilotService.load_config()
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Header
        h_box = QHBoxLayout()
        icon_lbl = QLabel("⚡")
        icon_lbl.setStyleSheet("font-size: 28px;")
        h_box.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_lbl = QLabel("Auto-Pilot Autonomous Maintenance")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        title_box.addWidget(title_lbl)

        sub_lbl = QLabel("Guards disk headroom and automatically sweeps low-risk caches in the background.")
        sub_lbl.setStyleSheet("font-size: 11px; color: #a2a2b4;")
        sub_lbl.setWordWrap(True)
        title_box.addWidget(sub_lbl)
        h_box.addLayout(title_box)
        layout.addLayout(h_box)

        # Stats Card
        stats_card = QFrame()
        stats_card.setStyleSheet("background-color: #161622; border: 1px solid #2e2e42; border-radius: 8px; padding: 12px;")
        sc_layout = QVBoxLayout(stats_card)
        sc_layout.setSpacing(8)

        sc_title = QLabel("LIFETIME AUTONOMOUS SAVINGS")
        sc_title.setStyleSheet("font-size: 10px; font-weight: bold; color: #8a8a9e; letter-spacing: 0.5px;")
        sc_layout.addWidget(sc_title)

        tot_bytes = self.config.get("total_lifetime_reclaimed_bytes", 0)
        clean_count = self.config.get("clean_count", 0)
        last_clean = self.config.get("last_clean_timestamp", "Never")
        if last_clean and last_clean != "Never":
            try:
                from datetime import datetime
                last_clean = datetime.fromisoformat(last_clean).strftime("%b %d, %Y at %I:%M %p")
            except Exception:
                pass

        val_row = QHBoxLayout()
        tot_lbl = QLabel(format_bytes(tot_bytes))
        tot_lbl.setStyleSheet("font-size: 24px; font-weight: bold; color: #4cc2ff;")
        val_row.addWidget(tot_lbl)
        val_row.addStretch()

        runs_lbl = QLabel(f"<b>{clean_count}</b> maintenance cycles")
        runs_lbl.setStyleSheet("font-size: 12px; color: #e4e4eb;")
        val_row.addWidget(runs_lbl)
        sc_layout.addLayout(val_row)

        last_lbl = QLabel(f"Last executed: {last_clean}")
        last_lbl.setStyleSheet("font-size: 11px; color: #8e8ea6;")
        sc_layout.addWidget(last_lbl)
        layout.addWidget(stats_card)

        # Settings Form
        settings_card = QFrame()
        settings_card.setStyleSheet("background-color: #161622; border: 1px solid #2e2e42; border-radius: 8px; padding: 14px;")
        st_layout = QVBoxLayout(settings_card)
        st_layout.setSpacing(12)

        self.enable_chk = QCheckBox("Enable Autonomous Background Maintenance")
        self.enable_chk.setChecked(self.config.get("enabled", True))
        self.enable_chk.setStyleSheet("font-size: 13px; font-weight: 600; color: #ffffff;")
        st_layout.addWidget(self.enable_chk)

        # Low Space Threshold
        t_row = QHBoxLayout()
        t_lbl = QLabel("Low Space Trigger Threshold:")
        t_lbl.setStyleSheet("font-size: 12px; color: #d0d0e0;")
        t_row.addWidget(t_lbl)

        self.thresh_spin = QSpinBox()
        self.thresh_spin.setRange(2, 100)
        self.thresh_spin.setValue(self.config.get("low_space_threshold_gb", 10))
        self.thresh_spin.setSuffix(" GB")
        self.thresh_spin.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 4px; padding: 4px 8px;")
        t_row.addWidget(self.thresh_spin)
        t_row.addStretch()
        st_layout.addLayout(t_row)

        self.weekly_chk = QCheckBox("Run routine silent weekly maintenance sweep")
        self.weekly_chk.setChecked(self.config.get("weekly_schedule", True))
        self.weekly_chk.setStyleSheet("font-size: 12px; color: #d0d0e0;")
        st_layout.addWidget(self.weekly_chk)

        self.notify_chk = QCheckBox("Display Windows desktop notification when space is reclaimed")
        self.notify_chk.setChecked(self.config.get("notify_user_on_clean", True))
        self.notify_chk.setStyleSheet("font-size: 12px; color: #d0d0e0;")
        st_layout.addWidget(self.notify_chk)

        layout.addWidget(settings_card)

        # Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.run_now_btn = QPushButton("⚡ Run Maintenance Sweep Now")
        self.run_now_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; font-weight: bold; padding: 8px 16px; border-radius: 6px; border: 1px solid #1084d8;")
        self.run_now_btn.setCursor(Qt.PointingHandCursor)
        self.run_now_btn.clicked.connect(self._run_maintenance_now)
        btn_row.addWidget(self.run_now_btn)

        btn_row.addStretch()

        save_btn = QPushButton("Save Settings")
        save_btn.setStyleSheet("background-color: #252536; color: #ffffff; font-weight: 600; padding: 8px 16px; border-radius: 6px; border: 1px solid #3c3c52;")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self._save_and_close)
        btn_row.addWidget(save_btn)

        layout.addLayout(btn_row)

    def _save_and_close(self):
        self.config["enabled"] = self.enable_chk.isChecked()
        self.config["low_space_threshold_gb"] = self.thresh_spin.value()
        self.config["weekly_schedule"] = self.weekly_chk.isChecked()
        self.config["notify_user_on_clean"] = self.notify_chk.isChecked()
        AutoPilotService.save_config(self.config)
        self.accept()

    def _run_maintenance_now(self):
        if self.worker and self.worker.isRunning():
            return
        self.run_now_btn.setEnabled(False)
        self.run_now_btn.setText("Sweeping Caches...")
        self.worker = AutoPilotWorker()
        self.worker.finished_signal.connect(self._on_worker_finished)
        start_worker(self.worker)

    def _on_worker_finished(self, res: dict):
        self.run_now_btn.setEnabled(True)
        self.run_now_btn.setText("⚡ Run Maintenance Sweep Now")
        reclaimed_str = res.get("formatted_reclaimed", "0 B")
        QMessageBox.information(
            self,
            "Auto-Pilot Complete",
            f"Autonomous maintenance completed successfully!\n\nReclaimed: {reclaimed_str}\nTrigger: {res.get('reason', 'Manual')}",
        )
        self._save_and_close()
