"""
Smart File Scanner Engine - Ultra High-Performance Architecture
Features multi-threaded parallel directory traversal, pipelined DBAPI batch ingestion,
O(1) extension categorization, instant security pruning, lock-free thread-local buffering,
and throttled non-blocking progress streaming.
"""

from __future__ import annotations

import os
import time
import queue
import logging
import threading
from datetime import datetime, timezone
from typing import Optional, List, Dict, Set, Tuple, Any

from core.config import settings
from core.database import get_db, engine
from core.events import event_bus, ScanProgressEvent
from core.security import SecurityValidator
from models.file import FileRecord
from models.folder import FolderRecord
from repositories.scan_repository import ScanRepository
from repositories.file_repository import FileRepository
from repositories.folder_repository import FolderRepository

logger = logging.getLogger(__name__)

# Pre-computed O(1) extension lookup dictionary
EXT_TO_CATEGORY: Dict[str, str] = {
    _ext.lower(): _cat
    for _cat, _ext_set in settings.category_extensions.items()
    for _ext in _ext_set
}


def fast_categorize_extension(ext: str) -> str:
    """O(1) dictionary lookup for file extension classification."""
    return EXT_TO_CATEGORY.get(ext.lower(), "Others")


class SmartScanner:
    """
    Ultra-high-throughput multithreaded Windows filesystem scanner.
    Decouples parallel filesystem walking from database ingestion via a pipelined
    producer-consumer architecture with direct DBAPI bulk insertion.
    """

    def __init__(self, session_id: int, target_path: str, drive_id: int, scan_type: str = "FULL"):
        self.session_id = session_id
        self.target_path = os.path.abspath(target_path)
        self.drive_id = drive_id
        self.scan_type = scan_type

        # Controls
        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()

        # Shared Metrics (protected by lock for cross-thread accuracy)
        self.files_discovered = 0
        self.folders_scanned = 0
        self.files_processed = 0
        self.total_bytes_scanned = 0
        self.access_errors = 0
        self.start_time: float = 0.0
        self._lock = threading.Lock()

        # Hard-link tracking
        self._seen_hardlinks: Set[Tuple[str, str]] = set()
        self._hardlink_lock = threading.Lock()

        # Pipelined batch writing queue
        self._write_queue: queue.Queue = queue.Queue(maxsize=64)
        self._error_buffer: List[dict] = []
        self._folder_stats: Dict[str, Dict[str, Any]] = {}

    def cancel(self) -> None:
        self._cancel_event.set()

    def pause(self) -> None:
        self._pause_event.set()

    def resume(self) -> None:
        self._pause_event.clear()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def _db_writer_worker(self) -> None:
        """
        Dedicated background database writer using direct DBAPI executemany
        to eliminate ORM overhead and achieve maximum write throughput.
        """
        conn = engine.raw_connection()
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA journal_mode=WAL;")
            uncommitted_count = 0

            insert_sql = (
                "INSERT INTO files ("
                "drive_id, scan_session_id, path, parent_folder, filename, extension, category, "
                "size_bytes, allocated_size_bytes, modified_time, created_time, accessed_time, "
                "volume_id, file_id, partial_hash, sha256, is_accessible, is_symlink, is_protected, "
                "is_deleted, indexed_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            )

            while True:
                batch = self._write_queue.get()
                if batch is None:
                    self._write_queue.task_done()
                    break

                try:
                    cur.executemany(insert_sql, batch)
                    conn.commit()
                except Exception as e:
                    logger.error("DB batch insertion error: %s", e)
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                finally:
                    self._write_queue.task_done()

            try:
                conn.commit()
            except Exception:
                pass
        except Exception as e:
            logger.error("DB writer worker encountered fatal error: %s", e)
        finally:
            try:
                cur.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass

    def _emit_progress(self, current_folder: str, is_completed: bool = False, message: str = "") -> None:
        elapsed = max(0.001, time.time() - self.start_time)
        discovered = max(1, self.files_discovered)
        pct = 100.0 if is_completed else min(99.0, (self.files_processed / discovered) * 100)

        evt = ScanProgressEvent(
            scan_id=self.session_id,
            status="COMPLETED" if is_completed else ("CANCELLED" if self.is_cancelled() else "RUNNING"),
            current_folder=current_folder,
            files_discovered=self.files_discovered,
            folders_scanned=self.folders_scanned,
            files_processed=self.files_processed,
            total_bytes_scanned=self.total_bytes_scanned,
            access_errors=self.access_errors,
            percentage=pct,
            elapsed_seconds=elapsed,
            is_completed=is_completed,
            message=message,
        )
        event_bus.emit(evt)

    def scan(self) -> None:
        """Main ultra-high-throughput parallel scanning orchestrator."""
        self.start_time = time.time()
        logger.info("Starting ultra-fast parallel scan session %d on '%s'", self.session_id, self.target_path)
        self._emit_progress(self.target_path, message="Initializing high-speed scanner...")

        # Clear prior scan records for this drive/target to prevent duplicate accumulation
        try:
            with get_db() as session:
                raw_conn = session.connection().connection
                cur = raw_conn.cursor()
                if self.scan_type == "FULL":
                    cur.execute("DELETE FROM files WHERE drive_id = ?", (self.drive_id,))
                    cur.execute("DELETE FROM folders WHERE drive_id = ?", (self.drive_id,))
                else:
                    target_prefix = self.target_path.rstrip(os.sep) + os.sep + "%"
                    cur.execute(
                        "DELETE FROM files WHERE drive_id = ? AND (path = ? OR path LIKE ?)",
                        (self.drive_id, self.target_path, target_prefix),
                    )
                    cur.execute(
                        "DELETE FROM folders WHERE drive_id = ? AND (path = ? OR path LIKE ?)",
                        (self.drive_id, self.target_path, target_prefix),
                    )
        except Exception as e:
            logger.warning("Could not prune prior records for drive %d: %s", self.drive_id, e)

        # Start dedicated DB background writer
        writer_thread = threading.Thread(
            target=self._db_writer_worker,
            name=f"FastDBWriter-{self.session_id}",
            daemon=True,
        )
        writer_thread.start()

        # Work queue for parallel directory traversal
        dir_queue: queue.Queue[str] = queue.Queue()
        dir_queue.put(self.target_path)

        active_workers = 0
        active_lock = threading.Lock()
        num_workers = min(8, max(4, os.cpu_count() or 4))
        last_progress_emit = time.time()
        prot_files = SecurityValidator._PROTECTED_FILES
        scan_now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        def traversal_worker():
            nonlocal active_workers
            local_file_buffer: List[tuple] = []
            local_folder_stats: Dict[str, Dict[str, Any]] = {}
            local_files_count = 0
            local_bytes_count = 0
            local_folders_count = 0
            local_errors = 0
            local_err_buffer = []

            while not self._cancel_event.is_set():
                while self._pause_event.is_set():
                    time.sleep(0.05)
                    if self._cancel_event.is_set():
                        break

                try:
                    current_dir = dir_queue.get(timeout=0.01)
                except queue.Empty:
                    with active_lock:
                        if active_workers == 0 and dir_queue.empty():
                            break
                    continue

                with active_lock:
                    active_workers += 1

                local_folders_count += 1
                d_file_count = 0
                d_file_bytes = 0
                is_accessible = True

                try:
                    with os.scandir(current_dir) as entries:
                        for entry in entries:
                            if self._cancel_event.is_set():
                                break

                            try:
                                is_sym = entry.is_symlink()
                            except OSError:
                                is_sym = False

                            if is_sym and not settings.follow_symlinks:
                                continue

                            try:
                                is_dir = entry.is_dir(follow_symlinks=False)
                            except OSError:
                                is_dir = False

                            if is_dir:
                                if not SecurityValidator.is_protected_directory(entry.path):
                                    dir_queue.put(entry.path)
                            else:
                                try:
                                    st = entry.stat(follow_symlinks=False)
                                    sz = st.st_size
                                    name = entry.name

                                    dot_pos = name.rfind(".")
                                    ext = name[dot_pos + 1:].lower() if dot_pos > 0 else ""
                                    cat = EXT_TO_CATEGORY.get(ext, "Others")
                                    is_prot = 1 if name.lower() in prot_files else 0

                                    # Fast hard-link detection
                                    st_ino = getattr(st, "st_ino", 0)
                                    st_dev = getattr(st, "st_dev", 0)
                                    if st_ino and st_dev:
                                        hl_key = (str(st_dev), str(st_ino))
                                        with self._hardlink_lock:
                                            if hl_key in self._seen_hardlinks:
                                                alloc_sz = 0
                                            else:
                                                self._seen_hardlinks.add(hl_key)
                                                alloc_sz = sz
                                    else:
                                        alloc_sz = sz

                                    # Fast timestamp formatting with equality caching
                                    st_m = st.st_mtime
                                    st_c = st.st_ctime
                                    st_a = st.st_atime

                                    try:
                                        m_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st_m))
                                    except Exception:
                                        m_iso = scan_now_iso

                                    if st_c == st_m:
                                        c_iso = m_iso
                                    else:
                                        try:
                                            c_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st_c))
                                        except Exception:
                                            c_iso = m_iso

                                    if st_a == st_m:
                                        a_iso = m_iso
                                    elif st_a == st_c:
                                        a_iso = c_iso
                                    else:
                                        try:
                                            a_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st_a))
                                        except Exception:
                                            a_iso = m_iso

                                    row = (
                                        self.drive_id,
                                        self.session_id,
                                        entry.path,
                                        current_dir,
                                        name,
                                        ext,
                                        cat,
                                        sz,
                                        alloc_sz,
                                        m_iso,
                                        c_iso,
                                        a_iso,
                                        str(st_dev) if st_dev else None,
                                        str(st_ino) if st_ino else None,
                                        None,  # partial_hash
                                        None,  # sha256
                                        1,     # is_accessible
                                        0,     # is_symlink
                                        is_prot,
                                        0,     # is_deleted
                                        scan_now_iso,
                                    )

                                    local_file_buffer.append(row)
                                    d_file_count += 1
                                    d_file_bytes += sz
                                    local_files_count += 1
                                    local_bytes_count += sz

                                    if len(local_file_buffer) >= 2000:
                                        self._write_queue.put(local_file_buffer)
                                        local_file_buffer = []

                                except (PermissionError, OSError) as e:
                                    local_errors += 1
                                    local_err_buffer.append({
                                        "path": entry.path,
                                        "type": "STAT_ERROR",
                                        "msg": str(e),
                                    })

                except (PermissionError, OSError) as e:
                    local_errors += 1
                    is_accessible = False
                    local_err_buffer.append({
                        "path": current_dir,
                        "type": "ACCESS_DENIED" if isinstance(e, PermissionError) else "DIR_ERROR",
                        "msg": str(e),
                    })
                finally:
                    with active_lock:
                        active_workers -= 1
                    dir_queue.task_done()

                local_folder_stats[current_dir] = {
                    "direct_count": d_file_count,
                    "direct_bytes": d_file_bytes,
                    "is_accessible": is_accessible,
                }

            # Flush remaining local buffer
            if local_file_buffer:
                self._write_queue.put(local_file_buffer)

            # Aggregate worker totals
            with self._lock:
                self.files_discovered += local_files_count
                self.files_processed += local_files_count
                self.total_bytes_scanned += local_bytes_count
                self.folders_scanned += local_folders_count
                self.access_errors += local_errors
                self._folder_stats.update(local_folder_stats)
                if local_err_buffer:
                    self._error_buffer.extend(local_err_buffer)

        try:
            # Spawn worker threads
            workers = [
                threading.Thread(target=traversal_worker, name=f"ScannerWorker-{self.session_id}-{i}", daemon=True)
                for i in range(num_workers)
            ]
            for w in workers:
                w.start()

            # Responsive join with throttled event reporting
            while True:
                active_threads = [w for w in workers if w.is_alive()]
                if not active_threads:
                    break
                active_threads[0].join(timeout=0.05)
                now = time.time()
                if now - last_progress_emit >= 0.15:
                    self._emit_progress(self.target_path)
                    last_progress_emit = now

            for w in workers:
                w.join()

            # Signal DB writer that all items are queued and wait for completion
            self._write_queue.put(None)
            writer_thread.join()

            # Flush batched errors if any
            if self._error_buffer:
                with get_db() as session:
                    scan_repo = ScanRepository(session)
                    for err in self._error_buffer[:1000]:  # Cap to prevent unbounded error explosion
                        scan_repo.log_error(self.session_id, err["path"], err["type"], err["msg"])

            # Compute and persist folder index
            if not self._cancel_event.is_set():
                self._finalize_folder_index()
                status = "COMPLETED"
            else:
                status = "CANCELLED"

            with get_db() as session:
                scan_repo = ScanRepository(session)
                scan_repo.update_progress(
                    session_id=self.session_id,
                    files_found=self.files_discovered,
                    folders_found=self.folders_scanned,
                    bytes_scanned=self.total_bytes_scanned,
                    errors_count=self.access_errors,
                    current_folder=self.target_path,
                    percentage=100.0 if status == "COMPLETED" else 0.0,
                )
                scan_repo.complete_session(self.session_id, status=status)

            self._emit_progress(self.target_path, is_completed=True, message=f"Scan {status.lower()} successfully.")

        except Exception as e:
            logger.exception("Scan failed with unexpected error: %s", e)
            self._write_queue.put(None)
            writer_thread.join()
            with get_db() as session:
                scan_repo = ScanRepository(session)
                scan_repo.complete_session(self.session_id, status="FAILED")
            self._emit_progress(self.target_path, is_completed=True, message=f"Scan failed: {str(e)}")

    def _finalize_folder_index(self) -> None:
        """
        Fast folder hierarchy sizing calculation and chunked DBAPI insertion.
        Calculates recursive directory sizes by sorting descending by path depth.
        """
        folder_records = []
        sorted_folders = sorted(
            self._folder_stats.keys(),
            key=lambda p: p.count(os.sep),
            reverse=True,
        )

        recursive_bytes: Dict[str, int] = {}
        recursive_counts: Dict[str, int] = {}
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        for fpath in sorted_folders:
            stat = self._folder_stats[fpath]
            d_bytes = stat["direct_bytes"]
            d_count = stat["direct_count"]

            rec_bytes = d_bytes + recursive_bytes.get(fpath, 0)
            rec_count = d_count + recursive_counts.get(fpath, 0)

            parent = os.path.dirname(fpath)
            if parent and parent != fpath:
                recursive_bytes[parent] = recursive_bytes.get(parent, 0) + rec_bytes
                recursive_counts[parent] = recursive_counts.get(parent, 0) + rec_count

            depth = fpath.count(os.sep)
            is_empty = 1 if (d_count == 0 and rec_count == 0) else 0

            folder_records.append(
                (
                    self.drive_id,
                    self.session_id,
                    fpath,
                    parent if parent != fpath else None,
                    os.path.basename(fpath) or fpath,
                    depth,
                    d_count,
                    d_bytes,
                    rec_count,
                    rec_bytes,
                    is_empty,
                    1 if stat["is_accessible"] else 0,
                    now_iso,
                )
            )

        if folder_records:
            with get_db() as session:
                folder_repo = FolderRepository(session)
                # Chunked bulk insertion in batches of 2500
                chunk_size = 2500
                for i in range(0, len(folder_records), chunk_size):
                    folder_repo.bulk_insert_folders(folder_records[i : i + chunk_size])
