"""
Database & Filesystem Reconciliation Dialog
Displays interactive, high-contrast results of disk reconciliation:
KPI metrics cards, searchable synchronized elements table, and 1-click Explorer reveal.
"""

from __future__ import annotations

import os
from typing import Dict, Any, List

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QButtonGroup,
    QWidget
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QFont, QCursor

from apps.desktop.themes.fluent import enable_dark_title_bar, wrap_text_smart
from core.datetime_utils import format_bytes


def _reveal_in_explorer(path: str):
    """Reveals the given file in Windows File Explorer."""
    if not path:
        return
    import subprocess
    clean_path = os.path.abspath(path.strip())
    try:
        if os.path.exists(clean_path):
            subprocess.Popen(f'explorer.exe /select,"{clean_path}"')
        else:
            parent = os.path.dirname(clean_path)
            if os.path.exists(parent):
                subprocess.Popen(f'explorer.exe "{parent}"')
    except Exception as e:
        print(f"Error revealing in explorer: {e}")


class RecordReconcileDialog(QDialog):
    """Modern Fluent sheet displaying detailed synchronization results."""

    def __init__(self, stats: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database & Filesystem Reconciliation Results")
        self.resize(960, 650)
        self.setMinimumSize(840, 520)
        self.setStyleSheet("background-color: #161622; color: #f3f3f3;")
        enable_dark_title_bar(self)

        self.stats = stats or {}
        self.raw_items: List[Dict[str, Any]] = stats.get("updated_items", [])
        self.current_filter = "ALL"
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)

        # 1. Header Card
        header_card = QFrame()
        header_card.setObjectName("header_card")
        header_card.setStyleSheet("QFrame#header_card { background-color: #1c1c28; border: 1px solid #28283c; border-radius: 8px; }")
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(14)

        icon_lbl = QLabel("🔄")
        icon_lbl.setStyleSheet("font-size: 28px; background: transparent;")
        h_layout.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title_lbl = QLabel("Record Synchronization Complete")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        title_box.addWidget(title_lbl)

        sub_lbl = QLabel("Cross-checked indexed SQLite database records against physical NTFS filesystem state.")
        sub_lbl.setStyleSheet("font-size: 11px; color: #9c9cb0;")
        title_box.addWidget(sub_lbl)
        h_layout.addLayout(title_box)
        h_layout.addStretch()

        badge_lbl = QLabel("⚡ Live Sync Verified")
        badge_lbl.setStyleSheet("background-color: #142844; color: #60cdff; border: 1px solid #1c4475; border-radius: 6px; padding: 5px 14px; font-weight: 600; font-size: 11px;")
        h_layout.addWidget(badge_lbl)
        layout.addWidget(header_card)

        # 2. Four KPI Metric Cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        verified_cnt = self.stats.get("verified_files", 0)
        modified_cnt = self.stats.get("modified_updated", 0)
        deleted_cnt = self.stats.get("deleted_marked", 0)

        cards_row.addWidget(self._create_metric_card("Verified Files", f"{verified_cnt:,}", "Checked against disk", "#38bdf8", "✓"))
        cards_row.addWidget(self._create_metric_card("Updated (Modified)", f"{modified_cnt:,}", "Metadata synced", "#fbbf24", "📝"))
        cards_row.addWidget(self._create_metric_card("Marked Deleted", f"{deleted_cnt:,}", "Pruned from index", "#f87171", "🗑️"))
        cards_row.addWidget(self._create_metric_card("Drive Capacities", "Synchronized", "Free space updated", "#4ade80", "💾"))
        layout.addLayout(cards_row)

        # 3. Synchronized Elements Inspector Section
        table_card = QFrame()
        table_card.setObjectName("table_card")
        table_card.setStyleSheet("QFrame#table_card { background-color: #1a1a26; border: 1px solid #282838; border-radius: 8px; }")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(12, 12, 12, 12)
        t_layout.setSpacing(10)

        # Filter bar & Search
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.btn_group = QButtonGroup(self)
        self.all_btn = self._create_filter_btn(f"All Changed ({len(self.raw_items)})", "ALL", True)
        self.mod_btn = self._create_filter_btn(f"Modified ({modified_cnt})", "MODIFIED", False)
        self.del_btn = self._create_filter_btn(f"Deleted ({deleted_cnt})", "DELETED", False)
        filter_row.addWidget(self.all_btn)
        filter_row.addWidget(self.mod_btn)
        filter_row.addWidget(self.del_btn)

        filter_row.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter elements by filename or path...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet("""
            QLineEdit {
                background-color: #121217;
                color: #ffffff;
                border: 1px solid #3c3c52;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 11px;
                min-width: 270px;
            }
            QLineEdit:focus {
                border: 1px solid #0078d4;
            }
        """)
        self.search_input.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.search_input)
        t_layout.addLayout(filter_row)

        # Table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["ACTION", "FILE NAME", "CHANGE DETAILS", "FULL PATH", "EXPLORE"])
        self.table.horizontalHeader().setVisible(True)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        
        self.table.setColumnWidth(0, 120)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 200)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.setColumnWidth(2, 220)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(4, 95)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)

        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #12121a;
                border: 1px solid #28283a;
                border-radius: 6px;
                color: #e2e8f0;
                gridline-color: #1b1b26;
                outline: none;
            }
            QTableWidget::item {
                padding: 4px 8px;
                border-bottom: 1px solid #1a1a24;
            }
            QTableWidget::item:selected {
                background-color: #1a365d;
                color: #ffffff;
            }
            QHeaderView::section {
                background-color: #1b1b28;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 700;
                padding: 4px 10px;
                border: none;
                border-right: 1px solid #28283a;
                border-bottom: 2px solid #0078d4;
                letter-spacing: 0.5px;
            }
            QHeaderView::section:last {
                border-right: none;
            }
        """)
        t_layout.addWidget(self.table)
        layout.addWidget(table_card, stretch=1)

        # 4. Bottom Controls Bar
        bot_row = QHBoxLayout()
        self.count_lbl = QLabel(f"Showing {len(self.raw_items)} synchronized elements")
        self.count_lbl.setStyleSheet("color: #8c8c9e; font-size: 11px;")
        bot_row.addWidget(self.count_lbl)

        hint_lbl = QLabel("💡 Tip: Double-click any row to reveal file in Windows Explorer")
        hint_lbl.setStyleSheet("color: #64748b; font-size: 11px; margin-left: 15px;")
        bot_row.addWidget(hint_lbl)

        bot_row.addStretch()

        close_btn = QPushButton("Done")
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: #ffffff;
                border: 1px solid #1084d8;
                border-radius: 6px;
                padding: 8px 26px;
                font-weight: bold;
                font-size: 12px;
                min-width: 90px;
            }
            QPushButton:hover {
                background-color: #1084d8;
            }
            QPushButton:pressed {
                background-color: #006cbe;
            }
        """)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bot_row.addWidget(close_btn)
        layout.addLayout(bot_row)

        self._apply_filter()

    def _create_metric_card(self, title: str, value: str, subtitle: str, color_hex: str, icon: str = "") -> QFrame:
        card = QFrame()
        card.setObjectName("metric_card")
        card.setStyleSheet("QFrame#metric_card { background-color: #1a1a26; border: 1px solid #282838; border-radius: 8px; }")
        l = QVBoxLayout(card)
        l.setContentsMargins(14, 10, 14, 10)
        l.setSpacing(2)

        top_r = QHBoxLayout()
        top_r.setSpacing(6)
        if icon:
            ic_lbl = QLabel(icon)
            ic_lbl.setStyleSheet("font-size: 12px; background: transparent;")
            top_r.addWidget(ic_lbl)

        t_lbl = QLabel(title.upper())
        t_lbl.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {color_hex}; letter-spacing: 0.5px; background: transparent;")
        top_r.addWidget(t_lbl)
        top_r.addStretch()
        l.addLayout(top_r)

        v_lbl = QLabel(value)
        v_lbl.setStyleSheet("font-size: 19px; font-weight: bold; color: #ffffff; margin: 2px 0; background: transparent;")
        l.addWidget(v_lbl)

        s_lbl = QLabel(subtitle)
        s_lbl.setStyleSheet("font-size: 10px; color: #767688; background: transparent;")
        l.addWidget(s_lbl)
        return card

    def _create_filter_btn(self, text: str, filter_key: str, checked: bool) -> QPushButton:
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet("""
            QPushButton {
                background-color: #232332;
                color: #a2a2b4;
                border: 1px solid #38384c;
                border-radius: 6px;
                padding: 6px 16px;
                font-size: 11px;
                font-weight: 500;
                min-width: 90px;
                min-height: 20px;
            }
            QPushButton:hover {
                background-color: #2c2c3e;
                color: #ffffff;
            }
            QPushButton:checked {
                background-color: #0078d4;
                color: #ffffff;
                font-weight: bold;
                border: 1px solid #1084d8;
            }
        """)
        btn.clicked.connect(lambda: self._set_filter(filter_key, btn))
        self.btn_group.addButton(btn)
        return btn

    def _set_filter(self, filter_key: str, btn: QPushButton):
        self.current_filter = filter_key
        for b in self.btn_group.buttons():
            b.setChecked(b == btn)
        self._apply_filter()

    def _apply_filter(self):
        query = self.search_input.text().strip().lower()
        filtered = []

        for item in self.raw_items:
            action = item.get("action", "")
            if self.current_filter != "ALL" and action != self.current_filter:
                continue
            if query:
                name = item.get("filename", "").lower()
                path = item.get("path", "").lower()
                if query not in name and query not in path:
                    continue
            filtered.append(item)

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(filtered))

        for row, item in enumerate(filtered):
            action = item.get("action", "")
            fpath = item.get("path", "")
            fname = item.get("filename", os.path.basename(fpath))
            details = item.get("details", "")

            # Col 0: Action Pill
            act_widget = QWidget()
            act_layout = QVBoxLayout(act_widget)
            act_layout.setContentsMargins(4, 8, 4, 8)
            act_layout.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
            act_pill = QLabel()
            act_pill.setAlignment(Qt.AlignCenter)
            act_pill.setFixedHeight(24)
            if action == "DELETED":
                act_pill.setText("DELETED")
                act_pill.setStyleSheet("""
                    background-color: #451515;
                    color: #f87171;
                    border: 1px solid #7f1d1d;
                    border-radius: 4px;
                    font-size: 10px;
                    font-weight: bold;
                    padding: 3px 8px;
                    min-width: 72px;
                """)
            else:
                act_pill.setText("MODIFIED")
                act_pill.setStyleSheet("""
                    background-color: #3b2a0c;
                    color: #fbbf24;
                    border: 1px solid #78350f;
                    border-radius: 4px;
                    font-size: 10px;
                    font-weight: bold;
                    padding: 3px 8px;
                    min-width: 72px;
                """)
            act_layout.addWidget(act_pill)
            self.table.setCellWidget(row, 0, act_widget)

            # Col 1: Filename
            it_name = QTableWidgetItem(wrap_text_smart(fname, 22))
            it_name.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_name.setForeground(Qt.white)
            it_name.setToolTip(fpath)
            self.table.setItem(row, 1, it_name)

            # Col 2: Change Details
            it_det = QTableWidgetItem(wrap_text_smart(details, 26))
            it_det.setToolTip(details)
            self.table.setItem(row, 2, it_det)

            # Col 3: Path
            it_path = QTableWidgetItem(wrap_text_smart(fpath, 28))
            it_path.setToolTip(fpath)
            it_path.setForeground(Qt.gray)
            self.table.setItem(row, 3, it_path)

            # Col 4: Explore Action Button
            exp_widget = QWidget()
            exp_layout = QVBoxLayout(exp_widget)
            exp_layout.setContentsMargins(4, 6, 4, 6)
            exp_layout.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
            exp_btn = QPushButton("📂 Open")
            exp_btn.setFixedHeight(26)
            exp_btn.setStyleSheet("""
                QPushButton {
                    background-color: #1e293b;
                    color: #38bdf8;
                    border: 1px solid #334155;
                    border-radius: 4px;
                    padding: 4px 10px;
                    font-size: 11px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    background-color: #0284c7;
                    color: #ffffff;
                    border: 1px solid #38bdf8;
                }
            """)
            exp_btn.setCursor(Qt.PointingHandCursor)
            exp_btn.clicked.connect(lambda _, p=fpath: _reveal_in_explorer(p))
            exp_layout.addWidget(exp_btn)
            self.table.setCellWidget(row, 4, exp_widget)

        self.table.setUpdatesEnabled(True)
        self.table.resizeRowsToContents()
        for r in range(self.table.rowCount()):
            h = self.table.rowHeight(r)
            if h < 46:
                self.table.setRowHeight(r, 46)
            elif h > 96:
                self.table.setRowHeight(r, 96)

        if not filtered and self.raw_items:
            self.count_lbl.setText(f"No elements matched search '{query}'")
        elif not self.raw_items:
            self.count_lbl.setText("✨ All database records match the physical NTFS disk perfectly. 0 discrepancies detected.")
        else:
            self.count_lbl.setText(f"Showing {len(filtered):,} of {len(self.raw_items):,} synchronized elements")

    def _on_cell_double_clicked(self, row: int, col: int):
        path_item = self.table.item(row, 3)
        if path_item:
            clean_path = path_item.toolTip() or path_item.text().replace("\u200b", "")
            _reveal_in_explorer(clean_path)
