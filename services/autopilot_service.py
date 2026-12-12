"""
Auto-Pilot Scheduled Maintenance Service
Autonomous background maintenance engine that continuously guards disk headroom,
automatically sweeping low-risk caches and pruning safe empty folders when free space
drops below safety thresholds or on a recurring weekly schedule.
"""

from __future__ import annotations

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Callable
from pathlib import Path

from core.database import get_db
from models.drive import Drive
from engines.cleanup.sweeper_engine import SweeperEngine
from apps.desktop.components.drive_card import format_bytes

logger = logging.getLogger(__name__)

CONFIG_PATH = Path.home() / ".disk_manager" / "autopilot_config.json"


class AutoPilotService:
    """Manages autonomous background disk maintenance rules and execution."""

    DEFAULT_CONFIG = {
        "enabled": True,
        "low_space_threshold_pct": 12,       # Trigger if free space < 12%
        "low_space_threshold_gb": 10,        # Trigger if free space < 10 GB
        "weekly_schedule": True,             # Routine weekly clean
        "clean_temp_files": True,
        "clean_browser_shaders": True,
        "clean_empty_folders": True,
        "notify_user_on_clean": True,
        "last_clean_timestamp": None,
        "last_reclaimed_bytes": 0,
        "total_lifetime_reclaimed_bytes": 0,
        "clean_count": 0,
    }

    @classmethod
    def load_config(cls) -> Dict[str, Any]:
        """Loads persistent autopilot configuration."""
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    merged = dict(cls.DEFAULT_CONFIG)
                    merged.update(cfg)
                    return merged
            except Exception as e:
                logger.warning(f"Could not load autopilot config: {e}")
        return dict(cls.DEFAULT_CONFIG)

    @classmethod
    def save_config(cls, config: Dict[str, Any]) -> None:
        """Saves autopilot configuration to user profile."""
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save autopilot config: {e}")

    @classmethod
    def check_and_run_autopilot(
        cls,
        notify_callback: Optional[Callable[[str, str], None]] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        """
        Evaluates system drives and executes autonomous maintenance if rules are met.
        notify_callback: callable(title, message) for desktop/tray notifications.
        """
        cfg = cls.load_config()
        if not cfg.get("enabled", True) and not force:
            return {"triggered": False, "reason": "Auto-Pilot disabled in settings"}

        should_run = force
        trigger_reason = "Manual Trigger" if force else ""

        # Rule 1: Low disk space trigger on any active drive
        if not should_run:
            with get_db() as session:
                drives = session.query(Drive).all()
                for d in drives:
                    tot = d.total_bytes or 0
                    free = d.free_bytes or 0
                    if tot > 0:
                        free_pct = (free / tot) * 100
                        free_gb = free / (1024 ** 3)
                        if free_pct < cfg.get("low_space_threshold_pct", 12) or free_gb < cfg.get("low_space_threshold_gb", 10):
                            should_run = True
                            trigger_reason = f"Low Space on {d.letter} ({round(free_pct, 1)}% free / {round(free_gb, 1)} GB)"
                            break

        # Rule 2: Routine weekly schedule (if > 7 days since last run)
        if not should_run and cfg.get("weekly_schedule", True):
            last_run_str = cfg.get("last_clean_timestamp")
            if not last_run_str:
                should_run = True
                trigger_reason = "Initial Scheduled Baseline Sweep"
            else:
                try:
                    last_dt = datetime.fromisoformat(last_run_str)
                    if datetime.now() - last_dt > timedelta(days=7):
                        should_run = True
                        trigger_reason = "Routine Weekly Maintenance"
                except Exception:
                    should_run = True
                    trigger_reason = "Scheduled Sweep"

        if not should_run:
            return {"triggered": False, "reason": "Drives healthy, no threshold exceeded."}

        # Execute safe autonomous sweep
        logger.info(f"⚡ Auto-Pilot Maintenance Triggered: {trigger_reason}")
        scan_results = SweeperEngine.scan_all()
        safe_targets = []
        for item in scan_results:
            # Only sweep low-risk safe caches in autonomous background mode
            if item.get("risk_level") == "SAFE" and item.get("exists") and item.get("size_bytes", 0) > 0:
                safe_targets.append(item)

        if not safe_targets:
            return {"triggered": True, "reclaimed_bytes": 0, "reason": "No safe caches found."}

        clean_res = SweeperEngine.clean_selected_targets(safe_targets)
        reclaimed = clean_res.get("total_freed_bytes", 0)

        # Update stats
        cfg["last_clean_timestamp"] = datetime.now().isoformat()
        cfg["last_reclaimed_bytes"] = reclaimed
        cfg["total_lifetime_reclaimed_bytes"] = cfg.get("total_lifetime_reclaimed_bytes", 0) + reclaimed
        cfg["clean_count"] = cfg.get("clean_count", 0) + 1
        cls.save_config(cfg)

        reclaimed_str = format_bytes(reclaimed)
        msg = f"Auto-Pilot safely reclaimed {reclaimed_str} of disk space ({trigger_reason})."
        logger.info(f"Auto-Pilot result: {msg}")

        if notify_callback and cfg.get("notify_user_on_clean", True):
            notify_callback("⚡ Auto-Pilot Disk Maintenance", msg)

        return {
            "triggered": True,
            "reclaimed_bytes": reclaimed,
            "formatted_reclaimed": reclaimed_str,
            "reason": trigger_reason,
            "items_cleaned_count": len(safe_targets),
        }
