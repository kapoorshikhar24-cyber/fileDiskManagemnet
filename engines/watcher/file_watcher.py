"""
Real-Time File Watcher Engine
Uses watchdog to monitor Windows filesystem events and automatically synchronize
file records, folder sizes, and disk metrics in SQLite.
Features event debouncing to eliminate redundant I/O during rapid write bursts.
"""

from __future__ import annotations

import os
import time
import logging
import threading
from typing import Dict, Set, List, Tuple, Optional
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent

from core.config import settings
from core.database import get_db
from core.datetime_utils import utc_now_naive, to_naive_datetime
from core.security import SecurityValidator
from engines.storage_analytics.analytics import StorageAnalyticsEngine
from engines.watcher.record_updater import RecordUpdaterEngine, get_category_for_ext
from repositories.file_repository import FileRepository
from repositories.folder_repository import FolderRepository
from repositories.drive_repository import DriveRepository

logger = logging.getLogger(__name__)


class FileRecordEventHandler(FileSystemEventHandler):
    """
    Receives filesystem notifications from watchdog and queues them for debounced
    batch processing into SQLite.
    """

    def __init__(self, debounce_delay: float = 0.3):
        super().__init__()
        self.debounce_delay = debounce_delay
        self._events_lock = threading.Lock()
        # Map: path -> (event_type: 'UPSERT'|'DELETE', timestamp, Optional[new_path])
        self._pending_events: Dict[str, Tuple[str, float, Optional[str]]] = {}

    def _should_ignore(self, path: str) -> bool:
        """Determines if the path should be ignored (internal DB, protected paths, temp)."""
        if not path:
            return True
        norm = os.path.normcase(os.path.abspath(path))
        # Ignore our own database and runtime files
        db_base = os.path.normcase(os.path.abspath(str(settings.base_data_dir)))
        if norm.startswith(db_base):
            return True
        # Ignore Windows protected system directories
        if SecurityValidator.is_protected_directory(path):
            return True
        # Ignore SQLite transient files
        if norm.endswith(".db-wal") or norm.endswith(".db-shm") or norm.endswith(".db-journal"):
            return True
        return False

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory or self._should_ignore(event.src_path):
            return
        p = os.path.abspath(event.src_path)
        with self._events_lock:
            self._pending_events[p] = ("UPSERT", time.time(), None)

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory or self._should_ignore(event.src_path):
            return
        p = os.path.abspath(event.src_path)
        with self._events_lock:
            self._pending_events[p] = ("UPSERT", time.time(), None)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if event.is_directory or self._should_ignore(event.src_path):
            return
        p = os.path.abspath(event.src_path)
        with self._events_lock:
            self._pending_events[p] = ("DELETE", time.time(), None)

    def on_moved(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        src = os.path.abspath(event.src_path)
        dest = os.path.abspath(event.dest_path)
        src_ignore = self._should_ignore(src)
        dest_ignore = self._should_ignore(dest)
        if src_ignore and dest_ignore:
            return

        with self._events_lock:
            if not src_ignore and dest_ignore:
                self._pending_events[src] = ("DELETE", time.time(), None)
            elif src_ignore and not dest_ignore:
                self._pending_events[dest] = ("UPSERT", time.time(), None)
            else:
                self._pending_events[src] = ("MOVE", time.time(), dest)

    def get_due_events(self) -> List[Tuple[str, str, Optional[str]]]:
        """Collects events that have remained unchanged past the debounce window."""
        now = time.time()
        due: List[Tuple[str, str, Optional[str]]] = []
        with self._events_lock:
            keys_to_remove = []
            for path, (op, ts, dest) in self._pending_events.items():
                if now - ts >= self.debounce_delay:
                    due.append((path, op, dest))
                    keys_to_remove.append(path)
            for k in keys_to_remove:
                del self._pending_events[k]
        return due


class FileWatcherManager:
    """
    Central service managing the watchdog Observer and the debounced database
    auto-update consumer thread.
    """

    _observer: Optional[Observer] = None
    _event_handler: Optional[FileRecordEventHandler] = None
    _worker_thread: Optional[threading.Thread] = None
    _stop_event = threading.Event()
    _lock = threading.Lock()
    _watched_watches: Dict[str, Any] = {}
    _processed_count: int = 0

    @classmethod
    def start(cls) -> None:
        """Starts the observer and debouncer background thread."""
        with cls._lock:
            if cls._observer and cls._observer.is_alive():
                return

            cls._stop_event.clear()
            cls._event_handler = FileRecordEventHandler(debounce_delay=0.3)
            cls._observer = Observer()
            cls._watched_watches.clear()

            cls._worker_thread = threading.Thread(
                target=cls._debounced_writer_worker,
                name="FileWatcher-Debouncer",
                daemon=True,
            )
            cls._worker_thread.start()
            cls._observer.start()
            logger.info("FileWatcherManager started successfully.")

    @classmethod
    def stop(cls) -> None:
        """Stops the observer and worker thread gracefully."""
        with cls._lock:
            cls._stop_event.set()
            if cls._observer:
                try:
                    cls._observer.stop()
                    cls._observer.join(timeout=3.0)
                except Exception as e:
                    logger.debug("Error stopping watchdog observer: %s", e)
                cls._observer = None

            if cls._worker_thread and cls._worker_thread.is_alive():
                cls._worker_thread.join(timeout=2.0)
                cls._worker_thread = None

            cls._watched_watches.clear()
            logger.info("FileWatcherManager stopped.")

    @classmethod
    def is_running(cls) -> bool:
        return cls._observer is not None and cls._observer.is_alive()

    @classmethod
    def add_watch(cls, target_path: str, recursive: bool = True) -> bool:
        """Registers a directory to be watched for real-time automatic record updates."""
        norm_path = os.path.abspath(target_path)
        if not os.path.exists(norm_path) or not os.path.isdir(norm_path):
            return False

        if SecurityValidator.is_protected_directory(norm_path):
            logger.info("Skipping watch registration on protected path: %s", norm_path)
            return False

        cls.start()

        with cls._lock:
            if norm_path in cls._watched_watches:
                return True
            try:
                watch = cls._observer.schedule(
                    cls._event_handler,
                    path=norm_path,
                    recursive=recursive,
                )
                cls._watched_watches[norm_path] = watch
                logger.info("Registered file watcher for path: %s (recursive=%s)", norm_path, recursive)
                return True
            except Exception as e:
                logger.warning("Could not watch path %s: %s", norm_path, e)
                return False

    @classmethod
    def remove_watch(cls, target_path: str) -> bool:
        """Stops watching a directory."""
        norm_path = os.path.abspath(target_path)
        with cls._lock:
            watch = cls._watched_watches.pop(norm_path, None)
            if watch and cls._observer:
                try:
                    cls._observer.unschedule(watch)
                    logger.info("Unscheduled file watcher for: %s", norm_path)
                    return True
                except Exception as e:
                    logger.warning("Error unscheduling watch for %s: %s", norm_path, e)
        return False

    @classmethod
    def get_watched_paths(cls) -> List[str]:
        with cls._lock:
            return list(cls._watched_watches.keys())

    @classmethod
    def get_processed_count(cls) -> int:
        return cls._processed_count

    @classmethod
    def _debounced_writer_worker(cls) -> None:
        """
        Background consumer loop that pulls debounced events and applies
        atomic updates to SQLite file records and folder metrics.
        """
        while not cls._stop_event.is_set():
            time.sleep(0.15)
            if not cls._event_handler:
                continue

            events = cls._event_handler.get_due_events()
            if not events:
                continue

            try:
                cls._process_batch_events(events)
            except Exception as e:
                logger.error("Error processing debounced file watcher events: %s", e)

    @classmethod
    def _process_batch_events(cls, events: List[Tuple[str, str, Optional[str]]]) -> None:
        """Applies a batch of filesystem events to database records."""
        with get_db() as session:
            file_repo = FileRepository(session)
            folder_repo = FolderRepository(session)
            drive_repo = DriveRepository(session)

            drive_cache: Dict[str, int] = {}
            modified_any = False

            for fpath, op, dest_path in events:
                try:
                    # Resolve drive id
                    letter = fpath.split(os.sep)[0].upper()
                    if not letter.endswith(":"):
                        letter += ":"
                    if letter not in drive_cache:
                        drive = drive_repo.get_by_letter(letter)
                        drive_cache[letter] = drive.id if drive else 1
                    drive_id = drive_cache[letter]

                    if op == "UPSERT":
                        if os.path.exists(fpath):
                            try:
                                st = os.stat(fpath)
                                fname = os.path.basename(fpath)
                                pfolder = os.path.dirname(fpath)
                                dot_pos = fname.rfind(".")
                                ext = fname[dot_pos + 1:].lower() if dot_pos > 0 else ""
                                cat = get_category_for_ext(ext)
                                is_prot, _ = SecurityValidator.is_protected_path(fpath)

                                old_rec = file_repo.get_by_path(fpath)
                                old_size = old_rec.size_bytes if old_rec and not old_rec.is_deleted else 0
                                delta_bytes = st.st_size - old_size
                                delta_count = 0 if old_rec and not old_rec.is_deleted else 1

                                file_repo.upsert_file({
                                    "path": fpath,
                                    "drive_id": drive_id,
                                    "parent_folder": pfolder,
                                    "filename": fname,
                                    "extension": ext,
                                    "category": cat,
                                    "size_bytes": st.st_size,
                                    "allocated_size_bytes": st.st_size,
                                    "modified_time": to_naive_datetime(st.st_mtime),
                                    "created_time": to_naive_datetime(st.st_ctime),
                                    "accessed_time": to_naive_datetime(st.st_atime),
                                    "is_protected": is_prot,
                                    "is_accessible": True,
                                })

                                folder_repo.adjust_folder_metrics(
                                    folder_path=pfolder,
                                    delta_bytes=delta_bytes,
                                    delta_count=delta_count,
                                    drive_id=drive_id,
                                )
                                modified_any = True
                                cls._processed_count += 1
                            except (PermissionError, OSError):
                                pass
                        else:
                            # File deleted in the meantime
                            rec = file_repo.mark_deleted_by_path(fpath)
                            if rec:
                                folder_repo.adjust_folder_metrics(
                                    folder_path=rec.parent_folder,
                                    delta_bytes=-rec.size_bytes,
                                    delta_count=-1,
                                    drive_id=drive_id,
                                )
                                modified_any = True
                                cls._processed_count += 1

                    elif op == "DELETE":
                        rec = file_repo.mark_deleted_by_path(fpath)
                        if rec:
                            folder_repo.adjust_folder_metrics(
                                folder_path=rec.parent_folder,
                                delta_bytes=-rec.size_bytes,
                                delta_count=-1,
                                drive_id=drive_id,
                            )
                            modified_any = True
                            cls._processed_count += 1

                    elif op == "MOVE" and dest_path:
                        fname = os.path.basename(dest_path)
                        pfolder = os.path.dirname(dest_path)
                        dot_pos = fname.rfind(".")
                        ext = fname[dot_pos + 1:].lower() if dot_pos > 0 else ""
                        cat = get_category_for_ext(ext)

                        old_rec = file_repo.get_by_path(fpath)
                        old_pfolder = old_rec.parent_folder if old_rec else os.path.dirname(fpath)
                        sz = old_rec.size_bytes if old_rec else 0

                        file_repo.rename_file(
                            old_path=fpath,
                            new_path=dest_path,
                            new_filename=fname,
                            new_parent=pfolder,
                            new_ext=ext,
                            new_cat=cat,
                        )

                        # Adjust old and new folders
                        if old_pfolder != pfolder:
                            folder_repo.adjust_folder_metrics(
                                folder_path=old_pfolder,
                                delta_bytes=-sz,
                                delta_count=-1,
                                drive_id=drive_id,
                            )
                            folder_repo.adjust_folder_metrics(
                                folder_path=pfolder,
                                delta_bytes=sz,
                                delta_count=1,
                                drive_id=drive_id,
                            )

                        modified_any = True
                        cls._processed_count += 1

                except Exception as e:
                    logger.debug("Error in batch item processing %s: %s", fpath, e)

        if modified_any:
            StorageAnalyticsEngine.invalidate_cache()
