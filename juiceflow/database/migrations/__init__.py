"""Versioned, transactional migrations."""

from importlib import import_module
import logging
import pkgutil
import sqlite3
from juiceflow.database.connection import connect, get_database_path, transaction

logger = logging.getLogger(__name__)
_PACKAGE = __name__


class UnsupportedDatabaseVersionError(RuntimeError):
    """Raised when the database schema is newer than this application supports."""


def _migration_modules():
    modules = []
    for item in pkgutil.iter_modules(__path__):
        if item.name.startswith("v") and item.name[1:5].isdigit():
            modules.append(import_module(f"{_PACKAGE}.{item.name}"))
    return sorted(modules, key=lambda module: module.VERSION)


def run_migrations(database_path=None) -> int:
    """Apply unapplied migrations once, each atomically, and return current version."""
    connection = connect(database_path or get_database_path())
    try:
        migrations = _migration_modules()
        supported_version = max((migration.VERSION for migration in migrations), default=0)
        with transaction(connection, immediate=True):
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT "
                "(strftime('%Y-%m-%dT%H:%M:%fZ','now')))"
            )
            current = connection.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
            if current > supported_version:
                raise UnsupportedDatabaseVersionError(
                    f"Database schema version {current} is newer than supported version {supported_version}"
                )
        for migration in migrations:
            foreign_keys_off = bool(getattr(migration, "FOREIGN_KEYS_OFF", False))
            try:
                if foreign_keys_off:
                    connection.execute("PRAGMA foreign_keys = OFF")
                with transaction(connection, immediate=True):
                    applied = connection.execute(
                        "SELECT 1 FROM schema_migrations WHERE version = ?", (migration.VERSION,)
                    ).fetchone()
                    if applied:
                        continue
                    migration.up(connection)
                    connection.execute(
                        "INSERT INTO schema_migrations(version, name) VALUES (?, ?)",
                        (migration.VERSION, migration.NAME),
                    )
                    if foreign_keys_off:
                        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
                        if violations:
                            raise sqlite3.IntegrityError("migration left foreign key violations")
            except Exception:
                logger.exception("Database migration %s failed", migration.VERSION)
                raise
            finally:
                if foreign_keys_off:
                    connection.execute("PRAGMA foreign_keys = ON")
        row = connection.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
        return int(row[0])
    except Exception:
        logger.exception("Database migration process failed")
        raise
    finally:
        connection.close()
