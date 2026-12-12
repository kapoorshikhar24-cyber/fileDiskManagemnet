"""
Real-Time Disk Benchmark & IOPS Profiler
Safely measures Sequential Read, Sequential Write, and Random 4K IOPS
using temporary non-destructive test blocks.
"""

from __future__ import annotations

import os
import time
import random
import logging
from pathlib import Path
from typing import Dict, Any, Callable, Optional

logger = logging.getLogger(__name__)


class DiskBenchmarkEngine:
    """Performs non-destructive storage speed benchmarks on mounted drives."""

    @classmethod
    def run_benchmark(
        cls,
        target_dir: str,
        test_size_mb: int = 64,
        random_ops_count: int = 500,
        progress_cb: Optional[Callable[[str, int], None]] = None,
    ) -> Dict[str, Any]:
        """
        Executes standard sequential and 4K random read/write benchmark.
        target_dir: Directory where the temporary test file will be written and measured.
        """
        clean_dir = os.path.abspath(target_dir)
        if not os.path.exists(clean_dir):
            os.makedirs(clean_dir, exist_ok=True)

        temp_file = os.path.join(clean_dir, f"_benchmark_test_{int(time.time())}.tmp")
        block_size_seq = 1024 * 1024  # 1 MB blocks
        total_seq_bytes = test_size_mb * 1024 * 1024
        sample_1mb = os.urandom(block_size_seq)

        block_size_4k = 4096  # 4 KB blocks
        sample_4k = os.urandom(block_size_4k)

        results = {
            "seq_write_mbs": 0.0,
            "seq_read_mbs": 0.0,
            "rand_write_4k_iops": 0,
            "rand_write_4k_mbs": 0.0,
            "rand_read_4k_iops": 0,
            "rand_read_4k_mbs": 0.0,
            "drive_tier": "Unknown",
            "test_size_mb": test_size_mb,
        }

        try:
            # 1. Sequential Write Test
            if progress_cb:
                progress_cb("Testing Sequential Write...", 15)
            t_start = time.perf_counter()
            with open(temp_file, "wb") as f:
                for _ in range(test_size_mb):
                    f.write(sample_1mb)
                f.flush()
                os.fsync(f.fileno())
            t_write = max(0.001, time.perf_counter() - t_start)
            results["seq_write_mbs"] = round((total_seq_bytes / (1024 * 1024)) / t_write, 1)

            # 2. Sequential Read Test
            if progress_cb:
                progress_cb("Testing Sequential Read...", 40)
            t_start = time.perf_counter()
            read_bytes = 0
            with open(temp_file, "rb") as f:
                while True:
                    chunk = f.read(block_size_seq)
                    if not chunk:
                        break
                    read_bytes += len(chunk)
            t_read = max(0.001, time.perf_counter() - t_start)
            results["seq_read_mbs"] = round((read_bytes / (1024 * 1024)) / t_read, 1)

            # 3. Random 4K Write Test
            if progress_cb:
                progress_cb("Testing Random 4K Write...", 65)
            max_offset = max(0, total_seq_bytes - block_size_4k)
            t_start = time.perf_counter()
            with open(temp_file, "r+b") as f:
                for _ in range(random_ops_count):
                    offset = (random.randint(0, max_offset // block_size_4k)) * block_size_4k
                    f.seek(offset)
                    f.write(sample_4k)
                f.flush()
                os.fsync(f.fileno())
            t_rand_w = max(0.001, time.perf_counter() - t_start)
            results["rand_write_4k_iops"] = int(random_ops_count / t_rand_w)
            results["rand_write_4k_mbs"] = round((random_ops_count * block_size_4k / (1024 * 1024)) / t_rand_w, 2)

            # 4. Random 4K Read Test
            if progress_cb:
                progress_cb("Testing Random 4K Read...", 90)
            t_start = time.perf_counter()
            with open(temp_file, "rb") as f:
                for _ in range(random_ops_count):
                    offset = (random.randint(0, max_offset // block_size_4k)) * block_size_4k
                    f.seek(offset)
                    _ = f.read(block_size_4k)
            t_rand_r = max(0.001, time.perf_counter() - t_start)
            results["rand_read_4k_iops"] = int(random_ops_count / t_rand_r)
            results["rand_read_4k_mbs"] = round((random_ops_count * block_size_4k / (1024 * 1024)) / t_rand_r, 2)

            # Tier classification
            r_seq = results["seq_read_mbs"]
            if r_seq > 3000:
                results["drive_tier"] = "Ultra-Fast PCIe 4.0/5.0 NVMe SSD"
            elif r_seq > 1500:
                results["drive_tier"] = "Fast PCIe 3.0 NVMe SSD"
            elif r_seq > 450:
                results["drive_tier"] = "Standard SATA 3.0 SSD"
            elif r_seq > 100:
                results["drive_tier"] = "High-Performance 7200 RPM HDD"
            else:
                results["drive_tier"] = "Legacy / Removable Storage Drive"

            if progress_cb:
                progress_cb("Benchmark Completed", 100)

        except Exception as e:
            logger.error("Benchmark failed on %s: %s", target_dir, e)
            results["error"] = str(e)
        finally:
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass

        return results
