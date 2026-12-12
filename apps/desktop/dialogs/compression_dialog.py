"""
In-Place NTFS / LZX Compression Dialog
Allows users to select an algorithm (LZX, XPRESS16K) and view live compression progress & savings.
"""

from __future__ import annotations

import os
from typing import Optional, Callable
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QProgressBar, QComboBox, QMessageBox, QFrame
)
from PySide6.QtCore import Qt, QThread, Signal
from apps.desktop.components.drive_card import format_bytes
from apps.desktop.themes.fluent import enable_dark_title_bar, wrap_text_smart
from apps.desktop.qt_utils import start_worker
from engines.compression.ntfs_compressor import NTFSCompressor


class CompressionWorker(QThread):
    finished_signal = Signal(dict)
    error_signal = Signal(str)

    def __init__(self, target_path: str, algorithm: str = "LZX", uncompress: bool = False):
        super().__init__()
        self.target_path = target_path
        self.algorithm = algorithm
        self.uncompress = uncompress

    def run(self):
        try:
            if self.uncompress:
                res = NTFSCompressor.uncompress_target(self.target_path)
            else:
                res = NTFSCompressor.compress_target(self.target_path, algorithm=self.algorithm)
            self.finished_signal.emit(res)
        except Exception as e:
            self.error_signal.emit(str(e))


class CompressionDialog(QDialog):
    """Interactive modal dialog for compressing or uncompressing any directory in-place."""

    def __init__(self, target_path: str, parent=None, on_completed: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        self.target_path = target_path
        self.on_completed = on_completed
        self.worker: Optional[CompressionWorker] = None

        self.setWindowTitle("Transparent NTFS Compression (CompactOS)")
        self.resize(560, 360)
        self.setStyleSheet("background-color: #1e1e24; color: #ffffff;")
        enable_dark_title_bar(self)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Header
        h_lbl = QLabel("<b>📦 In-Place Transparent NTFS Compression</b>")
        h_lbl.setStyleSheet("font-size: 15px; color: #60cdff;")
        layout.addWidget(h_lbl)

        sub_lbl = QLabel(
            "Compresses files on disk using Windows CompactOS algorithms. "
            "Files are <b>NEVER deleted or moved</b> — they remain 100% accessible to Windows and applications as usual."
        )
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet("color: #a0a0ab; font-size: 12px;")
        layout.addWidget(sub_lbl)

        # Target Path Card
        card = QFrame()
        card.setStyleSheet("background-color: #16161c; border: 1px solid #2a2a38; border-radius: 6px; padding: 8px;")
        c_layout = QVBoxLayout(card)
        c_layout.setSpacing(4)

        t_lbl = QLabel(f"<b>Target:</b> <span style='color: #ececf2;'>{os.path.basename(self.target_path)}</span>")
        p_lbl = QLabel(wrap_text_smart(self.target_path, 28))
        p_lbl.setStyleSheet("color: #60cdff; font-size: 11px;")
        p_lbl.setToolTip(self.target_path)
        p_lbl.setWordWrap(True)
        c_layout.addWidget(t_lbl)
        c_layout.addWidget(p_lbl)

        # Current status metrics
        self.status = NTFSCompressor.query_compression_status(self.target_path)
        log_sz = format_bytes(self.status["logical_size_bytes"])
        phy_sz = format_bytes(self.status["physical_size_bytes"])
        saved_pct = self.status["saved_pct"]
        ratio = self.status["compression_ratio"]

        stat_lbl = QLabel(f"<b>Logical Size:</b> {log_sz} • <b>Physical on Disk:</b> {phy_sz} • <b>Ratio:</b> {ratio} ({saved_pct}% saved)")
        stat_lbl.setStyleSheet("color: #d0d0dc; font-size: 11px;")
        c_layout.addWidget(stat_lbl)
        layout.addWidget(card)

        # Algorithm selection
        algo_row = QHBoxLayout()
        algo_row.addWidget(QLabel("<b>Compression Level:</b>"))
        self.algo_combo = QComboBox()
        self.algo_combo.addItem("LZX (Maximum Space Savings, 40-55% typical)", "LZX")
        self.algo_combo.addItem("XPRESS16K (Balanced Speed & Compression)", "XPRESS16K")
        self.algo_combo.addItem("XPRESS8K (Fastest)", "XPRESS8K")
        algo_row.addWidget(self.algo_combo, stretch=2)
        layout.addLayout(algo_row)

        # Progress bar
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(8)
        self.pbar.setStyleSheet("""
            QProgressBar {
                border: none;
                background-color: #2a2a38;
                border-radius: 4px;
            }
            QProgressBar::chunk {
                background-color: #60cdff;
                border-radius: 4px;
            }
        """)
        self.pbar.setVisible(False)
        layout.addWidget(self.pbar)

        self.info_lbl = QLabel("Ready to compress.")
        self.info_lbl.setStyleSheet("color: #a0a0ab; font-size: 12px;")
        layout.addWidget(self.info_lbl)

        layout.addStretch()

        # Action Buttons
        btn_box = QHBoxLayout()
        self.uncompress_btn = QPushButton("🔓 Uncompress")
        self.uncompress_btn.setProperty("class", "secondary-btn")
        self.uncompress_btn.setCursor(Qt.PointingHandCursor)
        self.uncompress_btn.setToolTip("Decompress files back to standard uncompressed NTFS format")
        self.uncompress_btn.clicked.connect(self._start_uncompress)
        btn_box.addWidget(self.uncompress_btn)

        btn_box.addStretch()

        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.setProperty("class", "secondary-btn")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        btn_box.addWidget(self.cancel_btn)

        self.compress_btn = QPushButton("📦 Start In-Place Compression")
        self.compress_btn.setProperty("class", "primary-btn")
        self.compress_btn.setStyleSheet("font-weight: bold; padding: 6px 16px; background-color: #0078d4; color: white;")
        self.compress_btn.setCursor(Qt.PointingHandCursor)
        self.compress_btn.clicked.connect(self._start_compression)
        btn_box.addWidget(self.compress_btn)

        layout.addLayout(btn_box)

    def _start_compression(self):
        if self.worker and self.worker.isRunning():
            return
        algo = self.algo_combo.currentData() or "LZX"
        self._set_running_state(True, f"Compressing with {algo} (this may take a few moments)...")

        self.worker = CompressionWorker(self.target_path, algorithm=algo, uncompress=False)
        self.worker.finished_signal.connect(self._on_compression_finished)
        self.worker.error_signal.connect(self._on_compression_error)
        start_worker(self.worker)

    def _start_uncompress(self):
        if self.worker and self.worker.isRunning():
            return
        self._set_running_state(True, "Uncompressing files back to standard format...")
        self.worker = CompressionWorker(self.target_path, uncompress=True)
        self.worker.finished_signal.connect(self._on_uncompress_finished)
        self.worker.error_signal.connect(self._on_compression_error)
        start_worker(self.worker)

    def _set_running_state(self, is_running: bool, msg: str):
        self.pbar.setVisible(is_running)
        if is_running:
            self.pbar.setRange(0, 0)
        self.compress_btn.setEnabled(not is_running)
        self.uncompress_btn.setEnabled(not is_running)
        self.algo_combo.setEnabled(not is_running)
        self.info_lbl.setText(msg)

    def _on_compression_finished(self, res: dict):
        self._set_running_state(False, "Compression complete.")
        if not res.get("success"):
            QMessageBox.warning(self, "Compression Failed", res.get("error", "Unknown error."))
            return

        saved_str = format_bytes(res.get("saved_bytes", 0))
        pct = res.get("saved_pct", 0.0)
        ratio = res.get("compression_ratio", "1.00:1")
        phy_after = format_bytes(res.get("after_physical_bytes", 0))

        msg = (
            f"Successfully compressed folder in-place!\n\n"
            f"• Space Saved: {saved_str} ({pct}% reclaimed)\n"
            f"• Compression Ratio: {ratio}\n"
            f"• Physical Size on Disk Now: {phy_after}\n\n"
            f"Files remain 100% accessible to all Windows applications."
        )
        QMessageBox.information(self, "Compression Complete", msg)
        if self.on_completed:
            self.on_completed()
        self.accept()

    def _on_uncompress_finished(self, res: dict):
        self._set_running_state(False, "Uncompression complete.")
        QMessageBox.information(self, "Uncompression Complete", "Target files have been restored to uncompressed format.")
        if self.on_completed:
            self.on_completed()
        self.accept()

    def _on_compression_error(self, err_msg: str):
        self._set_running_state(False, f"Error: {err_msg}")
        QMessageBox.critical(self, "Error", f"Compression failed: {err_msg}")
