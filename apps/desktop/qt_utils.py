"""
Qt Thread Lifecycle & Global Stability Utilities
Prevents "QThread: Destroyed while thread is still running" C++ crashes and
installs global Python/thread/fault exception hooks with rotating file logging.
"""

from __future__ import annotations

import faulthandler
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading
from typing import Set

from PySide6.QtCore import QThread

logger = logging.getLogger(__name__)

_ACTIVE_WORKERS: Set[QThread] = set()
_WORKERS_LOCK = threading.Lock()
_FAULT_LOG_HANDLE = None


def install_global_exception_handlers(log_dir: Path) -> None:
    """Configures rotating app logging, faulthandler, and uncaught exception hooks."""
    global _FAULT_LOG_HANDLE
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        app_log = log_dir / "app.log"
        crash_log = log_dir / "crash.log"

        root_logger = logging.getLogger()
        if not any(isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
            handler = RotatingFileHandler(
                app_log, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            root_logger.addHandler(handler)
            if root_logger.level == logging.NOTSET:
                root_logger.setLevel(logging.INFO)

        if _FAULT_LOG_HANDLE is None:
            _FAULT_LOG_HANDLE = open(crash_log, "a", encoding="utf-8")
            faulthandler.enable(file=_FAULT_LOG_HANDLE, all_threads=True)
    except Exception:
        pass

    def _sys_excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Uncaught main-thread exception", exc_info=(exc_type, exc_value, exc_tb))

    def _threading_excepthook(args):
        logger.critical(
            "Uncaught background-thread exception in %s",
            getattr(args.thread, "name", "unknown"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = _sys_excepthook
    threading.excepthook = _threading_excepthook


def start_worker(worker: QThread) -> QThread:
    """
    Starts a QThread while holding a strong reference until its finished signal fires.
    Prevents premature garbage collection and C++ QThread destruction crashes.
    """
    with _WORKERS_LOCK:
        _ACTIVE_WORKERS.add(worker)

    def _release(w: QThread = worker) -> None:
        with _WORKERS_LOCK:
            _ACTIVE_WORKERS.discard(w)

    worker.finished.connect(_release)
    worker.start()
    return worker


def shutdown_all_workers(timeout_ms: int = 3000) -> bool:
    """
    Requests interruption and waits for all active QThreads before exit.
    Returns True if all workers finished cleanly, False if any are still running.
    """
    with _WORKERS_LOCK:
        workers = list(_ACTIVE_WORKERS)

    for w in workers:
        try:
            if w.isRunning():
                if hasattr(w, "cancel"):
                    try:
                        w.cancel()
                    except Exception:
                        pass
                w.requestInterruption()
        except RuntimeError:
            pass

    still_running = False
    for w in workers:
        try:
            if w.isRunning():
                if not w.wait(timeout_ms):
                    try:
                        w.terminate()
                        if not w.wait(500):
                            still_running = True
                    except Exception:
                        still_running = True
        except RuntimeError:
            pass

    if not still_running:
        with _WORKERS_LOCK:
            _ACTIVE_WORKERS.clear()
    return not still_running
