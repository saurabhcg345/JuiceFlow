import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from types import SimpleNamespace
import time

import pytest

from juiceflow.database.connection import connect, transaction
from juiceflow.database.migrations import UnsupportedDatabaseVersionError, run_migrations


def test_foreign_keys_enabled_for_every_connection(database_path):
    connection = connect(database_path)
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


def test_migrations_are_repeatable_and_versioned(database_path):
    assert run_migrations(database_path) == 10
    assert run_migrations(database_path) == 10
    connection = connect(database_path)
    try:
        assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 10
        assert connection.execute("SELECT COUNT(*) FROM app_settings").fetchone()[0] == 5
    finally:
        connection.close()


def test_v1_to_v2_upgrade_preserves_custom_settings(tmp_path, monkeypatch):
    import juiceflow.database.migrations as migrations
    from juiceflow.database.migrations import v0001_initial_settings, v0002_catalog_and_suppliers
    from juiceflow.database.repositories import SettingsRepository
    from juiceflow.services.settings import SettingsService, ShopConfiguration

    database_path = tmp_path / "v1-upgrade.sqlite3"
    monkeypatch.setattr(migrations, "_migration_modules", lambda: [v0001_initial_settings])
    assert run_migrations(database_path) == 1
    SettingsService(SettingsRepository(database_path)).save_shop_configuration(
        ShopConfiguration("Custom Shop", "+91 98765 43210", "Market Street", "USD", "UTC")
    )
    before = SettingsRepository(database_path).get_all()
    monkeypatch.setattr(migrations, "_migration_modules", lambda: [v0001_initial_settings, v0002_catalog_and_suppliers])
    assert run_migrations(database_path) == 2
    assert SettingsRepository(database_path).get_all() == before
    connection = connect(database_path)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"categories", "products", "suppliers"} <= tables
    finally:
        connection.close()


def test_foreign_key_violation_is_enforced(db_connection):
    db_connection.execute("CREATE TABLE parent(id INTEGER PRIMARY KEY)")
    db_connection.execute("CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))")
    with pytest.raises(sqlite3.IntegrityError):
        db_connection.execute("INSERT INTO child(parent_id) VALUES (?)", (99,))


def test_transaction_rolls_back_on_error(db_connection):
    with pytest.raises(RuntimeError):
        with transaction(db_connection):
            db_connection.execute("INSERT INTO app_settings(key,value) VALUES (?,?)", ("temporary", "x"))
            raise RuntimeError("trigger rollback")
    assert db_connection.execute("SELECT 1 FROM app_settings WHERE key=?", ("temporary",)).fetchone() is None


def test_nested_transaction_uses_savepoint(db_connection):
    with transaction(db_connection):
        db_connection.execute("INSERT INTO app_settings(key,value) VALUES (?,?)", ("outer", "yes"))
        with pytest.raises(ValueError):
            with transaction(db_connection):
                db_connection.execute("INSERT INTO app_settings(key,value) VALUES (?,?)", ("inner", "no"))
                raise ValueError("rollback nested work")
    keys = {row[0] for row in db_connection.execute("SELECT key FROM app_settings")}
    assert "outer" in keys and "inner" not in keys


def test_failed_migration_rolls_back_schema_and_version(database_path, monkeypatch, caplog):
    import juiceflow.database.migrations as migrations

    def failing_up(connection):
        connection.execute("CREATE TABLE migration_partial(id INTEGER PRIMARY KEY)")
        raise RuntimeError("deliberate migration failure")

    monkeypatch.setattr(migrations, "_migration_modules", lambda: [
        SimpleNamespace(VERSION=11, NAME="failing_test", up=failing_up)
    ])
    with pytest.raises(RuntimeError, match="deliberate migration failure"):
        run_migrations(database_path)
    connection = connect(database_path)
    try:
        assert connection.execute("SELECT 1 FROM sqlite_master WHERE name=?", ("migration_partial",)).fetchone() is None
        assert connection.execute("SELECT 1 FROM schema_migrations WHERE version=?", (11,)).fetchone() is None
    finally:
        connection.close()
    assert "failing_test" in caplog.text or "migration 11" in caplog.text


def test_newer_database_schema_is_rejected(database_path):
    connection = connect(database_path)
    try:
        connection.execute("INSERT INTO schema_migrations(version,name) VALUES (?,?)", (99, "future"))
    finally:
        connection.close()
    with pytest.raises(UnsupportedDatabaseVersionError):
        run_migrations(database_path)


def test_concurrent_migration_attempts_apply_migration_once(tmp_path, monkeypatch):
    import juiceflow.database.migrations as migrations

    path = tmp_path / "concurrent.sqlite3"
    calls = 0
    lock = Lock()

    def up(connection):
        nonlocal calls
        with lock:
            calls += 1
        time.sleep(0.1)
        connection.execute("CREATE TABLE concurrent_probe(id INTEGER PRIMARY KEY)")

    monkeypatch.setattr(migrations, "_migration_modules", lambda: [
        SimpleNamespace(VERSION=1, NAME="concurrent_test", up=up)
    ])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run_migrations(path), range(2)))
    assert results == [1, 1]
    assert calls == 1


def test_connection_is_closed_when_pragma_setup_fails(tmp_path, monkeypatch):
    class FailingConnection:
        closed = False
        row_factory = None

        def execute(self, _statement):
            raise sqlite3.OperationalError("pragma failed")

        def close(self):
            self.closed = True

    failed = FailingConnection()
    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: failed)
    with pytest.raises(sqlite3.OperationalError, match="pragma failed"):
        connect(tmp_path / "connect.sqlite3")
    assert failed.closed


def test_nested_cleanup_errors_do_not_hide_original_error(caplog):
    class FailingCleanupConnection:
        in_transaction = True

        def execute(self, statement):
            if statement.startswith("ROLLBACK TO") or statement.startswith("RELEASE"):
                raise sqlite3.OperationalError("cleanup failed")

    with pytest.raises(RuntimeError, match="primary failure"):
        with transaction(FailingCleanupConnection()):
            raise RuntimeError("primary failure")
    assert caplog.text.count("SQLite transaction cleanup failed") == 2
