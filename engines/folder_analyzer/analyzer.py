"""
Folder Analyzer Engine
Calculates recursive directory sizes, empty folder discovery, and hierarchical treemap structures.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import List, Dict, Any, Optional, Union
from core.database import get_db
from models.folder import FolderRecord
from repositories.folder_repository import FolderRepository


def compute_age_metadata(mtime: Optional[Union[datetime, float, int]]) -> Dict[str, Any]:
    """Computes age category, days, and friendly formatted labels for stale data intelligence."""
    if not mtime:
        return {
            "mtime_ts": 0.0,
            "mtime_iso": "Unknown",
            "age_days": 9999,
            "age_category": "COLD",
            "age_label": "Unknown",
        }
    if isinstance(mtime, (int, float)):
        try:
            dt = datetime.fromtimestamp(mtime)
        except Exception:
            dt = datetime.now()
    elif isinstance(mtime, datetime):
        dt = mtime
    else:
        dt = datetime.now()

    now = datetime.now()
    delta = now - dt
    days = max(0, delta.days)

    if days < 30:
        cat = "HOT"
        label = f"🔥 {days}d ago" if days > 0 else "🔥 Today"
    elif days < 180:
        cat = "WARM"
        months = max(1, days // 30)
        label = f"🟡 {months}m ago"
    elif days < 365:
        cat = "COOL"
        months = max(1, days // 30)
        label = f"🟢 {months}m ago"
    elif days < 730:
        cat = "COLD"
        years = round(days / 365.0, 1)
        label = f"❄️ {years}y ago"
    else:
        cat = "FROZEN"
        years = round(days / 365.0, 1)
        label = f"🧊 {years}y ago"

    return {
        "mtime_ts": dt.timestamp(),
        "mtime_iso": dt.strftime("%Y-%m-%d %H:%M"),
        "age_days": days,
        "age_category": cat,
        "age_label": label,
    }


def normalize_folder_path(path: str) -> str:
    """Normalizes Windows drive roots and directory paths for consistent DB lookup."""
    if not path:
        return "C:\\"
    clean = path.strip()
    if len(clean) == 2 and clean[1] == ":":
        return clean[0].upper() + ":\\"
    p = os.path.normpath(clean)
    if len(p) == 2 and p[1] == ":":
        return p[0].upper() + ":\\"
    if len(p) == 3 and p[1] == ":" and p[2] == "\\":
        return p[0].upper() + ":\\"
    return p


class FolderAnalyzer:
    """Explores directory hierarchies, generates treemaps, and calculates folder breakdowns."""

    @classmethod
    def get_top_folders(cls, drive_id: Optional[int] = None, limit: int = 25) -> List[Dict[str, Any]]:
        """Returns the largest folders by recursive storage consumption."""
        with get_db() as session:
            repo = FolderRepository(session)
            folders = repo.get_top_folders(drive_id=drive_id, limit=limit)
            return [
                {
                    "id": f.id,
                    "folder_name": f.folder_name,
                    "path": f.path,
                    "recursive_size_bytes": f.recursive_size_bytes,
                    "direct_size_bytes": f.direct_size_bytes,
                    "recursive_file_count": f.recursive_file_count,
                    "direct_file_count": f.direct_file_count,
                    "is_empty": f.is_empty,
                }
                for f in folders
            ]

    @classmethod
    def get_folder_children(cls, parent_path: str, drive_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieves direct children folders of parent_path with size statistics."""
        norm_parent = normalize_folder_path(parent_path)
        with get_db() as session:
            repo = FolderRepository(session)
            children = repo.get_children(norm_parent, drive_id=drive_id)
            return [
                {
                    "id": f.id,
                    "folder_name": f.folder_name,
                    "path": f.path,
                    "recursive_size_bytes": f.recursive_size_bytes or 0,
                    "direct_size_bytes": f.direct_size_bytes or 0,
                    "recursive_file_count": f.recursive_file_count or 0,
                    "is_empty": bool(f.is_empty),
                }
                for f in children
            ]

    @classmethod
    def get_folder_breakdown(cls, target_path: str, drive_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Retrieves high-fidelity drilldown breakdown for target_path:
        - folder metadata (recursive size, file count)
        - direct subfolders with recursive size and file counts
        - direct files in this directory (top 100 by size)
        """
        norm_path = normalize_folder_path(target_path)

        # Determine parent path
        if len(norm_path) == 3 and norm_path[1] == ":" and norm_path[2] == "\\":
            parent_path = None
        else:
            p_dir = os.path.dirname(norm_path.rstrip("\\"))
            parent_path = normalize_folder_path(p_dir) if p_dir and p_dir != norm_path else None

        with get_db() as session:
            repo = FolderRepository(session)
            root_rec = repo.get_by_path(norm_path)

            children = repo.get_children(norm_path, drive_id=drive_id)
            subfolders = []
            for f in children:
                mtime = None
                try:
                    if os.path.exists(f.path):
                        mtime = os.path.getmtime(f.path)
                except Exception:
                    pass
                age_meta = compute_age_metadata(mtime)
                subfolders.append({
                    "id": f.id,
                    "name": f.folder_name,
                    "path": f.path,
                    "is_folder": True,
                    "recursive_size_bytes": f.recursive_size_bytes or 0,
                    "direct_size_bytes": f.direct_size_bytes or 0,
                    "recursive_file_count": f.recursive_file_count or 0,
                    "direct_file_count": f.direct_file_count or 0,
                    "is_empty": bool(f.is_empty),
                    **age_meta,
                })

            from models.file import FileRecord
            file_records = (
                session.query(FileRecord)
                .filter(FileRecord.parent_folder == norm_path, FileRecord.is_deleted == False)
                .order_by(FileRecord.size_bytes.desc())
                .limit(100)
                .all()
            )

            direct_files = []
            for f in file_records:
                age_meta = compute_age_metadata(f.modified_time)
                direct_files.append({
                    "id": f.id,
                    "name": f.filename,
                    "path": f.path,
                    "is_folder": False,
                    "size_bytes": f.size_bytes or 0,
                    "category": f.category or "General",
                    "extension": f.extension or "",
                    "is_protected": bool(f.is_protected),
                    **age_meta,
                })

            total_subfolder_bytes = sum(sf["recursive_size_bytes"] for sf in subfolders)
            total_file_bytes = sum(f["size_bytes"] for f in direct_files)
            folder_size = root_rec.recursive_size_bytes if root_rec else (total_subfolder_bytes + total_file_bytes)
            total_files_count = (
                root_rec.recursive_file_count
                if root_rec
                else (sum(sf["recursive_file_count"] for sf in subfolders) + len(direct_files))
            )

            return {
                "path": norm_path,
                "folder_name": os.path.basename(norm_path.rstrip("\\")) or norm_path,
                "parent_path": parent_path,
                "total_size_bytes": folder_size,
                "total_files_count": total_files_count,
                "subfolders": subfolders,
                "direct_files": direct_files,
            }

    @classmethod
    def get_treemap_data(cls, target_root: str, max_depth: int = 2) -> Dict[str, Any]:
        """Builds a nested hierarchical JSON structure suitable for treemap visualization."""
        with get_db() as session:
            repo = FolderRepository(session)

            def build_tree(current_path: str, current_depth: int) -> Dict[str, Any]:
                rec = repo.get_by_path(current_path)
                name = os.path.basename(current_path) or current_path
                size = rec.recursive_size_bytes if rec else 0

                node: Dict[str, Any] = {
                    "name": name,
                    "path": current_path,
                    "value": size,
                    "children": [],
                }

                if current_depth < max_depth:
                    children = repo.get_children(current_path)
                    for ch in children:
                        node["children"].append(build_tree(ch.path, current_depth + 1))

                return node

            return build_tree(target_root, 0)

    @classmethod
    def get_empty_folders(cls, drive_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """Finds accessible folders that contain 0 files and 0 bytes."""
        with get_db() as session:
            repo = FolderRepository(session)
            records = repo.get_empty_folders(drive_id=drive_id, limit=limit)
            return [
                {
                    "id": f.id,
                    "folder_name": f.folder_name,
                    "path": f.path,
                }
                for f in records
            ]

    @classmethod
    def prune_empty_folders(cls, folder_paths: List[str]) -> Dict[str, Any]:
        """
        Safely prunes empty directories from the filesystem and database.
        Enforces security protection rules, checks if folder is strictly empty,
        and removes both the filesystem directory and the DB record.
        """
        from core.security import SecurityValidator
        import send2trash

        pruned: List[str] = []
        failed: List[str] = []
        skipped_protected: List[str] = []
        errors: List[str] = []

        with get_db() as session:
            for raw_path in folder_paths:
                norm = normalize_folder_path(raw_path)

                # 1. Guard against protected paths and drive roots
                is_prot, reason = SecurityValidator.is_protected_path(norm)
                if is_prot:
                    skipped_protected.append(f"{norm}: {reason}")
                    continue

                # 2. Check existence on filesystem
                if not os.path.exists(norm) or not os.path.isdir(norm):
                    # Folder is already gone from disk, prune DB record
                    session.query(FolderRecord).filter(FolderRecord.path == norm).delete()
                    pruned.append(norm)
                    continue

                # 3. Check if strictly empty on disk
                try:
                    entries = os.listdir(norm)
                    if len(entries) > 0:
                        failed.append(norm)
                        errors.append(f"{norm} is not empty on disk ({len(entries)} items).")
                        continue
                except PermissionError as pe:
                    failed.append(norm)
                    errors.append(f"Permission denied accessing {norm}: {pe}")
                    continue
                except Exception as e:
                    failed.append(norm)
                    errors.append(f"Error checking {norm}: {e}")
                    continue

                # 4. Remove empty folder
                try:
                    try:
                        send2trash.send2trash(norm)
                    except Exception:
                        os.rmdir(norm)

                    # Delete DB record
                    session.query(FolderRecord).filter(FolderRecord.path == norm).delete()
                    pruned.append(norm)
                except Exception as e:
                    failed.append(norm)
                    errors.append(f"Failed to delete {norm}: {e}")

            session.commit()

        return {
            "pruned_count": len(pruned),
            "failed_count": len(failed),
            "skipped_protected_count": len(skipped_protected),
            "pruned_paths": pruned,
            "failed_paths": failed,
            "skipped_protected": skipped_protected,
            "errors": errors,
        }

