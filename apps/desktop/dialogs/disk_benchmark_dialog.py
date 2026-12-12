"""
Real-Time Disk Benchmark & IOPS Profiler Dialog
Measures Sequential Read/Write throughput and Random 4K IOPS using safe non-destructive test blocks.
"""

from __future__ import annotations

import os
from typing import Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QComboBox, QFrame, QGridLayout
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

from engines.drive_health.disk_benchmark import DiskBenchmarkEngine
from apps.desktop.themes.fluent import enable_dark_title_bar
from apps.desktop.qt_utils import start_worker


class BenchmarkWorker(QThread):
    progress_updated = Signal(str, int)
    benchmark_finished = Signal(dict)

    def __init__(self, target_dir: str, size_mb: int = 64):
        super().__init__()
        self.target_dir = target_dir
        self.size_mb = size_mb

    def run(self):
        try:
            res = DiskBenchmarkEngine.run_benchmark(
                self.target_dir,
                test_size_mb=self.size_mb,
                random_ops_count=500,
                progress_cb=lambda msg, pct: self.progress_updated.emit(msg, pct),
            )
            self.benchmark_finished.emit(res)
        except Exception as e:
            self.benchmark_finished.emit({"error": str(e)})


class DiskBenchmarkDialog(QDialog):
    """Interactive modal dialog for running real-time disk performance benchmarks."""

    def __init__(self, drive_letters: List[str], parent: Optional[QDialog] = None):
        super().__init__(parent)
        self.setWindowTitle("🚀 Real-Time Disk Performance Benchmark")
        self.resize(580, 480)
        self.setStyleSheet("background-color: #1a1a24; color: #ffffff;")
        enable_dark_title_bar(self)
        self.drive_letters = drive_letters or ["C:"]
        self._worker: Optional[BenchmarkWorker] = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header description
        title = QLabel("🚀 Real-Time Disk Performance & IOPS Profiler")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        desc = QLabel("Measures continuous sequential throughput and random 4K read/write latency using temporary test blocks.")
        desc.setStyleSheet("font-size: 11px; color: #a2a2b4;")
        layout.addWidget(title)
        layout.addWidget(desc)

        # Controls Card
        ctrl_card = QFrame()
        ctrl_card.setStyleSheet("background-color: #1a1a24; border: 1px solid #282838; border-radius: 8px; padding: 12px;")
        ctrl_layout = QHBoxLayout(ctrl_card)

        # Drive selector
        d_lbl = QLabel("Target Drive:")
        d_lbl.setStyleSheet("font-size: 12px; color: #e4e4eb;")
        ctrl_layout.addWidget(d_lbl)

        self.drive_combo = QComboBox()
        for d in self.drive_letters:
            self.drive_combo.addItem(f"💾 Drive {d}", d)
        self.drive_combo.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        ctrl_layout.addWidget(self.drive_combo)

        # Test Size selector
        s_lbl = QLabel("Test Size:")
        s_lbl.setStyleSheet("font-size: 12px; color: #e4e4eb; margin-left: 10px;")
        ctrl_layout.addWidget(s_lbl)

        self.size_combo = QComboBox()
        self.size_combo.addItem("32 MB (Quick)", 32)
        self.size_combo.addItem("64 MB (Balanced)", 64)
        self.size_combo.addItem("128 MB (Thorough)", 128)
        self.size_combo.setCurrentIndex(1)
        self.size_combo.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 5px 10px;")
        ctrl_layout.addWidget(self.size_combo)

        ctrl_layout.addStretch(1)

        self.start_btn = QPushButton("▶ Run Benchmark")
        self.start_btn.setStyleSheet("background-color: #0078d4; color: #ffffff; border: 1px solid #1084d8; border-radius: 6px; padding: 7px 18px; font-weight: bold; font-size: 12px;")
        self.start_btn.clicked.connect(self._start_benchmark)
        ctrl_layout.addWidget(self.start_btn)

        layout.addWidget(ctrl_card)

        # Progress bar & Status
        self.status_lbl = QLabel("Select drive and click Run Benchmark.")
        self.status_lbl.setStyleSheet("font-size: 11px; color: #8e8ea4; margin-top: 4px;")
        layout.addWidget(self.status_lbl)

        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(6)
        self.pbar.setValue(0)
        self.pbar.setTextVisible(False)
        self.pbar.setStyleSheet("QProgressBar { background-color: #14141c; border-radius: 3px; } QProgressBar::chunk { background-color: #0078d4; border-radius: 3px; }")
        layout.addWidget(self.pbar)

        # Metric Results Grid
        grid_card = QFrame()
        grid_card.setStyleSheet("background-color: #1a1a26; border: 1px solid #2a2a3c; border-radius: 8px; padding: 14px;")
        grid = QGridLayout(grid_card)
        grid.setSpacing(12)

        # 1. Seq Read
        self.seq_read_val = QLabel("-- MB/s")
        self.seq_read_val.setStyleSheet("font-size: 22px; font-weight: bold; color: #4cc2ff;")
        grid.addWidget(QLabel("📖 Sequential Read:"), 0, 0)
        grid.addWidget(self.seq_read_val, 0, 1)

        # 2. Seq Write
        self.seq_write_val = QLabel("-- MB/s")
        self.seq_write_val.setStyleSheet("font-size: 22px; font-weight: bold; color: #00d26a;")
        grid.addWidget(QLabel("✍️ Sequential Write:"), 0, 2)
        grid.addWidget(self.seq_write_val, 0, 3)

        # 3. Random 4K Read
        self.rand_read_val = QLabel("-- IOPS")
        self.rand_read_val.setStyleSheet("font-size: 18px; font-weight: bold; color: #ffaa00;")
        grid.addWidget(QLabel("⚡ Random 4K Read:"), 1, 0)
        grid.addWidget(self.rand_read_val, 1, 1)

        # 4. Random 4K Write
        self.rand_write_val = QLabel("-- IOPS")
        self.rand_write_val.setStyleSheet("font-size: 18px; font-weight: bold; color: #f87171;")
        grid.addWidget(QLabel("🎲 Random 4K Write:"), 1, 2)
        grid.addWidget(self.rand_write_val, 1, 3)

        layout.addWidget(grid_card)

        # Tier classification badge
        self.tier_badge = QLabel("Hardware Classification: Ready")
        self.tier_badge.setStyleSheet("font-size: 12px; font-weight: bold; color: #8e8ea4; background-color: #1a1a24; border: 1px solid #282838; border-radius: 6px; padding: 10px; text-align: center;")
        self.tier_badge.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.tier_badge)

        layout.addStretch(1)

        # Close button
        btn_box = QHBoxLayout()
        btn_box.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setStyleSheet("background-color: #232332; color: #ffffff; border: 1px solid #3c3c52; border-radius: 6px; padding: 6px 18px; font-size: 12px;")
        close_btn.clicked.connect(self.accept)
        btn_box.addWidget(close_btn)
        layout.addLayout(btn_box)

    def _start_benchmark(self):
        drive = self.drive_combo.currentData()
        target_dir = f"{drive}\\"
        size_mb = self.size_combo.currentData()

        # If root is read-only (standard user), fall back to temp on that drive or AppData
        if not os.access(target_dir, os.W_OK):
            target_dir = os.environ.get("TEMP", target_dir)

        self.start_btn.setEnabled(False)
        self.drive_combo.setEnabled(False)
        self.size_combo.setEnabled(False)
        self.pbar.setValue(0)
        self.status_lbl.setText("Initializing benchmark test file...")

        if self._worker and self._worker.isRunning():
            return
        self._worker = BenchmarkWorker(target_dir, size_mb)
        self._worker.progress_updated.connect(self._on_progress)
        self._worker.benchmark_finished.connect(self._on_finished)
        start_worker(self._worker)

    def _on_progress(self, msg: str, pct: int):
        self.status_lbl.setText(msg)
        self.pbar.setValue(pct)

    def _on_finished(self, res: dict):
        self.start_btn.setEnabled(True)
        self.drive_combo.setEnabled(True)
        self.size_combo.setEnabled(True)
        self.pbar.setValue(100)

        if "error" in res:
            self.status_lbl.setText(f"Benchmark error: {res['error']}")
            return

        self.status_lbl.setText(f"Benchmark completed successfully (Sample size: {res.get('test_size_mb')} MB).")
        self.seq_read_val.setText(f"{res.get('seq_read_mbs', 0.0):,.1f} MB/s")
        self.seq_write_val.setText(f"{res.get('seq_write_mbs', 0.0):,.1f} MB/s")
        self.rand_read_val.setText(f"{res.get('rand_read_4k_iops', 0):,} IOPS ({res.get('rand_read_4k_mbs', 0.0)} MB/s)")
        self.rand_write_val.setText(f"{res.get('rand_write_4k_iops', 0):,} IOPS ({res.get('rand_write_4k_mbs', 0.0)} MB/s)")

        tier = res.get("drive_tier", "Standard Storage Drive")
        self.tier_badge.setText(f"Hardware Classification: 🚀 {tier}")
        self.tier_badge.setStyleSheet("font-size: 12px; font-weight: bold; color: #60cdff; background-color: #19385c; border: 1px solid #1084d8; border-radius: 6px; padding: 10px; text-align: center;")
