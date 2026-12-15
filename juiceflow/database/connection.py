"""SQLite connection and transaction management."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import logging
from typing import Iterator


DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "juiceflow.sqlite3"
logger = logging.getLogger(__name__)


def _log_cleanup_failure(action: str, error: BaseException, original: BaseException | None = None) -> None:
    original_text = f" while preserving {type(original).__name__}: {original}" if original else ""
    logger.error(
        "SQLite transaction cleanup failed during %s%s",
        action,
        original_text,
        exc_info=(type(error), error, error.__traceback__),
    )


def _rollback_preserving_error(connection: sqlite3.Connection, original: BaseException) -> None:
    try:
        if connection.in_transaction:
            connection.rollback()
    except BaseException as cleanup_error:
        _log_cleanup_failure("rollback", cleanup_error, original)


def get_database_path() -> Path:
    configured = os.environ.get("JUICEFLOW_DB_PATH")
    return Path(configured).expanduser() if configured else DEFAULT_DB_PATH


def connect(database_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection; callers own and must close it."""
    path = Path(database_path) if database_path is not None else get_database_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection
    except BaseException as original:
        try:
            connection.close()
        except BaseException as cleanup_error:
            _log_cleanup_failure("connection close after setup failure", cleanup_error, original)
        raise


@contextmanager
def transaction(connection: sqlite3.Connection, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
    """Run a transaction and guarantee rollback on any failure, including commit errors."""
    if connection.in_transaction:
        savepoint = "juiceflow_nested_transaction"
        connection.execute(f"SAVEPOINT {savepoint}")
        try:
            yield connection
            connection.execute(f"RELEASE SAVEPOINT {savepoint}")
        except BaseException as original:
            for statement in (f"ROLLBACK TO SAVEPOINT {savepoint}", f"RELEASE SAVEPOINT {savepoint}"):
                try:
                    connection.execute(statement)
                except BaseException as cleanup_error:
                    _log_cleanup_failure(statement, cleanup_error, original)
            raise
        return
    connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    try:
        yield connection
        connection.commit()
    except BaseException as original:
        _rollback_preserving_error(connection, original)
        raise
