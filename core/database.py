"""
Windows Drive Space Manager - Database Configuration
SQLite engine with WAL mode, memory-mapped I/O, optimized caching, and SQLAlchemy connection management.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from core.config import settings

logger = logging.getLogger(__name__)

# Ensure database directory exists
settings.database_dir.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{settings.db_path}"

from sqlalchemy.pool import NullPool

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30.0},
    echo=False,
    poolclass=NullPool,
)

# Apply SQLite performance optimizations on every connection
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA cache_size=-64000;")       # 64 MB RAM cache
    cursor.execute("PRAGMA mmap_size=268435456;")     # 256 MB memory-mapped I/O
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA temp_store=MEMORY;")
    cursor.execute("PRAGMA busy_timeout=30000;")       # 30-second timeout to prevent SQLite lockouts
    cursor.execute("PRAGMA wal_autocheckpoint=1000;")
    cursor.execute("PRAGMA threads=4;")               # Multi-threaded SQLite query processing
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def init_db() -> None:
    """Initializes tables and indexes with high-performance covering indexes."""
    import models  # Ensure all models are registered
    Base.metadata.create_all(bind=engine)

    # Lightweight schema migrations for existing installations
    try:
        with engine.connect() as conn:
            try:
                conn.exec_driver_sql("ALTER TABLE storage_snapshots ADD COLUMN label VARCHAR(255) DEFAULT '';")
                conn.commit()
            except Exception:
                pass
    except Exception:
        pass

    # Ensure covering indexes exist for high-speed sub-millisecond queries
    try:
        with engine.connect() as conn:
            # Remove legacy redundant duplicate indexes to keep database compact
            legacy_redundant = [
                "idx_files_category_deleted_size",
                "ix_files_category",
                "ix_files_volume_id",
                "ix_files_file_id",
                "ix_files_parent_folder",
                "ix_files_size_bytes",
                "idx_folder_parent_path",
                "ix_files_drive_id",
                "ix_files_modified_time",
                "idx_file_drive_size",
                "idx_file_category_size",
            ]
            for idx_name in legacy_redundant:
                try:
                    conn.exec_driver_sql(f"DROP INDEX IF EXISTS {idx_name};")
                except Exception:
                    pass

            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_file_cat_del_size ON files (is_deleted, category, size_bytes);")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_file_del_size ON files (is_deleted, size_bytes);")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_file_del_drive_size ON files (is_deleted, drive_id, size_bytes);")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_file_del_parent ON files (is_deleted, parent_folder);")
            conn.exec_driver_sql("PRAGMA optimize;")
            conn.commit()
    except Exception as e:
        logger.debug("Index optimization notice: %s", e)

    logger.info("Database initialized successfully at %s", settings.db_path)


@contextmanager
def get_db(max_retries: int = 5, retry_delay: float = 0.12) -> Generator[Session, None, None]:
    """
    Context manager for obtaining a transactional database session.
    Includes automatic retry on SQLite busy/locked conditions for maximum concurrent stability.
    """
    import time
    from sqlalchemy.exc import OperationalError

    for attempt in range(max_retries):
        session = SessionLocal()
        try:
            yield session
            session.commit()
            return
        except OperationalError as e:
            session.rollback()
            err_str = str(e).lower()
            if ("locked" in err_str or "busy" in err_str) and attempt < max_retries - 1:
                time.sleep(retry_delay * (attempt + 1))
                continue
            raise
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
