"""
Visual Similar Photo Finder Engine
Detects duplicate, resized, and visually similar photos using fast perceptual Difference Hashing (dHash)
without heavy external dependencies. Compares resolutions and recommends keeping the highest quality image.
"""

from __future__ import annotations

import os
import logging
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional, Tuple, Callable

try:
    from PIL import Image
    HAS_PIL = True
except (ImportError, ModuleNotFoundError):
    Image = None
    HAS_PIL = False

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}


@dataclass
class PhotoMetadata:
    path: str
    filename: str
    size_bytes: int
    width: int
    height: int
    megapixels: float
    modified_timestamp: float
    dhash: int
    is_keeper: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_dhash(image_path: str, hash_size: int = 8) -> Optional[Tuple[int, int, int]]:
    """
    Computes a 64-bit perceptual difference hash (dHash) and retrieves image dimensions.
    Returns (dhash_int, width, height) or None on failure.
    """
    if not HAS_PIL or Image is None:
        logger.warning(f"PIL/Pillow is not available; skipping dHash for {image_path}")
        return None
    try:
        with Image.open(image_path) as img:
            w, h = img.size
            # Convert to grayscale and resize to (hash_size + 1, hash_size)
            resized = img.convert("L").resize(
                (hash_size + 1, hash_size),
                Image.Resampling.BILINEAR if hasattr(Image, "Resampling") else Image.BILINEAR,
            )
            if hasattr(resized, "get_flattened_data"):
                pixels = list(resized.get_flattened_data())
            else:
                pixels = list(resized.getdata())

            decimal_val = 0
            bit_idx = 0
            row_stride = hash_size + 1
            for row in range(hash_size):
                row_offset = row * row_stride
                for col in range(hash_size):
                    left = pixels[row_offset + col]
                    right = pixels[row_offset + col + 1]
                    if left > right:
                        decimal_val |= 1 << bit_idx
                    bit_idx += 1

            return decimal_val, w, h
    except Exception as e:
        logger.debug(f"Failed to compute dHash for {image_path}: {e}")
        return None


def hamming_distance(hash1: int, hash2: int) -> int:
    """Calculates bitwise Hamming distance between two 64-bit hashes."""
    return bin(hash1 ^ hash2).count("1")


class SimilarPhotoFinder:
    """
    Finds visually near-identical or scaled versions of photos across directories.
    """

    @classmethod
    def scan_directory(
        cls,
        target_dir: str,
        max_distance: int = 6,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Scans target directory recursively for photos and groups visually similar images.
        max_distance: Hamming distance threshold (0=identical, <=6=visually similar, <=10=same scene).
        """
        if not os.path.exists(target_dir) or not os.path.isdir(target_dir):
            return {"groups": [], "total_similar_photos": 0, "reclaimable_bytes": 0}

        # 1. Discover image files
        image_files: List[str] = []
        for root, _, files in os.walk(target_dir):
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in SUPPORTED_IMAGE_EXTS:
                    image_files.append(os.path.join(root, f))

        total_files = len(image_files)
        if total_files < 2:
            return {"groups": [], "total_similar_photos": 0, "reclaimable_bytes": 0}

        # 2. Extract hashes and metadata
        photos: List[PhotoMetadata] = []
        for i, path in enumerate(image_files):
            if progress_callback and i % 20 == 0:
                progress_callback(i, total_files, f"Analyzing photo {i}/{total_files}...")

            res = compute_dhash(path)
            if not res:
                continue

            dhash, w, h = res
            try:
                stat = os.stat(path)
                sz = stat.st_size
                mtime = stat.st_mtime
            except OSError:
                continue

            mp = round((w * h) / 1_000_000.0, 2)
            photos.append(
                PhotoMetadata(
                    path=path,
                    filename=os.path.basename(path),
                    size_bytes=sz,
                    width=w,
                    height=h,
                    megapixels=mp,
                    modified_timestamp=mtime,
                    dhash=dhash,
                )
            )

        # 3. Cluster similar photos using Union-Find / graph components
        n = len(photos)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i, j):
            root_i = find(i)
            root_j = find(j)
            if root_i != root_j:
                parent[root_j] = root_i

        for i in range(n):
            hash_i = photos[i].dhash
            for j in range(i + 1, n):
                dist = hamming_distance(hash_i, photos[j].dhash)
                if dist <= max_distance:
                    union(i, j)

        # 4. Group by connected component
        clusters: Dict[int, List[PhotoMetadata]] = {}
        for i in range(n):
            root = find(i)
            clusters.setdefault(root, []).append(photos[i])

        groups = []
        total_similar = 0
        total_reclaimable = 0

        for root, cluster in clusters.items():
            if len(cluster) < 2:
                continue

            # Sort cluster: highest resolution first, then highest filesize
            cluster.sort(key=lambda p: (p.width * p.height, p.size_bytes), reverse=True)

            keeper = cluster[0]
            keeper.is_keeper = True
            duplicates = cluster[1:]

            group_reclaimable = sum(d.size_bytes for d in duplicates)
            total_reclaimable += group_reclaimable
            total_similar += len(cluster)

            groups.append({
                "group_id": root,
                "keeper": keeper.to_dict(),
                "duplicates": [d.to_dict() for d in duplicates],
                "count": len(cluster),
                "reclaimable_bytes": group_reclaimable,
            })

        # Sort groups by reclaimable bytes descending
        groups.sort(key=lambda g: g["reclaimable_bytes"], reverse=True)

        return {
            "groups": groups,
            "total_similar_photos": total_similar,
            "reclaimable_bytes": total_reclaimable,
            "scanned_files_count": total_files,
        }
