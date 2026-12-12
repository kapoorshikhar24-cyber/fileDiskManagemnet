"""
Storage Audit Report Exporter
Generates comprehensive offline CSV and interactive Fluent dark-theme HTML
storage audit reports summarizing drives, top hogs, duplicates, and reclaimable space.
"""

from __future__ import annotations

import os
import csv
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

from core.database import get_db
from models.drive import Drive
from models.file import FileRecord
from models.duplicate import DuplicateGroup
from apps.desktop.components.drive_card import format_bytes

logger = logging.getLogger(__name__)


class ReportExporter:
    """Exports structured storage audit reports to CSV and standalone interactive HTML."""

    @classmethod
    def export_csv(cls, output_path: str) -> Dict[str, Any]:
        """Exports drive status, largest files, and duplicate summary to a CSV file."""
        with get_db() as session:
            drives = session.query(Drive).all()
            files = session.query(FileRecord).filter(FileRecord.is_deleted == False).order_by(FileRecord.size_bytes.desc()).limit(100).all()
            duplicates = session.query(DuplicateGroup).all()

            with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)

                # 1. Drive Summary Section
                writer.writerow(["=== DRIVE AUDIT SUMMARY ==="])
                writer.writerow(["Drive Letter", "Label", "File System", "Total (Bytes)", "Used (Bytes)", "Free (Bytes)", "Free %"])
                for d in drives:
                    tot = d.total_bytes or 0
                    free = d.free_bytes or 0
                    used = d.used_bytes or (tot - free)
                    pct = round((free / max(1, tot)) * 100, 1)
                    writer.writerow([d.letter, d.label or "Local Disk", d.filesystem or "NTFS", tot, used, free, f"{pct}%"])

                writer.writerow([])

                # 2. Duplicate Summary
                writer.writerow(["=== DUPLICATE SPACE AUDIT ==="])
                writer.writerow(["Group ID", "SHA-256", "Individual Size (Bytes)", "Duplicate Copies", "Wasted Space (Bytes)"])
                total_wasted = 0
                for g in duplicates:
                    wasted = g.wasted_bytes or ((g.file_count - 1) * g.size_bytes if g.file_count > 1 else 0)
                    total_wasted += wasted
                    writer.writerow([g.id, g.sha256, g.size_bytes, g.file_count, wasted])
                writer.writerow(["TOTAL RECLAIMABLE DUPLICATE SPACE", "", "", "", total_wasted])

                writer.writerow([])

                # 3. Top 100 Largest Files
                writer.writerow(["=== TOP 100 LARGEST FILES ==="])
                writer.writerow(["Rank", "File Name", "Size (Bytes)", "Formatted Size", "Path", "Extension", "Last Modified"])
                for idx, file in enumerate(files, 1):
                    writer.writerow([
                        idx,
                        file.filename,
                        file.size_bytes,
                        format_bytes(file.size_bytes),
                        file.path,
                        file.extension or "Unknown",
                        file.modified_time.strftime("%Y-%m-%d %H:%M:%S") if file.modified_time else "Unknown",
                    ])

        return {"success": True, "output_path": output_path}

    @classmethod
    def export_html(cls, output_path: str) -> Dict[str, Any]:
        """Generates a standalone, beautiful Fluent dark-theme interactive HTML report."""
        with get_db() as session:
            drives = session.query(Drive).all()
            files = session.query(FileRecord).filter(FileRecord.is_deleted == False).order_by(FileRecord.size_bytes.desc()).limit(100).all()
            duplicates = session.query(DuplicateGroup).all()

            # Calculate metrics
            total_storage = sum(d.total_bytes or 0 for d in drives)
            free_storage = sum(d.free_bytes or 0 for d in drives)
            used_storage = sum(d.used_bytes or ((d.total_bytes or 0) - (d.free_bytes or 0)) for d in drives)
            total_files_count = session.query(FileRecord).filter(FileRecord.is_deleted == False).count()
            total_duplicate_waste = sum(g.wasted_bytes or 0 for g in duplicates)

            # Category distribution
            cat_sizes: Dict[str, int] = {}
            for f in files:
                ext = (f.extension or "").lower()
                cat = "Documents"
                if ext in {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"}:
                    cat = "Videos"
                elif ext in {".zip", ".rar", ".7z", ".tar", ".gz", ".iso"}:
                    cat = "Archives"
                elif ext in {".exe", ".msi", ".dll", ".sys", ".node"}:
                    cat = "Apps & Dev"
                elif ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}:
                    cat = "Images"
                elif ext in {".mp3", ".wav", ".flac", ".m4a"}:
                    cat = "Audio"
                cat_sizes[cat] = cat_sizes.get(cat, 0) + f.size_bytes

            now_str = datetime.now().strftime("%B %d, %Y at %I:%M %p")

            # Build drive cards HTML
            drive_cards_html = ""
            for d in drives:
                tot = d.total_bytes or 0
                free = d.free_bytes or 0
                used = d.used_bytes or (tot - free)
                used_pct = round((used / max(1, tot)) * 100, 1)
                bar_color = "#0078d4" if used_pct < 75 else ("#ffaa00" if used_pct < 90 else "#e81123")
                drive_cards_html += f"""
                <div class="card drive-card">
                    <div class="drive-header">
                        <span class="drive-title">💾 {d.letter} ({d.label or 'Local Disk'})</span>
                        <span class="drive-pct" style="color: {bar_color};">{used_pct}% Used</span>
                    </div>
                    <div class="progress-bar">
                        <div class="progress-fill" style="width: {used_pct}%; background-color: {bar_color};"></div>
                    </div>
                    <div class="drive-stats">
                        <span>Free: <b>{format_bytes(free)}</b></span>
                        <span>Total: {format_bytes(tot)}</span>
                    </div>
                </div>
                """

            # Build top files rows HTML
            top_files_html = ""
            for idx, f in enumerate(files[:50], 1):
                top_files_html += f"""
                <tr>
                    <td>#{idx}</td>
                    <td class="filename" title="{f.path}">{f.filename}</td>
                    <td><span class="badge size-badge">{format_bytes(f.size_bytes)}</span></td>
                    <td class="filepath" title="{f.path}">{f.path}</td>
                    <td>{f.extension or 'None'}</td>
                </tr>
                """

            # Build duplicate rows HTML
            dup_rows_html = ""
            for g in duplicates[:30]:
                waste = g.wasted_bytes or ((g.file_count - 1) * g.size_bytes if g.file_count > 1 else 0)
                dup_rows_html += f"""
                <tr>
                    <td>👥 SHA: {g.sha256[:16]}...</td>
                    <td><span class="badge count-badge">{g.file_count} copies</span></td>
                    <td>{format_bytes(g.size_bytes)}</td>
                    <td style="color: #ffaa00; font-weight: bold;">{format_bytes(waste)}</td>
                </tr>
                """

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Windows Storage Intelligence Audit Report</title>
    <style>
        :root {{
            --bg-canvas: #121217;
            --bg-card: #1c1c28;
            --bg-elevated: #242436;
            --accent-blue: #0078d4;
            --accent-hover: #1084d8;
            --text-primary: #f3f3f3;
            --text-secondary: #a2a2b4;
            --border-color: #2e2e42;
            --font-family: 'Segoe UI Variable Text', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            background-color: var(--bg-canvas);
            color: var(--text-primary);
            font-family: var(--font-family);
            line-height: 1.5;
            padding: 30px;
        }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        
        /* Header */
        .report-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 20px;
            margin-bottom: 24px;
        }}
        .brand-title {{ font-size: 24px; font-weight: 700; color: #ffffff; }}
        .brand-subtitle {{ font-size: 13px; color: var(--text-secondary); margin-top: 4px; }}
        .report-date {{ font-size: 12px; color: #60cdff; background: #16263e; padding: 6px 14px; border-radius: 20px; border: 1px solid #1a3f68; }}

        /* KPI Grid */
        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
            gap: 16px;
            margin-bottom: 28px;
        }}
        .card {{
            background-color: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 18px;
        }}
        .kpi-label {{ font-size: 11px; text-transform: uppercase; color: var(--text-secondary); font-weight: 600; letter-spacing: 0.5px; }}
        .kpi-value {{ font-size: 26px; font-weight: 700; color: #4cc2ff; margin: 6px 0; }}
        .kpi-desc {{ font-size: 11px; color: #8a8a9e; }}

        /* Drives Section */
        .section-title {{ font-size: 17px; font-weight: 600; margin-bottom: 14px; color: #ffffff; display: flex; align-items: center; gap: 8px; }}
        .drives-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin-bottom: 30px; }}
        .drive-card {{ padding: 16px; }}
        .drive-header {{ display: flex; justify-content: space-between; font-size: 14px; font-weight: 600; margin-bottom: 10px; }}
        .progress-bar {{ background-color: #121217; height: 8px; border-radius: 4px; overflow: hidden; margin-bottom: 10px; }}
        .progress-fill {{ height: 100%; border-radius: 4px; transition: width 0.3s ease; }}
        .drive-stats {{ display: flex; justify-content: space-between; font-size: 12px; color: var(--text-secondary); }}

        /* Tables */
        .table-container {{
            background-color: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            overflow: hidden;
            margin-bottom: 30px;
        }}
        .table-toolbar {{
            padding: 14px 18px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border-color);
        }}
        .search-box {{
            background: #121217;
            border: 1px solid #3c3c52;
            color: #ffffff;
            padding: 7px 14px;
            border-radius: 6px;
            font-size: 12px;
            width: 260px;
        }}
        table {{ width: 100%; border-collapse: collapse; text-align: left; font-size: 13px; }}
        th {{ background-color: #161622; color: #8e8ea6; font-size: 11px; text-transform: uppercase; padding: 10px 16px; font-weight: 600; border-bottom: 1px solid var(--border-color); }}
        td {{ padding: 11px 16px; border-bottom: 1px solid #222230; color: #dcdce8; }}
        tr:hover td {{ background-color: #212130; }}
        .filename {{ font-weight: 600; color: #ffffff; max-width: 250px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .filepath {{ font-family: monospace; font-size: 11px; color: #86869e; max-width: 450px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .badge {{ padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }}
        .size-badge {{ background: #19385c; color: #60cdff; }}
        .count-badge {{ background: #3b2818; color: #ffaa00; }}

        /* Print styling */
        @media print {{
            body {{ background: #ffffff; color: #000000; padding: 10px; }}
            .card, .table-container {{ border: 1px solid #cccccc; background: #ffffff; color: #000000; }}
            th {{ background: #f0f0f0; color: #000000; }}
            td {{ color: #000000; }}
            .search-box {{ display: none; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <div class="report-header">
            <div>
                <div class="brand-title">🛡️ Windows Storage Intelligence Report</div>
                <div class="brand-subtitle">Executive Disk Audit & Storage Reclamation Summary</div>
            </div>
            <div class="report-date">Generated on {now_str}</div>
        </div>

        <!-- KPI Grid -->
        <div class="kpi-grid">
            <div class="card">
                <div class="kpi-label">Total Storage Scanned</div>
                <div class="kpi-value">{format_bytes(total_storage)}</div>
                <div class="kpi-desc">Across all mounted Windows volumes</div>
            </div>
            <div class="card">
                <div class="kpi-label">Available Free Space</div>
                <div class="kpi-value" style="color: #60cdff;">{format_bytes(free_storage)}</div>
                <div class="kpi-desc">{round((free_storage / max(1, total_storage)) * 100, 1)}% total headroom remaining</div>
            </div>
            <div class="card">
                <div class="kpi-label">Indexed Files</div>
                <div class="kpi-value" style="color: #4cc2ff;">{total_files_count:,}</div>
                <div class="kpi-desc">Verified in local SQLite WAL database</div>
            </div>
            <div class="card">
                <div class="kpi-label">Reclaimable Duplicates</div>
                <div class="kpi-value" style="color: #ffaa00;">{format_bytes(total_duplicate_waste)}</div>
                <div class="kpi-desc">Wasted by identical content copies</div>
            </div>
        </div>

        <!-- Drives Overview -->
        <div class="section-title">💾 Mounted Volumes & Capacity Status</div>
        <div class="drives-grid">
            {drive_cards_html}
        </div>

        <!-- Top 50 Largest Files -->
        <div class="section-title">🔍 Top 50 Largest Storage Hogs</div>
        <div class="table-container">
            <div class="table-toolbar">
                <span style="font-weight: 600; font-size: 13px;">File Inventory (Largest First)</span>
                <input type="text" id="fileSearch" class="search-box" placeholder="Filter files or paths..." onkeyup="filterFiles()">
            </div>
            <table id="filesTable">
                <thead>
                    <tr>
                        <th width="60">Rank</th>
                        <th>File Name</th>
                        <th width="120">Size</th>
                        <th>Full Location</th>
                        <th width="90">Type</th>
                    </tr>
                </thead>
                <tbody>
                    {top_files_html}
                </tbody>
            </table>
        </div>

        <!-- Duplicate Groups -->
        <div class="section-title">👥 Duplicate File Redundancy Summary</div>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
                        <th>Duplicate Item</th>
                        <th width="130">Copies Found</th>
                        <th width="130">Individual Size</th>
                        <th width="150">Reclaimable Space</th>
                    </tr>
                </thead>
                <tbody>
                    {dup_rows_html if dup_rows_html else '<tr><td colspan="4" style="text-align:center; padding:20px;">No duplicate files detected in scan records.</td></tr>'}
                </tbody>
            </table>
        </div>
    </div>

    <script>
        function filterFiles() {{
            const input = document.getElementById('fileSearch').value.toLowerCase();
            const rows = document.querySelectorAll('#filesTable tbody tr');
            rows.forEach(row => {{
                const text = row.innerText.toLowerCase();
                row.style.display = text.includes(input) ? '' : 'none';
            }});
        }}
    </script>
</body>
</html>"""

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return {"success": True, "output_path": output_path}
