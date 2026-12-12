"""
Duplicate File Detection Engine
High-throughput content-based duplicate analysis using single-query candidate discovery,
parallel streaming I/O, partial hashing, and full SHA-256 validation.
"""

from __future__ import annotations

import os
import hashlib
import logging
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Tuple, Optional
from core.config import settings
from core.database import get_db
from models.file import FileRecord
from repositories.file_repository import FileRepository
from repositories.duplicate_repository import DuplicateRepository

logger = logging.getLogger(__name__)


def compute_partial_hash(filepath: str, num_bytes: int = 16384) -> Optional[str]:
    """Computes SHA-256 of the first `num_bytes` of a file."""
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(num_bytes)
            if not chunk:
                return None
            return hashlib.sha256(chunk).hexdigest()
    except (PermissionError, OSError):
        return None


def compute_full_sha256(filepath: str, chunk_size: int = 65536) -> Optional[str]:
    """Computes complete SHA-256 hash in streaming 64 KB chunks."""
    h = hashlib.sha256()
    try:
        with open(filepath, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except (PermissionError, OSError):
        return None


class DuplicateDetectionEngine:
    """
    Identifies identical files without relying on names.
    Follows multi-tier filtering with parallel worker pools:
    Size match -> Concurrent Partial Hash -> Concurrent Full SHA-256.
    """

    @classmethod
    def find_duplicates(cls, drive_id: Optional[int] = None, min_size: int = 1024) -> int:
        """
        Executes parallel duplicate detection pipeline across indexed files.
        Returns the number of duplicate groups created.
        """
        logger.info("Starting high-throughput duplicate detection (min_size=%d bytes)...", min_size)

        with get_db() as session:
            file_repo = FileRepository(session)
            dup_repo = DuplicateRepository(session)

            # Clear previous duplicate groups
            dup_repo.clear_all()

            # Step 1: Single SQL query to fetch all candidates grouped by size
            candidates_by_size = file_repo.get_all_duplicate_candidates(drive_id=drive_id, min_size=min_size)
            logger.info("Found %d candidate size bins with duplicate potential.", len(candidates_by_size))

            if not candidates_by_size:
                return 0

            groups_created = 0
            max_workers = min(8, max(2, (os.cpu_count() or 4)))

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                for size_bytes, files in candidates_by_size.items():
                    if len(files) < 2:
                        continue

                    # Step 2: Parallel partial hashing
                    partial_map: Dict[str, List[FileRecord]] = {}
                    partial_hashes = list(executor.map(
                        lambda f: (f, compute_partial_hash(f.path, settings.partial_hash_bytes)),
                        files,
                    ))

                    for f_rec, p_hash in partial_hashes:
                        if p_hash:
                            f_rec.partial_hash = p_hash
                            partial_map.setdefault(p_hash, []).append(f_rec)

                    # Step 3: Parallel full SHA-256 hashing for collisions
                    for p_hash, candidate_files in partial_map.items():
                        if len(candidate_files) < 2:
                            continue

                        full_hashes = list(executor.map(
                            lambda f: (f, compute_full_sha256(f.path, settings.hash_chunk_size)),
                            candidate_files,
                        ))

                        full_hash_map: Dict[str, List[FileRecord]] = {}
                        for f_rec, full_sha in full_hashes:
                            if full_sha:
                                f_rec.sha256 = full_sha
                                full_hash_map.setdefault(full_sha, []).append(f_rec)

                        # Step 4: Persist confirmed duplicate groups
                        for full_sha, confirmed_dups in full_hash_map.items():
                            if len(confirmed_dups) >= 2:
                                def _get_sort_time(f: FileRecord) -> str:
                                    t = f.created_time or f.modified_time
                                    if isinstance(t, datetime):
                                        return t.isoformat()
                                    return str(t or "")

                                confirmed_dups.sort(key=_get_sort_time)
                                category = confirmed_dups[0].category

                                group = dup_repo.create_group(
                                    sha256=full_sha,
                                    size_bytes=size_bytes,
                                    file_count=len(confirmed_dups),
                                    category=category,
                                )
                                groups_created += 1

                                for idx, f_item in enumerate(confirmed_dups):
                                    dup_repo.add_item(
                                        group_id=group.id,
                                        file_record_id=f_item.id,
                                        path=f_item.path,
                                        is_original=(idx == 0),
                                    )

            logger.info("Duplicate detection completed. Created %d groups.", groups_created)
            return groups_created
