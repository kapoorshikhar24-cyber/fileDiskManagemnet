import sqlite3
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.config import settings

db_path = settings.db_path
size_before = os.path.getsize(db_path) / (1024*1024)
print(f"Current DB size: {size_before:.2f} MB")

conn = sqlite3.connect(db_path)
cur = conn.cursor()

redundant_extra = [
    "ix_files_drive_id",
    "ix_files_modified_time",
    "idx_file_drive_size",
]

for idx in redundant_extra:
    try:
        cur.execute(f"DROP INDEX IF EXISTS {idx}")
        print(f"  Dropped {idx}")
    except Exception as e:
        print(f"  Error dropping {idx}: {e}")

conn.commit()
print("Running VACUUM...")
cur.execute("VACUUM")
conn.commit()
conn.close()

size_after = os.path.getsize(db_path) / (1024*1024)
print(f"New DB size after VACUUM: {size_after:.2f} MB")
print(f"Additional space saved: {size_before - size_after:.2f} MB")

